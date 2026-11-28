"""Walking time to the nearest health facility at single analysed sites, three ways.

For a site this puts three estimates side by side (table `site_access`):

  grid      the travel-time model behind the map's "Health" mode (Malaria Atlas Project,
            2019), read at the site: walking and motorised minutes
  shortest  the quickest walk along today's OpenStreetMap roads and paths to the nearest
            hospital, clinic or health post (public facility list plus OpenStreetMap)
  walk      a random walk on the same network (pipeline/markov.py, a Markov chain): the
            share of walks that reach a facility at all, and how long those take

The random walk wanders, so its time is far above the shortest one; it says how easy a
facility is to stumble upon, not how long a person who knows the way needs. Both network
numbers depend on how completely the area is mapped: a missing clinic or path makes a
place look worse than it is.

Slow because of the downloads: the roads and facilities around each site come from
OpenStreetMap's Overpass service, a few minutes per site the first time, then cached.

Run with: uv run pipeline compute-site-access --site <point id> [--site ...]
"""

import json
import urllib.request
from datetime import UTC, datetime
from functools import lru_cache

import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
from scipy import sparse

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline import markov
from waterpoint.pipeline.region_indicators import HEALTH_ACCESS, HEALTH_ACCESS_WALKING

RADIUS_KM = 12  # how far around the site roads and facilities are fetched
WALK_KMH = 5.0
# OpenStreetMap keeps only junctions as nodes, and rural networks are thin: the nearest
# junction is often a kilometre or two from a well or a clinic although a path passes
# closer. Both are attached to their nearest junction within this distance, and the
# straight line to it is added to the walking time.
SNAP_M = 2500
N_WALKS = 300
MAX_STEPS = 3000
# OpenStreetMap tags that count as a hospital or clinic
HEALTH_TAGS = {"amenity": ["hospital", "clinic", "doctors", "health_post"], "healthcare": True}
CACHE = config.CACHE_DIR / "osm"
FACILITY_LIST_URL = (
    "https://data.humdata.org/dataset/eb1ba830-9464-43c8-9370-28cee0c99f5d/resource/"
    "758d5c17-88f4-42b2-9d4b-4bfe32d4acf7/download/sub-saharan_health_facilities.xlsx"
)


def site_bbox(lat: float, lon: float, radius_km: float = RADIUS_KM) -> markov.BBox:
    """The box of `radius_km` around a point as (west, south, east, north)."""
    dlat = radius_km / 111.2
    dlon = dlat / max(np.cos(np.radians(lat)), 1e-6)
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)


@lru_cache(maxsize=1)
def _facility_list() -> pd.DataFrame:
    """The master list of public health facilities, downloaded once."""
    path = config.CACHE_DIR / "health" / "ssa_health_facilities.xlsx"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(FACILITY_LIST_URL, timeout=300) as response:
            path.write_bytes(response.read())
    return pd.read_excel(path)[["Facility_n", "Lat", "Long"]]


def health_facilities(bbox: markov.BBox, key: str) -> list[dict]:
    """Hospitals, clinics and health posts in the box, as points, from two sources:

    - the master list of 98,745 public health facilities in sub-Saharan Africa (Maina et
      al. 2019, on HDX, CC BY), which is far more complete in rural areas, and
    - what OpenStreetMap has, which adds private facilities and North Africa.
    A facility in both lists appears twice; for "the nearest one" that does not matter.
    """
    west, south, east, north = bbox
    listed = _facility_list()
    listed = listed[listed["Lat"].between(south, north) & listed["Long"].between(west, east)]
    points = [{"id": f"list/{i}", "lat": float(r.Lat), "lon": float(r.Long)} for i, r in listed.iterrows()]

    path = CACHE / f"health_{key}.json"  # the OpenStreetMap part, downloaded once per site
    if not path.exists():
        try:
            found = ox.features_from_bbox(bbox, HEALTH_TAGS)
            mapped = [
                {"id": f"{kind}/{osm_id}", "lat": geometry.centroid.y, "lon": geometry.centroid.x}
                for (kind, osm_id), geometry in found.geometry.items()
            ]
        except ox._errors.InsufficientResponseError:  # nothing mapped there
            mapped = []
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(mapped))
    return points + json.loads(path.read_text())


def edge_lengths(G: nx.MultiDiGraph, index) -> sparse.csr_matrix:
    """Length in metres of the step from junction i to junction j (the shortest of parallel
    edges), in the numbering of the random walk's index."""
    best: dict[tuple[int, int], float] = {}
    for u, v, data in G.edges(data=True):
        if u == v:
            continue
        key, metres = (index.pos[u], index.pos[v]), float(data.get("length", 0.0))
        if key not in best or metres < best[key]:
            best[key] = metres
    rows, cols = zip(*best, strict=True) if best else ((), ())
    return sparse.csr_matrix((list(best.values()), (rows, cols)), shape=(index.n, index.n))


def _minutes(metres: float) -> float:
    return metres / 1000 / WALK_KMH * 60


def facility_junctions(index, facilities: list[dict]) -> dict[int, float]:
    """Junction -> metres to the nearest facility attached to it. A facility is attached to
    its nearest junction, if that is within SNAP_M."""
    last_leg: dict[int, float] = {}
    for f in facilities:
        metres = markov._haversine_m(f["lat"], f["lon"], index.lat, index.lon)
        nearest = int(np.argmin(metres))
        if metres[nearest] <= SNAP_M:
            last_leg[nearest] = min(last_leg.get(nearest, np.inf), float(metres[nearest]))
    return last_leg


def network_estimates(G: nx.MultiDiGraph, site: dict, facilities: list[dict], n_walks: int = N_WALKS,
                      max_steps: int = MAX_STEPS) -> dict | None:  # fmt: skip
    """Shortest route and random walk from the site to a health facility, in minutes on foot.

    The site and every facility are attached to their nearest junction, and the straight
    stretches off the network at both ends are added to the time. None when the site is
    farther than SNAP_M from any junction. The walk itself is the one of markov.py.
    """
    index = markov._index_graph(G)
    to_site = markov._haversine_m(site["lat"], site["lon"], index.lat, index.lon)
    start = int(np.argmin(to_site))
    if to_site[start] > SNAP_M:
        return None
    first_leg = float(to_site[start])
    last_leg = facility_junctions(index, facilities)
    result = {"shortest_min": None, "probability": 0.0, "walk_min": None, "steps": None}
    if not last_leg:
        return result

    # shortest route: distances from all facility junctions at once, against the direction of
    # travel, each starting with its off-network stretch
    reverse = G.reverse(copy=True)
    for junction, metres in last_leg.items():
        reverse.add_edge("facility", index.node_ids[junction], length=metres)
    route_m = nx.single_source_dijkstra_path_length(reverse, "facility", weight="length")
    if index.node_ids[start] in route_m:
        result["shortest_min"] = _minutes(first_leg + route_m[index.node_ids[start]])

    # random walk: the share that arrive, and how far those have wandered
    arrival = np.zeros(index.n, dtype=bool)
    arrival[list(last_leg)] = True
    draws = np.random.default_rng(markov.SEED).random((max_steps, n_walks))
    paths = markov._walk_paths(index, start, n_walks, max_steps, draws)
    first = markov._first_hit_steps(paths, arrival)
    reached = np.flatnonzero(first >= 0)
    result["probability"] = reached.size / n_walks
    if reached.size:
        lengths = edge_lengths(G, index)
        step_m = np.asarray(lengths[paths[:, :-1].ravel(), paths[:, 1:].ravel()]).reshape(n_walks, max_steps)
        walked_m = np.concatenate([np.zeros((n_walks, 1)), np.cumsum(step_m, axis=1)], axis=1)
        arrived_at = paths[reached, first[reached]]
        total_m = first_leg + walked_m[reached, first[reached]] + np.array([last_leg[j] for j in arrived_at])
        result["walk_min"] = _minutes(float(total_m.mean()))
        result["steps"] = float(first[reached].mean())
    return result


def grid_minutes(geometry: dict) -> tuple[float | None, float | None]:
    """(walking, motorised) minutes of the travel-time model, averaged over the site."""
    import ee

    from waterpoint.providers.viirs import init_ee

    init_ee()
    image = ee.Image(HEALTH_ACCESS_WALKING).rename("walk").addBands(ee.Image(HEALTH_ACCESS).rename("motor"))
    stats = image.reduceRegion(ee.Reducer.mean(), ee.Geometry(geometry), scale=1000).getInfo()
    return stats.get("walk"), stats.get("motor")


def compute_site(point_id: str, echo=print) -> dict:
    """All three estimates for one site, stored in `site_access`."""
    db.init_db()
    with db.connect(read_only=True) as con:
        row = con.execute(
            """SELECT name, ST_Y(ST_Centroid(geom)), ST_X(ST_Centroid(geom)), ST_AsGeoJSON(geom)
               FROM aoi WHERE parent_point_id = ? AND kind = 'site'""",
            [point_id],
        ).fetchone()
    if row is None:
        raise ValueError(f"no analysed site {point_id!r}")
    name, lat, lon, geojson = row
    key = "".join(c if c.isalnum() else "_" for c in point_id)
    bbox = site_bbox(lat, lon)
    echo(f"{point_id} ({name}): roads and health facilities within {RADIUS_KM} km")
    G = markov.build_road_graph(bbox, f"site_{key}", CACHE)
    facilities = health_facilities(bbox, key)
    site = {"id": point_id, "lat": lat, "lon": lon}
    network = network_estimates(G, site, facilities)
    grid_walk, grid_motor = grid_minutes(json.loads(geojson))
    result = {
        "point_id": point_id,
        "service": "health",
        "n_facilities": len(facilities),
        "n_junctions": G.number_of_nodes(),
        "grid_walk_min": grid_walk,
        "grid_motor_min": grid_motor,
        "shortest_walk_min": network and network["shortest_min"],
        "walk_probability": network and network["probability"],
        "walk_min": network and network["walk_min"],
        "walk_steps": network and network["steps"],
        "on_network": network is not None,
        "params": json.dumps(
            {
                "radius_km": RADIUS_KM,
                "walk_kmh": WALK_KMH,
                "n_walks": N_WALKS,
                "max_steps": MAX_STEPS,
                "snap_m": SNAP_M,
            }
        ),
        "computed_at": datetime.now(UTC).replace(tzinfo=None),
    }
    with db.connect() as con:
        con.execute("DELETE FROM site_access WHERE point_id = ? AND service = 'health'", [point_id])
        con.execute(
            f"INSERT INTO site_access ({', '.join(result)}) VALUES ({', '.join('?' * len(result))})",
            list(result.values()),
        )

    def minutes(value):
        return "–" if value is None else f"{value:.0f} min"

    arrive = "–" if not network else format(network["probability"], ".0%")
    echo(
        f"  {len(facilities)} facilities, {G.number_of_nodes()} junctions | grid walk {minutes(grid_walk)}, "
        f"shortest route {minutes(result['shortest_walk_min'])}, "
        f"random walk: {arrive} arrive, {minutes(result['walk_min'])}"
    )
    return result
