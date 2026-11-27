"""Dry-season NDVI from Sentinel-2 L2A via Element 84 Earth Search (no auth).

Verified against the live catalog (2026-11):
  STAC API    https://earth-search.aws.element84.com/v1
  collection  sentinel-2-l2a
  assets      red (B04, 10 m), nir (B08, 10 m), scl (scene classification, 20 m)

Reflectance offset: scenes from processing baseline 04.00 on advertise
`raster:bands.offset = -0.1`, but in Earth Search's COGs that offset is already
applied to the pixels. Checked 2026-11 by comparing 13 scenes (2022-2026) with
Planetary Computer's raw copies: all differ by ~1000 DN, including scenes whose
`earthsearch:boa_offset_applied` flag says false. The flag is therefore not
trusted and NDVI is computed from the pixel values as they are.

Method, per AOI and dry season:
  1. every scene with tile cloud cover < `max_cloud` is read for the AOI's
     bounding box only (COG range requests); where tiles overlap, one scene
     per day is kept
  2. per scene: pixels inside the AOI that are cloud-free according to SCL give
     a median NDVI and a valid-pixel fraction (cached as Parquet)
  3. season value = median of the per-scene medians over scenes with
     valid fraction >= `min_valid_fraction`
     quality      = mean valid-pixel fraction over all scenes covering the AOI
"""

from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from shapely.geometry import box, shape
from shapely.geometry.base import BaseGeometry

from waterpoint.pipeline.geometry import geom_hash, reproject, utm_epsg
from waterpoint.pipeline.periods import dry_seasons
from waterpoint.providers.base import IndicatorRow

STAC_URL = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
BANDS = ["red", "nir", "scl"]
# SCL classes treated as clear: 2 dark area, 4 vegetation, 5 bare soil,
# 6 water, 7 unclassified. Dropped: 0 no data, 1 saturated, 3 cloud shadow,
# 8/9 cloud, 10 cirrus, 11 snow.
CLEAR_SCL = (2, 4, 5, 6, 7)

SCENE_COLUMNS = ["date", "ndvi_median", "ndvi_mean", "valid_fraction", "data_fraction"]


def scene_stats(red: np.ndarray, nir: np.ndarray, scl: np.ndarray, inside: np.ndarray) -> dict:
    """NDVI statistics for one scene. `inside` is the boolean AOI mask."""
    red = red.astype("float64")
    nir = nir.astype("float64")
    has_data = inside & (red > 0) & (nir > 0)  # 0 is the nodata value
    valid = has_data & np.isin(scl, CLEAR_SCL)
    n_inside = int(inside.sum())
    if not valid.any():
        ndvi_median = ndvi_mean = None
    else:
        ndvi = (nir[valid] - red[valid]) / (nir[valid] + red[valid])
        ndvi_median, ndvi_mean = float(np.median(ndvi)), float(ndvi.mean())
    return {
        "ndvi_median": ndvi_median,
        "ndvi_mean": ndvi_mean,
        "valid_fraction": float(valid.sum() / n_inside) if n_inside else 0.0,
        "data_fraction": float(has_data.sum() / n_inside) if n_inside else 0.0,
    }


def one_item_per_day(items: list, geometry: BaseGeometry) -> list:
    """Drop redundant scenes so every pixel is downloaded once.

    An AOI in the overlap of two MGRS tiles (or with a reprocessed duplicate)
    has several items per acquisition day holding the same data. For each day,
    keep a single item whose footprint covers the whole AOI, preferring the
    tile that does so most often. Days where no single item covers the AOI
    keep all their items and are mosaicked on load.
    """
    aoi_box = box(*geometry.bounds)

    def tile(item):
        return item.properties.get("grid:code") or item.id.split("_")[1]

    covering = [i for i in items if i.geometry and shape(i.geometry).contains(aoi_box)]
    tile_counts = Counter(tile(i) for i in covering)
    covering_ids = {i.id for i in covering}

    by_day: dict = {}
    for item in items:
        by_day.setdefault(item.datetime.date(), []).append(item)

    kept = []
    for day_items in by_day.values():
        full = [i for i in day_items if i.id in covering_ids]
        if full:
            kept.append(max(full, key=lambda i: (tile_counts[tile(i)], i.id)))
        else:
            kept.extend(day_items)
    return kept


class Sentinel2DrySeasonNdvi:
    indicator = "ndvi_dry"
    source = f"earth-search/{COLLECTION}"

    def __init__(
        self,
        dry_season_months: list[int],
        cache_dir: Path,
        max_cloud: float = 80,
        min_valid_fraction: float = 0.5,
        read_threads: int = 32,
    ):
        self.months = dry_season_months
        self.cache_dir = Path(cache_dir) / "s2_ndvi"
        self.max_cloud = max_cloud
        self.min_valid_fraction = min_valid_fraction
        self.read_threads = read_threads  # reads are HTTP-bound, so many threads help

    # --- public interface -------------------------------------------------

    def fetch_timeseries(
        self, aoi_geometry: BaseGeometry, start: date, end: date
    ) -> list[IndicatorRow]:
        rows = []
        for year, s, e in dry_seasons(self.months, start, end):
            scenes = self._season_scenes(aoi_geometry, s, e, today=end)
            rows.append(self._aggregate(year, s, e, scenes, partial=e > end))
        return rows

    # --- per-season work --------------------------------------------------

    def _aggregate(self, year, s, e, scenes: pd.DataFrame, partial: bool) -> IndicatorRow:
        covering = scenes[scenes["data_fraction"] > 0]
        used = covering[covering["valid_fraction"] >= self.min_valid_fraction]
        return IndicatorRow(
            period_start=s,
            period_end=e,
            value=float(used["ndvi_median"].median()) if len(used) else None,
            quality=float(covering["valid_fraction"].mean()) if len(covering) else 0.0,
            meta={
                "season": year,
                "n_scenes": len(covering),
                "n_scenes_used": len(used),
                "partial_season": partial,
            },
        )

    def _season_scenes(self, geometry, s: date, e: date, today: date) -> pd.DataFrame:
        """Per-scene stats for one season, from the Parquet cache if possible."""
        path = self.cache_dir / geom_hash(geometry) / f"{s}_{e}_cloud{self.max_cloud:g}.parquet"
        if path.exists():
            return pd.read_parquet(path)

        items = self._search(geometry, s, min(e, today))
        records = []
        if items:
            ds, inside = self._load(items, geometry)
            for t in ds.time.values:
                sl = ds.sel(time=t)
                stats = scene_stats(sl.red.values, sl.nir.values, sl.scl.values, inside)
                records.append({"date": pd.Timestamp(t).date(), **stats})
        scenes = pd.DataFrame(records, columns=SCENE_COLUMNS)

        # Only cache seasons that are over (plus a week for late ingestion),
        # so an in-progress season is refreshed on every run.
        if e + timedelta(days=7) < today:
            path.parent.mkdir(parents=True, exist_ok=True)
            scenes.to_parquet(path)
        return scenes

    # --- network (mocked in tests) -----------------------------------------

    def _search(self, geometry: BaseGeometry, s: date, e: date) -> list:
        import pystac_client

        client = pystac_client.Client.open(STAC_URL)
        search = client.search(
            collections=[COLLECTION],
            bbox=geometry.bounds,
            datetime=f"{s.isoformat()}T00:00:00Z/{e.isoformat()}T23:59:59Z",
            query={"eo:cloud_cover": {"lt": self.max_cloud}},
        )
        return one_item_per_day(list(search.items()), geometry)

    def _load(self, items: list, geometry: BaseGeometry):
        """Read the AOI bounding box of every scene. Returns (dataset, inside mask)."""
        import odc.geo.xr
        import odc.stac
        from rasterio.features import geometry_mask

        centroid = geometry.centroid
        epsg = utm_epsg(centroid.x, centroid.y)
        odc.stac.configure_rio(cloud_defaults=True, aws={"aws_unsigned": True})
        ds = odc.stac.load(
            items,
            bands=BANDS,
            bbox=geometry.bounds,
            crs=f"EPSG:{epsg}",
            resolution=10,
            resampling="nearest",
            groupby="solar_day",
            chunks={},
        ).compute(scheduler="threads", num_workers=self.read_threads)
        inside = geometry_mask(
            [reproject(geometry, 4326, epsg)],
            out_shape=(ds.sizes["y"], ds.sizes["x"]),
            transform=ds.odc.geobox.transform,
            invert=True,
        )
        return ds, inside
