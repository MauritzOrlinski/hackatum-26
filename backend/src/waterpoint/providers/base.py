"""The provider interface every satellite source implements."""

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from shapely.geometry.base import BaseGeometry


@dataclass
class IndicatorRow:
    period_start: date
    period_end: date
    value: float | None  # None = the source had no usable data for this period
    quality: float | None  # meaning is per indicator, see each provider
    meta: dict = field(default_factory=dict)


class Provider(Protocol):
    indicator: str  # e.g. "ndvi_dry", "ntl"
    source: str  # written to indicator_value.source

    def fetch_timeseries(
        self, aoi_geometry: BaseGeometry, start: date, end: date
    ) -> list[IndicatorRow]:
        """Indicator values for an EPSG:4326 geometry between start and end."""
        ...
