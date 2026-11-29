"""Pipeline steps behind the CLI: load AOIs, compute an indicator."""

import json
import time
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from shapely.geometry import shape

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline.geometry import site_and_control
from waterpoint.providers.base import Provider

# The last five are computed inside Earth Engine (providers/gee.py): cheap, seconds per AOI.
INDICATORS = (
    "ndvi_dry", "ntl", "ndvi_dry_modis", "dw_crops_dry", "dw_built", "buildings", "rain",
    "dw_trees", "forest_loss_pct",
)  # fmt: skip


def load_aois(path: Path | None = None) -> int:
    """Read seed points and write a site and a control AOI for each. Idempotent."""
    path = path or config.SEED_AOIS
    features = json.loads(Path(path).read_text())["features"]
    db.init_db()
    with db.connect() as con:
        for f in features:
            props = dict(f["properties"])
            lon, lat = f["geometry"]["coordinates"][:2]
            point_id = str(props.pop("id"))
            name = props.pop("name", point_id)
            install_date = props.pop("install_date", None)
            meta = {"lon": lon, "lat": lat, **props}  # remaining properties are kept
            site, control = site_and_control(
                lon, lat, config.SITE_RADIUS_M, config.CONTROL_INNER_M, config.CONTROL_OUTER_M
            )
            for kind, geom in (("site", site), ("control", control)):
                db.upsert_aoi(
                    con,
                    id=f"{point_id}-{kind}",
                    name=name,
                    kind=kind,
                    parent_point_id=point_id,
                    geom_wkt=geom.wkt,
                    install_date=install_date,
                    meta=meta,
                )
    return len(features)


def add_water_points(wpdx_ids: list[str]) -> int:
    """Create site and control AOIs for WPDx water points. Idempotent.

    WPDx only knows the install *year*, so `install_date` is set to 1 July of
    that year and `meta.install_date_precision` says "year".
    """
    db.init_db()
    with db.connect() as con:
        for wpdx_id in wpdx_ids:
            row = con.execute(
                """SELECT lat, lon, install_year, installer, source, adm2, adm3
                   FROM water_point WHERE wpdx_id = ?""",
                [wpdx_id],
            ).fetchone()
            if row is None:
                raise ValueError(f"no water point {wpdx_id!r}; run `pipeline load-wpdx` first")
            lat, lon, install_year, installer, source, adm2, adm3 = row
            place = ", ".join(x for x in (adm3, adm2) if x) or wpdx_id
            meta = {"lon": lon, "lat": lat, "wpdx": True, "install_date_precision": "year"}
            site, control = site_and_control(
                lon, lat, config.SITE_RADIUS_M, config.CONTROL_INNER_M, config.CONTROL_OUTER_M
            )
            for kind, geom in (("site", site), ("control", control)):
                db.upsert_aoi(
                    con,
                    id=f"{wpdx_id}-{kind}",
                    name=f"{place} ({installer or source})",
                    kind=kind,
                    parent_point_id=wpdx_id,
                    geom_wkt=geom.wkt,
                    install_date=f"{install_year}-07-01" if install_year else None,
                    meta=meta,
                )
    return len(wpdx_ids)


def add_intervention_aois(sector: str, min_start_year: int | None = None) -> int:
    """Create a 1 km site and a 2-5 km control ring for point interventions of a sector.

    Only site-level records qualify (precision 'point', not from IATI, with a
    start date). AOIs carry `meta.sector`, so `compute --aoi sector:<name>` selects them.
    """
    db.init_db()
    with db.connect() as con:
        rows = con.execute(
            """SELECT id, title, lon, lat, start_date FROM intervention
               WHERE sector = ? AND location_precision = 'point' AND source <> 'iati'
                 AND start_date IS NOT NULL AND year(start_date) >= ?""",
            [sector, min_start_year or 0],
        ).fetchall()
        for iid, title, lon, lat, start in rows:
            site, control = site_and_control(
                lon, lat, config.SITE_RADIUS_M, config.CONTROL_INNER_M, config.CONTROL_OUTER_M
            )
            meta = {"lon": lon, "lat": lat, "sector": sector, "install_date_precision": "year"}
            for kind, geom in (("site", site), ("control", control)):
                db.upsert_aoi(
                    con, id=f"{iid}-{kind}", name=title, kind=kind, parent_point_id=iid,
                    geom_wkt=geom.wkt, install_date=start, meta=meta,
                )  # fmt: skip
    return len(rows)


# Precise locations of activities (aid activities and water points) that started in years with
# night lights on both sides. A
# coordinate named by 25 or more activities is a capital or a centroid, not a place of work.
NGO_SITE_CANDIDATES = """
WITH points AS (
    SELECT organisation_id, source || ':' || activity_id AS activity, title, lat, lon, start_date, budget_usd
    FROM ngo_activity WHERE location_precision = 'point'
    UNION ALL
    SELECT coalesce(io.organisation_id, l.organisation_id), l.source || ':' || l.source_id, l.title,
           l.lat, l.lon, l.start_date, l.budget_usd
    FROM intervention l LEFT JOIN intervention_org io
      ON io.source = l.source AND io.source_id = l.source_id AND io.role = 'implementing'
    WHERE l.source IN ('iati', 'wpdx') AND l.location_precision = 'point' AND l.lat IS NOT NULL
), shared AS (
    SELECT *, count(DISTINCT activity) OVER (PARTITION BY round(lat, 3), round(lon, 3)) AS activities_here
    FROM points WHERE organisation_id IS NOT NULL
), places AS (  -- one row per organisation and place, about 100 m apart or more
    SELECT organisation_id, round(lat, 3) AS lat, round(lon, 3) AS lon, min(start_date) AS start_date,
           max(budget_usd) AS budget_usd, any_value(title) AS title, any_value(activity) AS activity
    FROM shared
    WHERE activities_here < 25 AND year(start_date) BETWEEN ? AND ?
    GROUP BY ALL
)
SELECT *, row_number() OVER (PARTITION BY organisation_id ORDER BY budget_usd DESC NULLS LAST, start_date, lat, lon)
FROM places
"""
NGO_SITE_YEARS = (2015, 2024)  # night lights run from 2014: at least a year on each side


def add_ngo_sites(per_org: int = 3) -> tuple[int, int]:
    """Create a 1 km site and a 2-5 km control ring at places where NGOs worked: at most
    `per_org` per organisation, its largest budgets first. Only NGOs of the market are taken.

    The point id starts with the place's rank within its organisation ("ngo1-", "ngo2-"), so
    that `compute --aoi sector:ngo`, which works in id order, gives every NGO its first site
    before any gets a second. Returns (sites, organisations). Idempotent.
    """
    import hashlib

    from waterpoint import market

    db.init_db()
    with db.connect() as con:
        rated = market._features(con)
        rows = [
            r for r in con.execute(NGO_SITE_CANDIDATES, list(NGO_SITE_YEARS)).fetchall()
            if r[0] in rated and r[-1] <= per_org
        ]  # fmt: skip
        for org, lat, lon, start, _budget, title, activity, rank in rows:
            digest = hashlib.md5(f"{org}|{lat}|{lon}".encode()).hexdigest()[:10]
            point_id = f"ngo{rank}-{digest}"
            site, control = site_and_control(
                lon, lat, config.SITE_RADIUS_M, config.CONTROL_INNER_M, config.CONTROL_OUTER_M
            )
            meta = {"lon": lon, "lat": lat, "sector": "ngo", "organisation_id": org, "activity": activity,
                    "install_date_precision": "day"}  # fmt: skip
            for kind, geom in (("site", site), ("control", control)):
                db.upsert_aoi(
                    con, id=f"{point_id}-{kind}", name=title or rated[org]["name"], kind=kind,
                    parent_point_id=point_id, geom_wkt=geom.wkt, install_date=start, meta=meta,
                )  # fmt: skip
    return len(rows), len({r[0] for r in rows})


def remove_points(point_ids: list[str]) -> int:
    """Delete the AOIs of these points and their indicator values. Caches are kept."""
    removed = 0
    with db.connect() as con:
        for point_id in point_ids:
            con.execute(
                "DELETE FROM indicator_value WHERE aoi_id IN (SELECT id FROM aoi WHERE parent_point_id = ?)",
                [point_id],
            )
            deleted = con.execute(
                "DELETE FROM aoi WHERE parent_point_id = ? RETURNING id", [point_id]
            ).fetchall()
            removed += len(deleted)
    return removed


def make_provider(indicator: str, aoi: dict) -> Provider:
    if indicator == "ndvi_dry":
        from waterpoint.providers.sentinel2 import Sentinel2DrySeasonNdvi

        months = aoi["meta"].get("dry_season_months") or config.DEFAULT_DRY_SEASON_MONTHS
        return Sentinel2DrySeasonNdvi(months, config.CACHE_DIR)
    if indicator == "ntl":
        from waterpoint.providers.viirs import ViirsMonthlyNtl

        return ViirsMonthlyNtl(config.CACHE_DIR)
    if indicator in INDICATORS:
        from waterpoint.providers.gee import GEE_INDICATORS

        months = aoi["meta"].get("dry_season_months") or config.DEFAULT_DRY_SEASON_MONTHS
        return GEE_INDICATORS[indicator](config.CACHE_DIR, months)
    raise ValueError(f"unknown indicator {indicator!r}; expected one of {INDICATORS}")


def compute(
    indicator: str,
    aoi_selector: str = "all",
    today: date | None = None,
    workers: int = 1,
    echo: Callable[[str], None] = print,
) -> str:
    """Compute one indicator for the selected AOIs and upsert the results.

    Returns the final run status: 'ok', 'partial' (some AOIs failed) or 'failed'.
    """
    if indicator not in INDICATORS:
        raise ValueError(f"unknown indicator {indicator!r}; expected one of {INDICATORS}")
    today = today or date.today()
    db.init_db()
    with db.connect(read_only=True) as con:
        aois = db.list_aois(con, aoi_selector)

    lines: list[str] = []

    def say(msg: str) -> None:
        lines.append(msg)
        echo(msg)

    run_id = db.start_run(
        {"indicator": indicator, "aoi": aoi_selector, "start": str(config.START_DATE), "end": str(today)}
    )
    say(f"run {run_id}: {indicator} for {len(aois)} AOI(s), {config.START_DATE} .. {today}")
    if not aois:
        say(f"no AOI matches {aoi_selector!r}; run `pipeline load-aois` first")

    def fetch(aoi: dict):
        t0 = time.monotonic()
        provider = make_provider(indicator, aoi)
        # An indicator may reach further back than the default 2019 start.
        start = getattr(provider, "start", config.START_DATE)
        rows = provider.fetch_timeseries(shape(aoi["geometry"]), start, today)
        return provider.source, rows, time.monotonic() - t0

    # AOIs can be fetched in parallel threads (each provider already reads its
    # files in parallel, so this only helps on a fast link). All database
    # writes stay on this thread.
    failed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, aoi): aoi for aoi in aois}
        for future in as_completed(futures):
            aoi = futures[future]
            try:
                source, rows, seconds = future.result()
                with db.connect() as con:
                    db.upsert_indicator_values(con, aoi["id"], indicator, source, rows)
                n_empty = sum(r.value is None for r in rows)
                say(
                    f"  {aoi['id']}: {len(rows)} periods"
                    + (f" ({n_empty} without usable data)" if n_empty else "")
                    + f" in {seconds:.1f}s"
                )
            except Exception as exc:  # noqa: BLE001  one bad AOI must not sink the run
                failed += 1
                say(f"  {aoi['id']}: FAILED {type(exc).__name__}: {exc}")
                lines.append("".join(traceback.format_exception(exc)))

    status = "ok" if aois and not failed else ("failed" if failed == len(aois) else "partial")
    say(f"run {run_id}: {status}")
    db.finish_run(run_id, status, "\n".join(lines))
    return status
