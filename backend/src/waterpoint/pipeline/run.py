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

INDICATORS = ("ndvi_dry", "ntl")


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


def make_provider(indicator: str, aoi: dict) -> Provider:
    if indicator == "ndvi_dry":
        from waterpoint.providers.sentinel2 import Sentinel2DrySeasonNdvi

        months = aoi["meta"].get("dry_season_months") or config.DEFAULT_DRY_SEASON_MONTHS
        return Sentinel2DrySeasonNdvi(months, config.CACHE_DIR)
    if indicator == "ntl":
        from waterpoint.providers.viirs import ViirsMonthlyNtl

        return ViirsMonthlyNtl(config.CACHE_DIR)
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
        rows = provider.fetch_timeseries(shape(aoi["geometry"]), config.START_DATE, today)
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
