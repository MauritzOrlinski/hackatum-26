"""From detected solar arrays to capacity, and from capacity to a verdict.

    footprint of an array (m2) x FILL_FACTOR = panel area
    panel area x KWP_PER_M2                  = capacity in kWp

An array in a later image is new unless the baseline image already has one in
the same spot. New capacity divided by the capacity a site reports is the share
found. Pure functions, no I/O.
"""

import math
from dataclasses import dataclass

# Boxes are axis-aligned, so they include the gaps between rows and some roof or ground.
FILL_FACTOR = 0.75
# About 200 Wp per m2 of module: crystalline modules convert roughly 20% of sunlight.
KWP_PER_M2 = 0.20
MIN_CONFIDENCE = 0.5
# The detector learns from 31 cm imagery. At 10 m (Sentinel-2) a solar home system is a
# fraction of one pixel, so coarser images are not read as "no panels" but skipped.
MAX_GSD_M = 0.6
# The capacity estimate is rough: finding 90% of the reported capacity counts as delivered.
TOLERANCE = 0.10
# Images from different days rarely line up exactly; this much slack still counts as the same spot.
SHIFT_M = 1.0
# Share of the reported capacity found -> verdict. Below 10% the panels count as not there.
VERDICTS = ((1.0 - TOLERANCE, "verified"), (0.1, "partial"), (0.0, "missing"))

M_PER_DEG_LAT = 110_574.0
M_PER_DEG_LON = 111_320.0  # at the equator


@dataclass(frozen=True)
class Detection:
    """One solar array: centre, size of its box on the ground, detector confidence."""

    lat: float
    lon: float
    width_m: float  # east-west
    height_m: float  # north-south
    confidence: float = 1.0

    @property
    def footprint_m2(self) -> float:
        return self.width_m * self.height_m


def offset_m(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    """Metres east and north of (lat0, lon0). Accurate enough over a few kilometres."""
    east = (lon - lon0) * M_PER_DEG_LON * math.cos(math.radians(lat0))
    north = (lat - lat0) * M_PER_DEG_LAT
    return east, north


def capacity(arrays: list[Detection]) -> dict:
    panel = sum(d.footprint_m2 for d in arrays) * FILL_FACTOR
    return {"arrays": len(arrays), "panel_m2": round(panel, 1), "kwp": round(panel * KWP_PER_M2, 2)}


def same_spot(a: Detection, b: Detection) -> bool:
    """True if one box's centre lies in the other box, give or take SHIFT_M. Neighbouring
    rows of a solar field stay separate arrays, so an extension next to old rows counts."""
    east, north = offset_m(a.lat, a.lon, b.lat, b.lon)
    return (abs(east) <= max(a.width_m, b.width_m) / 2 + SHIFT_M
            and abs(north) <= max(a.height_m, b.height_m) / 2 + SHIFT_M)  # fmt: skip


def new_arrays(baseline: list[Detection], later: list[Detection]) -> list[Detection]:
    """Arrays in the later image that the baseline image does not have."""
    return [d for d in later if not any(same_spot(d, b) for b in baseline)]


def verdict(share: float) -> str:
    for threshold, key in VERDICTS:
        if share >= threshold:
            return key
    return VERDICTS[-1][1]
