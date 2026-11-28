"""Cheap indicators computed entirely inside Google Earth Engine.

Earth Engine does the pixel work and returns one number per AOI and period, so
each AOI costs one small request per indicator (seconds), with nothing
downloaded. Same credentials as night lights (see providers/viirs.py).

Datasets, verified against the Earth Engine catalog (2026-11):

  indicator        dataset                                      band / method
  ndvi_dry_modis   MODIS/061/MOD13Q1 (250 m, 16-day, 2000-)     NDVI x 0.0001, SummaryQA <= 1,
                                                                per-pixel median over the dry season
  dw_crops_dry     GOOGLE/DYNAMICWORLD/V1 (10 m, 2015-)         mean `crops` probability, dry season
  dw_built         GOOGLE/DYNAMICWORLD/V1                       mean `built` probability, calendar year
  buildings        GOOGLE/Research/open-buildings-temporal/v1   sum of `building_fractional_count`
                   (annual, 2016-2023 only)                     / AOI area = buildings per km2
  rain             UCSB-CHC/CHIRPS/V3/PENTAD (5.5 km, 1981-)    total precipitation, calendar year (mm)

`quality` is the mean number of valid observations per pixel where the
indicator is a composite of several images, otherwise empty.
"""

import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry

from waterpoint.pipeline.geometry import geom_hash, reproject, utm_epsg
from waterpoint.pipeline.periods import dry_seasons
from waterpoint.providers.base import IndicatorRow
from waterpoint.providers.viirs import init_ee

CACHE_COLUMNS = ["period_start", "period_end", "value", "quality"]


def calendar_years(start: date, end: date) -> list[tuple[date, date]]:
    """Complete calendar years inside [start, end]; a running year is left out."""
    return [
        (date(y, 1, 1), date(y, 12, 31))
        for y in range(start.year, end.year + 1)
        if date(y, 1, 1) >= start and date(y, 12, 31) <= end
    ]


def area_km2(geometry: BaseGeometry) -> float:
    c = geometry.centroid
    return reproject(geometry, 4326, utm_epsg(c.x, c.y)).area / 1e6


class GeeIndicator:
    """Base class: subclasses say which periods exist and how to build one image per period."""

    indicator: str
    dataset: str
    start: date  # earliest period worth fetching for this indicator
    end: date | None = None  # last date the dataset covers, if it has stopped
    reducer = "mean"  # how pixels are combined over the AOI
    scale: float | None = None  # metres; None = the dataset's native scale
    has_quality = True  # False when image() returns only a `value` band
    lag_days = 45  # a period is final (and cached) this long after it ended

    def __init__(self, cache_dir: Path, dry_season_months: list[int] | None = None):
        self.cache_dir = Path(cache_dir) / "gee" / self.indicator
        self.months = dry_season_months or [12, 1, 2]

    @property
    def source(self) -> str:
        return f"gee/{self.dataset}"

    # --- to implement ------------------------------------------------------

    def periods(self, start: date, end: date) -> list[tuple[date, date]]:
        raise NotImplementedError

    def image(self, ee, s: date, e: date, region):
        """ee.Image for one period with a band `value` and optionally `quality`."""
        raise NotImplementedError

    def finish(self, value: float, geometry: BaseGeometry) -> float:
        return value

    # --- public interface ----------------------------------------------------

    def fetch_timeseries(self, aoi_geometry: BaseGeometry, start: date, end: date) -> list[IndicatorRow]:
        start = max(start, self.start)
        data_end = min(end, self.end) if self.end else end
        periods = self.periods(start, data_end)

        path = self.cache_dir / f"{geom_hash(aoi_geometry)}.parquet"
        cached = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=CACHE_COLUMNS)
        have = set(cached["period_start"])
        todo = [p for p in periods if p[0] not in have]

        fresh = pd.DataFrame(columns=CACHE_COLUMNS)
        if todo:
            fresh = pd.DataFrame(self._query_with_retry(aoi_geometry, todo), columns=CACHE_COLUMNS)
            final = fresh[fresh["period_end"].map(lambda e: e + timedelta(days=self.lag_days) < end)]
            if len(final):
                merged = final if cached.empty else pd.concat([cached, final])
                path.parent.mkdir(parents=True, exist_ok=True)
                merged.sort_values("period_start").to_parquet(path, index=False)

        known = {r.period_start: r for r in [*cached.itertuples(), *fresh.itertuples()]}
        rows = []
        for s, e in periods:
            r = known.get(s)
            if r is None:
                continue
            value = None if pd.isna(r.value) else self.finish(float(r.value), aoi_geometry)
            rows.append(
                IndicatorRow(
                    period_start=s,
                    period_end=e,
                    value=value,
                    quality=None if pd.isna(r.quality) else float(r.quality),
                    meta={"partial_period": e > end},
                )
            )
        return rows

    def _query_with_retry(self, geometry, periods, attempts: int = 5):
        """Earth Engine refuses requests while too many are running; wait and try again."""
        for attempt in range(attempts):
            try:
                return self._query(geometry, periods)
            except Exception as exc:
                if "Too many" not in str(exc) or attempt == attempts - 1:
                    raise
                time.sleep(20 * (attempt + 1))
        return []

    # --- network (mocked in tests) -------------------------------------------

    def _query(self, geometry: BaseGeometry, periods: list[tuple[date, date]]) -> list[dict]:
        """One Earth Engine round trip: the AOI statistic for every period.

        All periods are stacked into one image (bands v0, v1, ... and q0, q1, ...)
        and reduced in a single aggregation; Earth Engine limits how many
        aggregations may run at once.
        """
        import ee

        init_ee()
        region = ee.Geometry(mapping(geometry))
        bands = []
        for i, (s, e) in enumerate(periods):
            img = self.image(ee, s, e, region)
            names, new = (
                (["value", "quality"], [f"v{i}", f"q{i}"]) if self.has_quality else (["value"], [f"v{i}"])
            )
            bands.append(img.select(names, new))
        stats = (
            ee.Image.cat(bands)
            .reduceRegion(
                reducer=ee.Reducer.sum() if self.reducer == "sum" else ee.Reducer.mean(),
                geometry=region,
                scale=self.scale_for(ee, geometry),
                maxPixels=1e10,
                tileScale=4,
            )
            .getInfo()
        )
        return [
            {"period_start": s, "period_end": e, "value": stats.get(f"v{i}"), "quality": stats.get(f"q{i}")}
            for i, (s, e) in enumerate(periods)
        ]

    def scale_for(self, ee, geometry: BaseGeometry):
        """Pixel size in metres for this AOI; subclasses may coarsen it for very large areas."""
        return self.scale if self.scale else self.native_scale(ee)

    def native_scale(self, ee):
        return ee.ImageCollection(self.dataset).first().select(0).projection().nominalScale()

    # --- helpers for subclasses ------------------------------------------------

    @staticmethod
    def _days(ee, collection, s: date, e: date):
        return collection.filterDate(s.isoformat(), (e + timedelta(days=1)).isoformat())

    @staticmethod
    def _or_empty(ee, collection, image):
        """`image`, or a fully masked one when the period has no scenes (value -> null)."""
        empty = ee.Image.constant([0, 0]).rename(["value", "quality"]).updateMask(ee.Image.constant(0))
        return ee.Image(ee.Algorithms.If(collection.size().gt(0), image, empty))


class ModisDryNdvi(GeeIndicator):
    indicator = "ndvi_dry_modis"
    dataset = "MODIS/061/MOD13Q1"
    start = date(2012, 1, 1)  # long "before" period; the archive goes back to 2000
    scale = 250

    def periods(self, start, end):
        return [(s, e) for _, s, e in dry_seasons(self.months, start, end)]

    def image(self, ee, s, e, region):
        def good(img):  # SummaryQA: 0 good, 1 marginal, 2 snow/ice, 3 cloudy
            return img.select("NDVI").multiply(0.0001).updateMask(img.select("SummaryQA").lte(1))

        col = self._days(ee, ee.ImageCollection(self.dataset), s, e)
        ndvi = col.map(good)
        return self._or_empty(ee, col, ndvi.median().rename("value").addBands(ndvi.count().rename("quality")))


class DynamicWorldBand(GeeIndicator):
    dataset = "GOOGLE/DYNAMICWORLD/V1"
    start = date(2016, 1, 1)
    scale = 10
    band: str

    def scale_for(self, ee, geometry):
        # Averaging 10 m pixels over thousands of km2 for years of scenes exceeds
        # Earth Engine's time limit; at 30 m the mean is practically the same.
        return 30 if area_km2(geometry) > 1500 else self.scale

    def image(self, ee, s, e, region):
        col = self._days(ee, ee.ImageCollection(self.dataset).filterBounds(region), s, e).select(self.band)
        return self._or_empty(ee, col, col.mean().rename("value").addBands(col.count().rename("quality")))


class DynamicWorldCropsDry(DynamicWorldBand):
    """Cropland share in the dry season: gardens that stay green need water."""

    indicator = "dw_crops_dry"
    band = "crops"

    def periods(self, start, end):
        return [(s, e) for _, s, e in dry_seasons(self.months, start, end)]


class DynamicWorldBuilt(DynamicWorldBand):
    indicator = "dw_built"
    band = "built"

    def periods(self, start, end):
        return calendar_years(start, end)


class BuildingDensity(GeeIndicator):
    indicator = "buildings"
    dataset = "GOOGLE/Research/open-buildings-temporal/v1"
    start = date(2016, 1, 1)
    end = date(2023, 12, 31)  # the dataset has one layer per year, 2016-2023
    reducer = "sum"

    has_quality = False

    def periods(self, start, end):
        return calendar_years(start, end)

    def image(self, ee, s, e, region):
        col = self._days(ee, ee.ImageCollection(self.dataset).filterBounds(region), s, e)
        return self._or_empty(ee, col, col.select("building_fractional_count").mosaic().rename("value"))

    def finish(self, value, geometry):
        return value / area_km2(geometry)  # building count -> buildings per km2


class Rainfall(GeeIndicator):
    """Context, not an outcome: a wet year greens site and control alike."""

    indicator = "rain"
    dataset = "UCSB-CHC/CHIRPS/V3/PENTAD"
    start = date(2012, 1, 1)
    scale = 5566

    has_quality = False

    def periods(self, start, end):
        return calendar_years(start, end)

    def image(self, ee, s, e, region):
        col = self._days(ee, ee.ImageCollection(self.dataset), s, e)
        return self._or_empty(ee, col, col.select("precipitation").sum().rename("value"))


class DynamicWorldTrees(DynamicWorldBand):
    """Tree cover share per year: shows regrowth, which the forest loss data cannot."""

    indicator = "dw_trees"
    band = "trees"

    def periods(self, start, end):
        return calendar_years(start, end)


class ForestLossShare(GeeIndicator):
    """Per cent of the area's year-2000 forest (canopy >= 30 %) lost in each year."""

    indicator = "forest_loss_pct"
    dataset = "UMD/hansen/global_forest_change_2025_v1_13"
    start = date(2001, 1, 1)
    end = date(2025, 12, 31)
    scale = 30
    has_quality = False

    def periods(self, start, end):
        return calendar_years(start, end)

    def image(self, ee, s, e, region):
        gfc = ee.Image(self.dataset)
        lost = gfc.select("lossyear").eq(s.year - 2000).unmask(0)
        return lost.updateMask(gfc.select("treecover2000").gte(30)).multiply(100).rename("value")


GEE_INDICATORS = {
    cls.indicator: cls
    for cls in (
        ModisDryNdvi,
        DynamicWorldCropsDry,
        DynamicWorldBuilt,
        BuildingDensity,
        Rainfall,
        DynamicWorldTrees,
        ForestLossShare,
    )
}
