"""Random-walk accessibility and placement scenarios for libraries.

Charity-facing summary: this module estimates how easily people in a settlement
could reach a library by wandering along roads and footpaths, and compares
candidate sites for a new library.

A random walk on a road network is a Markov chain: the next junction depends
only on the current junction. That makes the probabilities below a documented
use of the Markov property for network accessibility.

Every number is a screening heuristic that helps a charity decide where to look
more closely. It is an approximation, not routing, and it is not evidence that
a library causes any change in a community.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha1
from pathlib import Path
from typing import Any, Mapping, Sequence

import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd

logger = logging.getLogger(__name__)

INDICATOR = "library_walk_probability"
METHOD = "random_walk"
CAVEAT = "approximation, not routing"
SOURCE = "osm_random_walk"
SEED = 42
NETWORK_TYPE = "walk"  # roads and footpaths a person can walk along
EARTH_RADIUS_M = 6_371_008.8
SETTLEMENT_KIND = "site"  # aoi.kind of the communities we score
LIBRARY_KIND = "library"
RESULT_COLUMNS = [
    "settlement_id",
    "walk_probability",
    "mean_steps_to_library",
    "n_reached",
    "n_walks",
]

Point = Mapping[str, Any]
BBox = tuple[float, float, float, float]

# markov.py lives at <repo>/backend/src/waterpoint/pipeline/markov.py
REPO_ROOT = Path(__file__).resolve().parents[4]
DATA_DIR = Path(os.environ.get("WATERPOINT_DATA_DIR", REPO_ROOT / "data"))

_ISO3 = {"UG": "UGA", "KE": "KEN", "TZ": "TZA", "RW": "RWA", "ET": "ETH"}
_NAMES = {
    "UG": "uganda",
    "KE": "kenya",
    "TZ": "tanzania",
    "RW": "rwanda",
    "ET": "ethiopia",
}


# --------------------------------------------------------------------------
# Road graph and its cache
# --------------------------------------------------------------------------


def parse_bbox(text: str) -> BBox:
    """Reads the map window a charity chose, written as "minx,miny,maxx,maxy"."""
    try:
        minx, miny, maxx, maxy = (float(part) for part in text.split(","))
    except ValueError as exc:
        raise ValueError(f'bbox must look like "minx,miny,maxx,maxy", got {text!r}') from exc
    return _checked_bbox((minx, miny, maxx, maxy))


def _checked_bbox(bbox: Sequence[float]) -> BBox:
    """Stops a mistyped map window before it wastes a long download."""
    if len(bbox) != 4:
        raise ValueError("bbox needs four numbers: minx, miny, maxx, maxy")
    minx, miny, maxx, maxy = (float(v) for v in bbox)
    if not (-180 <= minx < maxx <= 180 and -90 <= miny < maxy <= 90):
        raise ValueError(f"bbox must satisfy minx < maxx and miny < maxy within lon/lat range, got {bbox!r}")
    return (minx, miny, maxx, maxy)


def graph_cache_path(bbox: Sequence[float], country_iso: str, cache_dir: Path | None = None) -> Path:
    """Names the saved road map a country run reads, so repeat runs work offline."""
    key = ",".join(f"{v:.6f}" for v in _checked_bbox(bbox))
    digest = sha1(key.encode("utf-8")).hexdigest()[:8]
    folder = Path(cache_dir) if cache_dir is not None else DATA_DIR / "cache" / "osm"
    return folder / f"{country_iso.upper()}_{digest}.graphml"


def find_cached_graph(country_iso: str, cache_dir: Path | None = None) -> Path | None:
    """Finds the newest saved road map for a country so the app can answer without internet."""
    folder = Path(cache_dir) if cache_dir is not None else DATA_DIR / "cache" / "osm"
    matches = sorted(folder.glob(f"{country_iso.upper()}_*.graphml"), key=lambda p: p.stat().st_mtime)
    return matches[-1] if matches else None


def build_road_graph(
    bbox: tuple[float, float, float, float],
    country_iso: str,
    cache_dir: Path | None = None,
) -> nx.MultiDiGraph:
    """Loads the local road and footpath map used to judge how reachable a library is.

    The map comes from OpenStreetMap through osmnx and is saved as GraphML under
    data/cache/osm/{country_iso}_{hash}.graphml. If that file exists it is loaded
    and nothing is downloaded. If it does not exist and OpenStreetMap cannot be
    reached, a FileNotFoundError names the exact expected path. There is no
    synthetic fallback graph.
    """
    path = graph_cache_path(bbox, country_iso, cache_dir)
    if path.exists():
        logger.info("Loading cached road graph %s", path)
        return ox.load_graphml(path)

    try:
        graph = ox.graph_from_bbox(_checked_bbox(bbox), network_type=NETWORK_TYPE)
    except Exception as exc:  # network, Overpass or parsing failure: no silent substitute
        raise FileNotFoundError(
            f"No cached road graph and OpenStreetMap could not be reached ({exc!r}). "
            f"Expected cache file: {path}"
        ) from exc

    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    ox.save_graphml(graph, partial)
    os.replace(partial, path)  # a half-written file is never mistaken for a cache
    return graph


@lru_cache(maxsize=2)
def _load_graph_cached(path: str, mtime_ns: int) -> nx.MultiDiGraph:
    """Keeps the most recent road map in memory so repeated map requests answer quickly."""
    return ox.load_graphml(Path(path))


# --------------------------------------------------------------------------
# Geometry helpers and the walk itself
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _GraphIndex:
    """Array view of the road map (nodes, coordinates, neighbours) for fast random walks."""

    node_ids: list
    pos: dict
    lat: np.ndarray
    lon: np.ndarray
    indptr: np.ndarray
    indices: np.ndarray
    degree: np.ndarray

    @property
    def n(self) -> int:
        """Counts the junctions on the road map."""
        return len(self.node_ids)


def _index_graph(G: nx.MultiDiGraph) -> _GraphIndex:
    """Prepares the road map so thousands of walks can run quickly and reproducibly."""
    node_ids = list(G.nodes)
    pos = {node: i for i, node in enumerate(node_ids)}
    try:
        lon = np.array([float(G.nodes[n]["x"]) for n in node_ids])
        lat = np.array([float(G.nodes[n]["y"]) for n in node_ids])
    except KeyError as exc:
        raise ValueError("every road-graph node needs 'x' (longitude) and 'y' (latitude) attributes") from exc

    indptr = np.zeros(len(node_ids) + 1, dtype=np.int64)
    flat: list[int] = []
    for i, node in enumerate(node_ids):
        # successors() lists each neighbour once, even with parallel edges;
        # self-loops are dropped so every step really moves.
        flat.extend(pos[m] for m in G.successors(node) if m != node)
        indptr[i + 1] = len(flat)
    indices = np.asarray(flat, dtype=np.int64)
    return _GraphIndex(node_ids, pos, lat, lon, indptr, indices, np.diff(indptr))


def _haversine_m(lat1: Any, lon1: Any, lat2: Any, lon2: Any) -> np.ndarray:
    """Measures straight-line distance in metres so "near a library" has a clear meaning."""
    phi1, phi2 = np.radians(lat1), np.radians(lat2)
    dphi = phi2 - phi1
    dlmb = np.radians(lon2) - np.radians(lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _nodes_within(index: _GraphIndex, lat: float, lon: float, radius_m: float) -> np.ndarray:
    """Lists the junctions close enough to a place to count as being at its door."""
    dlat = np.degrees(radius_m / EARTH_RADIUS_M)
    dlon = dlat / max(float(np.cos(np.radians(lat))), 1e-6)
    near = np.flatnonzero((np.abs(index.lat - lat) <= dlat) & (np.abs(index.lon - lon) <= dlon))
    if near.size == 0:
        return near
    dist = _haversine_m(lat, lon, index.lat[near], index.lon[near])
    return near[dist <= radius_m]


def _snap_points(
    G: nx.MultiDiGraph,
    index: _GraphIndex,
    points: Sequence[Point],
    tolerance_m: float,
) -> tuple[list[tuple[Point, int]], list[Any]]:
    """Places each settlement on its nearest junction, leaving out any that are too far from a road."""
    if not points:
        return [], []
    lons = np.array([float(p["lon"]) for p in points])
    lats = np.array([float(p["lat"]) for p in points])
    nearest = np.atleast_1d(ox.distance.nearest_nodes(G, X=lons, Y=lats))

    snapped: list[tuple[Point, int]] = []
    unsnapped: list[Any] = []
    for point, node, lat, lon in zip(points, nearest, lats, lons):
        node = node.item() if hasattr(node, "item") else node
        i = index.pos[node]
        if float(_haversine_m(lat, lon, index.lat[i], index.lon[i])) <= tolerance_m:
            snapped.append((point, i))
        else:
            unsnapped.append(point["id"])
    return snapped, unsnapped


def _library_node_mask(index: _GraphIndex, libraries: Sequence[Point], tolerance_m: float) -> np.ndarray:
    """Marks every junction within walking distance of a library, computed once for all walks."""
    mask = np.zeros(index.n, dtype=bool)
    without_road = 0
    for lib in libraries:
        near = _nodes_within(index, float(lib["lat"]), float(lib["lon"]), tolerance_m)
        without_road += int(near.size == 0)
        mask[near] = True
    if without_road:
        logger.warning("%d library point(s) have no road junction within %.0f m and cannot be reached", without_road, tolerance_m)
    return mask


def _walk_paths(index: _GraphIndex, start: int, n_walks: int, max_steps: int, u: np.ndarray) -> np.ndarray:
    """Simulates many random walks from one settlement and records every junction visited."""
    paths = np.empty((n_walks, max_steps + 1), dtype=np.int64)
    cur = np.full(n_walks, start, dtype=np.int64)
    paths[:, 0] = cur
    has_edges = index.indices.size > 0
    for t in range(max_steps):
        deg = index.degree[cur]
        pick = np.minimum((u[t] * deg).astype(np.int64), np.maximum(deg - 1, 0))
        if has_edges:
            slot = np.where(deg > 0, index.indptr[cur] + pick, 0)
            cur = np.where(deg > 0, index.indices[slot], cur)  # a dead end keeps the walker in place
        paths[:, t + 1] = cur
    return paths


def _first_hit_steps(paths: np.ndarray, library_mask: np.ndarray) -> np.ndarray:
    """Finds, for each walk, the step at which it first reaches a library (-1 if it never does)."""
    hit = library_mask[paths]
    reached = hit.any(axis=1)
    return np.where(reached, hit.argmax(axis=1), -1)


def _validate_walk_settings(n_walks: int, max_steps: int, snap_tolerance_m: float) -> None:
    """Rejects settings that would make the accessibility estimate meaningless."""
    if n_walks < 1 or max_steps < 1:
        raise ValueError("n_walks and max_steps must both be at least 1")
    if snap_tolerance_m <= 0:
        raise ValueError("snap_tolerance_m must be positive")


# --------------------------------------------------------------------------
# Public indicators
# --------------------------------------------------------------------------


def random_walk_accessibility(
    G: nx.MultiDiGraph,
    settlement_points: list[dict],
    library_points: list[dict],
    n_walks: int = 500,
    max_steps: int = 200,
    snap_tolerance_m: float = 100.0,
) -> pd.DataFrame:
    """Returns the probability that a random walk from a settlement reaches a library.

    Each settlement is snapped to the nearest road junction within
    snap_tolerance_m (settlements farther from a road are left out and listed in
    df.attrs["unsnapped_settlement_ids"]). From there n_walks independent random
    walks of up to max_steps moves choose uniformly among the outgoing
    neighbours. A walk is a hit if it stands on a junction within
    snap_tolerance_m of any library point at any step, including the start.

    The random generator is seeded (numpy default_rng(42)) and the same draws
    are used for every library set, so results are reproducible and scenario
    comparisons are paired. This is a screening heuristic, not routing.

    Columns: settlement_id, walk_probability (0-1), mean_steps_to_library (NaN
    when no walk arrived), n_reached, n_walks.
    """
    _validate_walk_settings(n_walks, max_steps, snap_tolerance_m)
    index = _index_graph(G)
    snapped, unsnapped = _snap_points(G, index, settlement_points, snap_tolerance_m)
    library_mask = _library_node_mask(index, library_points, snap_tolerance_m)

    rng = np.random.default_rng(SEED)
    rows = []
    for point, start in snapped:
        u = rng.random((max_steps, n_walks))
        first = _first_hit_steps(_walk_paths(index, start, n_walks, max_steps, u), library_mask)
        reached = first >= 0
        n_reached = int(reached.sum())
        rows.append(
            {
                "settlement_id": point["id"],
                "walk_probability": n_reached / n_walks,
                "mean_steps_to_library": float(first[reached].mean()) if n_reached else float("nan"),
                "n_reached": n_reached,
                "n_walks": n_walks,
            }
        )

    df = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    df.attrs.update(
        max_steps=max_steps,
        snap_tolerance_m=snap_tolerance_m,
        unsnapped_settlement_ids=unsnapped,
    )
    if unsnapped:
        logger.warning("%d settlement(s) are farther than %.0f m from any road junction and were skipped", len(unsnapped), snap_tolerance_m)
    return df


def simulate_library_placement(
    G: nx.MultiDiGraph,
    settlements: list[dict],
    existing_libraries: list[dict],
    candidate_locations: list[dict],
    threshold: float = 0.5,
    *,
    n_walks: int = 500,
    max_steps: int = 200,
    snap_tolerance_m: float = 100.0,
) -> pd.DataFrame:
    """Ranks candidate library locations by how many settlements would cross the accessibility threshold.

    For each candidate the walk probability of every settlement is recomputed
    with that candidate added to the existing libraries. A settlement is counted
    when its probability reaches the threshold with the candidate but not
    without it. Because all scenarios reuse the same random draws, adding a
    library can never lower a settlement's probability, so the delta is never
    negative.

    Ties on the delta are broken by the total gain in walk probability, then by
    candidate id. This is a scenario simulation for screening, not routing and
    not a promise of what a new library would achieve.

    Columns: candidate_id, delta_settlements_above_threshold,
    new_fraction_above_threshold, rank (1 = most helpful).
    """
    _validate_walk_settings(n_walks, max_steps, snap_tolerance_m)
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0 and 1")

    index = _index_graph(G)
    snapped, _ = _snap_points(G, index, settlements, snap_tolerance_m)
    base_mask = _library_node_mask(index, existing_libraries, snap_tolerance_m)
    candidate_nodes = [
        _nodes_within(index, float(c["lat"]), float(c["lon"]), snap_tolerance_m) for c in candidate_locations
    ]

    delta = np.zeros(len(candidate_nodes), dtype=np.int64)
    gain = np.zeros(len(candidate_nodes), dtype=float)
    n_base_above = 0

    rng = np.random.default_rng(SEED)
    for _point, start in snapped:
        u = rng.random((max_steps, n_walks))
        paths = _walk_paths(index, start, n_walks, max_steps, u)
        base_hit = base_mask[paths]
        base_p = float(base_hit.any(axis=1).mean())
        base_above = base_p >= threshold
        n_base_above += int(base_above)
        visited = np.unique(paths)
        for j, nodes in enumerate(candidate_nodes):
            relevant = np.intersect1d(nodes, visited, assume_unique=True)
            if relevant.size == 0:
                continue  # this candidate is off every walk's route
            new_p = float((base_hit | np.isin(paths, relevant)).any(axis=1).mean())
            gain[j] += new_p - base_p
            if not base_above and new_p >= threshold:
                delta[j] += 1

    n_total = len(snapped)
    out = pd.DataFrame(
        {
            "candidate_id": [c["id"] for c in candidate_locations],
            "delta_settlements_above_threshold": delta,
            "new_fraction_above_threshold": [
                (n_base_above + int(d)) / n_total if n_total else 0.0 for d in delta
            ],
            "_gain": gain,
            "_tie": [str(c["id"]) for c in candidate_locations],
        }
    )
    out = out.sort_values(
        ["delta_settlements_above_threshold", "_gain", "_tie"],
        ascending=[False, False, True],
        kind="mergesort",
    ).reset_index(drop=True)
    out["rank"] = np.arange(1, len(out) + 1)
    return out[["candidate_id", "delta_settlements_above_threshold", "new_fraction_above_threshold", "rank"]]


def persist_random_walk_indicator(
    conn: Any,
    df: pd.DataFrame,
    *,
    max_steps: int | None = None,
    snapshot_date: date | None = None,
) -> dict[str, int]:
    """Saves each settlement's library walk probability so it can be shown next to the other indicators.

    Rows are upserted into indicator_value as "library_walk_probability" with
    period_start set to the road-graph snapshot date (today unless
    snapshot_date is given) and period_end the next day. A settlement id that is
    not in aoi is skipped. Every row's meta carries the method and the caveat
    "approximation, not routing".

    Returns {"written": n, "skipped": m}.
    """
    snapshot = snapshot_date or date.today()
    steps = max_steps if max_steps is not None else df.attrs.get("max_steps")
    if df.empty:
        return {"written": 0, "skipped": 0}

    ids = [str(x) for x in df["settlement_id"]]
    known: set[str] = set()
    for i in range(0, len(ids), 500):
        chunk = ids[i : i + 500]
        marks = ",".join("?" * len(chunk))
        known.update(r[0] for r in conn.execute(f"SELECT id FROM aoi WHERE id IN ({marks})", chunk).fetchall())

    computed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    params, skipped = [], 0
    for aoi_id, row in zip(ids, df.itertuples(index=False)):
        if aoi_id not in known:
            skipped += 1
            continue
        mean_steps = None if pd.isna(row.mean_steps_to_library) else float(row.mean_steps_to_library)
        meta = {
            "method": METHOD,
            "n_walks": int(row.n_walks),
            "max_steps": None if steps is None else int(steps),
            "n_reached": int(row.n_reached),
            "mean_steps_to_library": mean_steps,
            "caveat": CAVEAT,
            "graph_snapshot": snapshot.isoformat(),
        }
        value = None if pd.isna(row.walk_probability) else float(row.walk_probability)
        params.append(
            (aoi_id, INDICATOR, snapshot, snapshot + timedelta(days=1), value, None, SOURCE, json.dumps(meta), computed_at)
        )

    if params:
        conn.executemany(
            """
            INSERT INTO indicator_value
                (aoi_id, indicator, period_start, period_end, value, quality, source, meta, computed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (aoi_id, indicator, period_start) DO UPDATE SET
                period_end = excluded.period_end,
                value = excluded.value,
                quality = excluded.quality,
                source = excluded.source,
                meta = excluded.meta,
                computed_at = excluded.computed_at
            """,
            params,
        )
    return {"written": len(params), "skipped": skipped}


# --------------------------------------------------------------------------
# Glue for the CLI and the API (reads the existing DuckDB tables)
# --------------------------------------------------------------------------


def default_db_path() -> Path:
    """Points to the shared database file that holds settlements, libraries and indicators."""
    return DATA_DIR / "app.duckdb"


def _geometry_variants() -> tuple[str, ...]:
    """Lists the ways the aoi/region geometry column may be stored, so one query works for either."""
    return ("geom", "ST_GeomFromWKB(geom)")


def _query_with_geometry(conn: Any, sql: str, params: Sequence[Any] = ()) -> list[tuple]:
    """Runs a spatial query against whichever geometry storage the database uses."""
    try:
        conn.execute("LOAD spatial")
    except Exception:  # already loaded, or not needed
        pass
    last: Exception | None = None
    for geom in _geometry_variants():
        try:
            return conn.execute(sql.format(geom=geom), list(params)).fetchall()
        except Exception as exc:
            last = exc
    raise RuntimeError(f"Spatial query failed for every geometry layout: {last!r}")


def fetch_aoi_points(conn: Any, kind: str, bbox: BBox | None = None) -> list[dict]:
    """Loads settlement or library points (centroids of aoi rows) from the shared database."""
    rows = _query_with_geometry(
        conn,
        "SELECT id, ST_Y(ST_Centroid({geom})) AS lat, ST_X(ST_Centroid({geom})) AS lon FROM aoi WHERE kind = ?",
        [kind],
    )
    points = [{"id": r[0], "lat": float(r[1]), "lon": float(r[2])} for r in rows if r[1] is not None and r[2] is not None]
    if bbox is not None:
        minx, miny, maxx, maxy = bbox
        points = [p for p in points if minx <= p["lon"] <= maxx and miny <= p["lat"] <= maxy]
    return points


def country_bbox(conn: Any, country_iso: str) -> BBox:
    """Finds the map window covering a country from the district boundaries already loaded."""
    iso = country_iso.upper()
    wanted = {iso.lower(), _ISO3.get(iso, iso).lower(), _NAMES.get(iso, iso).lower()}
    columns = [r[0] for r in conn.execute("DESCRIBE region").fetchall()]
    marks = ",".join("?" * len(wanted))
    for col in ("country_iso", "iso", "iso3", "country", "shape_group"):
        if col not in columns:
            continue
        sql = (
            "SELECT min(ST_XMin({geom})), min(ST_YMin({geom})), max(ST_XMax({geom})), max(ST_YMax({geom})) "
            f"FROM region WHERE lower(CAST({col} AS VARCHAR)) IN ({marks})"
        )
        row = _query_with_geometry(conn, sql, sorted(wanted))[0]
        if all(v is not None for v in row):
            return _checked_bbox(row)
    raise ValueError(
        f"Could not derive a bounding box for {iso} from the region table; pass --bbox minx,miny,maxx,maxy instead."
    )


def compute_walk_accessibility(
    conn: Any,
    country_iso: str,
    n_walks: int = 500,
    max_steps: int = 200,
    bbox: BBox | None = None,
    snap_tolerance_m: float = 100.0,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Runs the whole library walk-accessibility screening for one country or region and stores it.

    Steps: choose the map window, load the cached road graph (downloading it
    once if needed), score every settlement, and upsert library_walk_probability.
    """
    window = _checked_bbox(bbox) if bbox is not None else country_bbox(conn, country_iso)
    if not graph_cache_path(window, country_iso, cache_dir).exists():
        area = (window[2] - window[0]) * (window[3] - window[1])
        if area > 4.0:
            logger.warning(
                "Bounding box covers %.1f square degrees; downloading it from OpenStreetMap may time out. "
                "Consider --bbox for one region.",
                area,
            )
    G = build_road_graph(window, country_iso, cache_dir)
    settlements = fetch_aoi_points(conn, SETTLEMENT_KIND, window)
    libraries = fetch_aoi_points(conn, LIBRARY_KIND, window)
    df = random_walk_accessibility(G, settlements, libraries, n_walks=n_walks, max_steps=max_steps, snap_tolerance_m=snap_tolerance_m)
    result = persist_random_walk_indicator(conn, df, max_steps=max_steps)
    return {
        **result,
        "settlements": len(settlements),
        "libraries": len(libraries),
        "unsnapped": len(df.attrs.get("unsnapped_settlement_ids", [])),
        "bbox": window,
    }


def load_candidate_locations(path: Path) -> list[dict]:
    """Reads the places a charity is considering for a new library from a GeoJSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    candidates = []
    for i, feature in enumerate(data.get("features", [])):
        geometry = feature.get("geometry") or {}
        if geometry.get("type") != "Point":
            continue
        lon, lat = geometry["coordinates"][:2]
        props = feature.get("properties") or {}
        cid = props.get("id", feature.get("id", f"candidate-{i + 1}"))
        candidates.append({"id": cid, "lat": float(lat), "lon": float(lon), "name": props.get("name")})
    return candidates


def placement_candidates_for_country(
    conn: Any,
    country_iso: str,
    top: int = 10,
    *,
    threshold: float = 0.5,
    n_walks: int = 500,
    max_steps: int = 200,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Lists the candidate library sites that would bring the most nearby settlements above the accessibility threshold."""
    iso = country_iso.upper()
    root = Path(data_dir) if data_dir is not None else DATA_DIR
    candidate_file = root / f"candidate_libraries_{iso}.geojson"
    if not candidate_file.exists():
        return {"candidates": [], "message": f"No candidate file at data/candidate_libraries_{iso}.geojson"}

    graph_path = find_cached_graph(iso, root / "cache" / "osm")
    if graph_path is None:
        return {
            "candidates": [],
            "message": f"No saved road graph for {iso}; run compute-walk-accessibility --country {iso} first.",
        }

    G = _load_graph_cached(str(graph_path), graph_path.stat().st_mtime_ns)
    xs = list(nx.get_node_attributes(G, "x").values())
    ys = list(nx.get_node_attributes(G, "y").values())
    window = (min(xs), min(ys), max(xs), max(ys))
    settlements = fetch_aoi_points(conn, SETTLEMENT_KIND, window)
    libraries = fetch_aoi_points(conn, LIBRARY_KIND, window)
    candidates = load_candidate_locations(candidate_file)

    ranked = simulate_library_placement(
        G, settlements, libraries, candidates, threshold=threshold, n_walks=n_walks, max_steps=max_steps
    )
    return {
        "country": iso,
        "method": METHOD,
        "caveat": f"{CAVEAT}; a screening heuristic, not evidence of impact",
        "threshold": threshold,
        "n_settlements": len(settlements),
        "n_existing_libraries": len(libraries),
        "candidates": json.loads(ranked.head(top).to_json(orient="records")),
    }
