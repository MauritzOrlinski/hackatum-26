"""Outcome and context indicators per district, computed inside Earth Engine.

One request per district and indicator returns every year at once. Datasets
verified against the Earth Engine catalog (2026-11):

  indicator        dataset                                   value per district and year
  forest_loss_ha   UMD/hansen/global_forest_change_2025_v1_13  hectares of tree cover lost (2001-2025),
                                                             counted where canopy was >= 30 % in 2000
  forest_2000_ha   same                                      hectares with >= 30 % canopy in 2000 (baseline)
  ntl_mean         NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG        mean night-time radiance (2014-)
  ndvi_mean        MODIS/061/MOD13Q1                         mean NDVI over the year, good pixels only
  rain_mm          UCSB-CHC/CHIRPS/V3/PENTAD                 rainfall in mm
  population       WorldPop/GP/100m/pop                      people (2000-2020)

These are regional outcomes: they describe a district, not any organisation's
work. Linking them to organisations goes through the `region_sector_org` view.
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, date, datetime

from waterpoint.db import core as db
from waterpoint.providers.viirs import init_ee

HANSEN = "UMD/hansen/global_forest_change_2025_v1_13"
HANSEN_LAST_YEAR = 2025
CANOPY_THRESHOLD = 30  # per cent canopy cover in 2000 that counts as forest


def _stack(ee, years, image_for_year):
    """One image with a band per year, named y2001, y2002, ..."""
    return ee.Image.cat([image_for_year(y).rename(f"y{y}") for y in years])


def _year(ee, collection, y):
    return collection.filterDate(f"{y}-01-01", f"{y + 1}-01-01")


def _forest(ee, region, last_year):
    gfc = ee.Image(HANSEN)
    forest = gfc.select("treecover2000").gte(CANOPY_THRESHOLD)
    hectares = ee.Image.pixelArea().divide(10_000)
    groups = (
        hectares.updateMask(forest.And(gfc.select("lossyear").gt(0)))
        .addBands(gfc.select("lossyear"))
        .reduceRegion(ee.Reducer.sum().group(1, "year"), region, scale=30, maxPixels=1e11, tileScale=4)
        .get("groups")
    )
    baseline = hectares.updateMask(forest).reduceRegion(
        ee.Reducer.sum(), region, scale=30, maxPixels=1e11, tileScale=4
    )
    result = ee.Dictionary({"groups": groups, "baseline": baseline.get("area")}).getInfo()
    by_year = {2000 + g["year"]: g["sum"] for g in result["groups"] or []}
    rows = [("forest_loss_ha", y, by_year.get(y, 0.0)) for y in range(2001, HANSEN_LAST_YEAR + 1)]
    return [*rows, ("forest_2000_ha", 2000, result["baseline"] or 0.0)]


def _annual(indicator, dataset, first_year, reducer, scale, image_for_year, last_year_offset=1):
    """Build a fetch function for an indicator that is one image per calendar year."""

    def fetch(ee, region, last_year):
        years = list(range(first_year, last_year + 1))
        stack = _stack(ee, years, lambda y: image_for_year(ee, ee.ImageCollection(dataset), y))
        ee_reducer = ee.Reducer.sum() if reducer == "sum" else ee.Reducer.mean()
        stats = stack.reduceRegion(ee_reducer, region, scale=scale, maxPixels=1e11, tileScale=4).getInfo()
        return [(indicator, y, stats.get(f"y{y}")) for y in years]

    fetch.dataset = dataset
    return fetch


def _modis_ndvi(ee, col, y):
    def good(img):
        return img.select("NDVI").multiply(0.0001).updateMask(img.select("SummaryQA").lte(1))

    return _year(ee, col, y).map(good).mean()


# Malaria Atlas Project, Weiss et al. 2020. These two assets replace the catalogue entry
# Oxford/MAP/accessibility_to_healthcare_2019, which Earth Engine now reports as corrupted
# (checked 2026-11-28).
HEALTH_ACCESS = "projects/malariaatlasproject/assets/accessibility/accessibility_to_healthcare/2019"
HEALTH_ACCESS_WALKING = HEALTH_ACCESS + "_walking_only"
HEALTH_ACCESS_YEAR = 2019


def _health_access(ee, region, last_year):
    """Mean travel time in minutes to the nearest hospital or clinic, on foot and with
    motorised transport. One map, for 2019, on a grid of about 1 km."""
    image = ee.Image(HEALTH_ACCESS_WALKING).rename("walk").addBands(ee.Image(HEALTH_ACCESS).rename("motor"))
    stats = image.reduceRegion(ee.Reducer.mean(), region, scale=1000, maxPixels=1e11, tileScale=4).getInfo()
    return [
        ("health_walk_min", HEALTH_ACCESS_YEAR, stats.get("walk")),
        ("health_motor_min", HEALTH_ACCESS_YEAR, stats.get("motor")),
    ]


_health_access.dataset = HEALTH_ACCESS
_forest.dataset = HANSEN
INDICATORS = {
    "forest": _forest,  # writes forest_loss_ha and forest_2000_ha
    "ntl_mean": _annual(
        "ntl_mean", "NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG", 2014, "mean", 500,
        lambda ee, col, y: _year(ee, col, y).select("avg_rad").mean(),
    ),
    "ndvi_mean": _annual("ndvi_mean", "MODIS/061/MOD13Q1", 2001, "mean", 500, _modis_ndvi),
    "rain_mm": _annual(
        "rain_mm", "UCSB-CHC/CHIRPS/V3/PENTAD", 2001, "mean", 5566,
        lambda ee, col, y: _year(ee, col, y).select("precipitation").sum(),
    ),
    "health_access": _health_access,  # writes health_walk_min and health_motor_min
    "population": _annual(
        "population", "WorldPop/GP/100m/pop", 2000, "sum", 92.77,
        lambda ee, col, y: col.filter(ee.Filter.eq("year", y)).select("population").mosaic(),
    ),
}  # fmt: skip
LAST_YEAR = {"population": 2020}  # datasets that have stopped


def _fetch_region(indicator: str, geometry: dict, last_year: int, attempts: int = 4):
    """All years of one indicator for one region, retrying when Earth Engine is busy."""
    import ee

    init_ee()
    for attempt in range(attempts):
        try:
            return INDICATORS[indicator](ee, ee.Geometry(geometry), last_year)
        except ee.EEException as exc:
            busy = "Too many" in str(exc) or "timed out" in str(exc) or "Quota" in str(exc)
            if not busy or attempt == attempts - 1:
                raise
            time.sleep(15 * (attempt + 1))
    return []


def compute_regions(
    indicator: str,
    countries: list[str] | None = None,
    level: int = 2,
    workers: int = 3,
    today: date | None = None,
    echo=print,
) -> tuple[int, int]:
    """Compute one indicator for every region not done yet. Returns (done, failed)."""
    if indicator not in INDICATORS:
        raise ValueError(f"unknown region indicator {indicator!r}; expected one of {list(INDICATORS)}")
    last_complete_year = (today or date.today()).year - 1
    last_year = min(last_complete_year, LAST_YEAR.get(indicator, last_complete_year))
    marker = {"forest": "forest_loss_ha", "health_access": "health_walk_min"}.get(indicator, indicator)
    source = f"gee/{INDICATORS[indicator].dataset}"

    db.init_db()
    with db.connect(read_only=True) as con:
        todo = con.execute(
            """SELECT r.id, r.country, r.name, ST_AsGeoJSON(r.geom) FROM region r
               WHERE r.level = ? AND (? OR list_contains(?, r.country))
                 AND NOT EXISTS (SELECT 1 FROM region_indicator i WHERE i.region_id = r.id AND i.indicator = ?)
               ORDER BY r.country, r.name""",
            [level, not countries, countries or [], marker],
        ).fetchall()
    echo(f"{indicator}: {len(todo)} regions to compute (years up to {last_year})")

    done = failed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_fetch_region, indicator, json.loads(geojson), last_year): (rid, country, name)
            for rid, country, name, geojson in todo
        }
        for future in as_completed(futures):
            rid, country, name = futures[future]
            try:
                values = future.result()
                now = datetime.now(UTC).replace(tzinfo=None)
                with db.connect() as con:
                    con.executemany(
                        "INSERT OR REPLACE INTO region_indicator VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [
                            (rid, ind, date(y, 1, 1), date(y, 12, 31), value, source, now)
                            for ind, y, value in values
                        ],
                    )
            except Exception as exc:  # noqa: BLE001  one bad region must not sink the run; rerun picks it up
                failed += 1
                echo(f"  {country} {name}: FAILED {type(exc).__name__}: {str(exc)[:160]}")
                continue
            done += 1
            if done % 50 == 0:
                echo(f"  {done}/{len(todo)} regions done")
    echo(f"{indicator}: {done} regions done, {failed} failed")
    return done, failed
