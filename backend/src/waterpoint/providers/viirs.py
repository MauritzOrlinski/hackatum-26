"""Monthly night lights from VIIRS DNB composites via Google Earth Engine.

Verified against the Earth Engine catalog (2026-11):
  dataset  NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG  (stray-light corrected, monthly)
  bands    avg_rad  average radiance, nW/cm2/sr, ~464 m
           cf_cvg   number of cloud-free observations per pixel
  The catalog currently ends about two months before today.

value   = mean avg_rad over the AOI (pixels weighted by their overlap)
quality = mean cf_cvg over the AOI; low values mean few cloud-free nights

Credentials (read from `.env`):
  EE_PROJECT              Google Cloud project registered for Earth Engine
  EE_SERVICE_ACCOUNT_KEY  optional path to a service-account JSON key; without
                          it the login from `uv run earthengine authenticate`
                          is used
"""

import json
import logging
import os
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry

from waterpoint.pipeline.geometry import geom_hash
from waterpoint.pipeline.periods import month_end, next_month
from waterpoint.providers.base import IndicatorRow

log = logging.getLogger(__name__)

DATASET = "NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG"
RADIANCE_BAND = "avg_rad"
COVERAGE_BAND = "cf_cvg"

_initialized = False


def init_ee() -> None:
    global _initialized
    if _initialized:
        return
    import ee

    project = os.getenv("EE_PROJECT")
    if not project:
        raise RuntimeError(
            "EE_PROJECT is not set. Add your Earth Engine Cloud project id to .env (see README)."
        )
    key_file = os.getenv("EE_SERVICE_ACCOUNT_KEY")
    if key_file:
        email = json.loads(Path(key_file).read_text())["client_email"]
        ee.Initialize(ee.ServiceAccountCredentials(email, key_file), project=project)
    else:
        ee.Initialize(project=project)
    _initialized = True


class ViirsMonthlyNtl:
    indicator = "ntl"
    source = f"gee/{DATASET}"
    start = date(2014, 1, 1)  # the stray-light corrected series begins in 2014

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir) / "viirs_ntl"

    def fetch_timeseries(
        self, aoi_geometry: BaseGeometry, start: date, end: date
    ) -> list[IndicatorRow]:
        path = self.cache_dir / f"{geom_hash(aoi_geometry)}.parquet"
        cached = pd.read_parquet(path) if path.exists() else pd.DataFrame(
            columns=["month", RADIANCE_BAND, COVERAGE_BAND]
        )

        # Published months never change, so only ask for months after the
        # last cached one.
        fetch_from = start
        if len(cached):
            fetch_from = max(start, next_month(max(cached["month"])))
        if fetch_from <= end:
            new = pd.DataFrame(
                self._query(aoi_geometry, fetch_from, end),
                columns=["month", RADIANCE_BAND, COVERAGE_BAND],
            )
            if len(new):
                cached = pd.concat([cached, new]) if len(cached) else new
                cached = cached.drop_duplicates("month", keep="last").sort_values("month")
                path.parent.mkdir(parents=True, exist_ok=True)
                cached.to_parquet(path, index=False)

        rows = []
        for r in cached.itertuples():
            if not (start <= r.month <= end):
                continue
            rad, cov = getattr(r, RADIANCE_BAND), getattr(r, COVERAGE_BAND)
            rows.append(
                IndicatorRow(
                    period_start=r.month,
                    period_end=month_end(r.month),
                    value=None if pd.isna(rad) else float(rad),
                    quality=None if pd.isna(cov) else float(cov),
                    meta={"quality_unit": "mean cloud-free observations"},
                )
            )
        return rows

    # --- network (mocked in tests) -----------------------------------------

    def _query(self, geometry: BaseGeometry, start: date, end: date) -> list[dict]:
        """One Earth Engine round trip: AOI mean of both bands for every month."""
        import ee

        init_ee()
        region = ee.Geometry(mapping(geometry))
        collection = (
            ee.ImageCollection(DATASET)
            .filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat())
            .select([RADIANCE_BAND, COVERAGE_BAND])
        )

        def reduce(img):
            stats = img.reduceRegion(
                reducer=ee.Reducer.mean(),
                geometry=region,
                scale=img.select(RADIANCE_BAND).projection().nominalScale(),
                maxPixels=1e9,
            )
            # Keep the keys even when the AOI is fully masked that month.
            return ee.Feature(None, {
                "month": img.date().format("YYYY-MM-dd"),
                RADIANCE_BAND: stats.get(RADIANCE_BAND),
                COVERAGE_BAND: stats.get(COVERAGE_BAND),
            })

        features = ee.FeatureCollection(collection.map(reduce)).getInfo()["features"]
        return [
            {
                "month": date.fromisoformat(f["properties"]["month"]),
                RADIANCE_BAND: f["properties"].get(RADIANCE_BAND),
                COVERAGE_BAND: f["properties"].get(COVERAGE_BAND),
            }
            for f in features
        ]
