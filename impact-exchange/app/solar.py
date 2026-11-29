"""Solar check: are the panels an NGO reports actually there?

solar/detect.py finds solar arrays in very-high-resolution satellite images of a
project site, one image from before the project and one from after. This module
turns those detections into the capacity that was added at the site and compares
it with the capacity the NGO reports:

    footprint of an array (m²) x FILL_FACTOR = panel area
    panel area x KWP_PER_M2                  = capacity in kWp

Only arrays within the site radius and above the confidence threshold count. An
array in the "after" image is new unless the "before" image already has one in the
same spot. Pure functions, no I/O.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

# Boxes are axis-aligned, so they include the gaps between rows and some roof or ground.
FILL_FACTOR = 0.75
# About 200 Wp per m² of module: crystalline modules convert roughly 20% of sunlight.
KWP_PER_M2 = 0.20
RADIUS_M = 300.0
MIN_CONFIDENCE = 0.5
# The detector learns from 31 cm imagery. At 10 m (Sentinel-2) a solar home system is a
# fraction of one pixel, so coarser images are refused instead of read as "no panels".
MAX_GSD_M = 0.6
# The capacity estimate is rough, so finding 90% of the reported capacity counts as delivered.
TOLERANCE = 0.10
# A site where nothing is found keeps 1% of its score: best-value money skips it, but the
# price of impact stays a number.
MIN_CREDIT = 0.01
# Images from different days rarely line up exactly; this much slack still counts as the same spot.
SHIFT_M = 1.0
# How many arrays per image the site map keeps.
MAP_LIMIT = 600

# Share of the reported capacity found -> verdict. Below 10% we treat the panels as not there.
VERDICTS = ((1.0 - TOLERANCE, "verified", "Verified"), (0.1, "partial", "Partly found"), (0.0, "missing", "Not found"))

M_PER_DEG_LAT = 110_574.0
M_PER_DEG_LON = 111_320.0  # at the equator


@dataclass(frozen=True)
class Detection:
    """One solar array: centre, size of its box on the ground, detector confidence."""
    lat: float
    lon: float
    width_m: float   # east-west
    height_m: float  # north-south
    confidence: float = 1.0

    @property
    def footprint_m2(self) -> float:
        return self.width_m * self.height_m


def offset_m(lat0: float, lon0: float, lat: float, lon: float) -> Tuple[float, float]:
    """Metres east and north of (lat0, lon0). Accurate enough over a few kilometres."""
    east = (lon - lon0) * M_PER_DEG_LON * math.cos(math.radians(lat0))
    north = (lat - lat0) * M_PER_DEG_LAT
    return east, north


def distance_m(lat0: float, lon0: float, lat: float, lon: float) -> float:
    return math.hypot(*offset_m(lat0, lon0, lat, lon))


def site_arrays(detections: Iterable[Detection], lat: float, lon: float, radius_m: float = RADIUS_M,
                min_confidence: float = MIN_CONFIDENCE) -> List[Detection]:
    return [d for d in detections
            if d.confidence >= min_confidence and distance_m(lat, lon, d.lat, d.lon) <= radius_m]


def capacity(arrays: Sequence[Detection]) -> dict:
    panel = sum(d.footprint_m2 for d in arrays) * FILL_FACTOR
    return {"arrays": len(arrays), "panel_m2": round(panel, 1), "kwp": round(panel * KWP_PER_M2, 1)}


def same_spot(a: Detection, b: Detection, lat0: float, lon0: float) -> bool:
    """True if one box's centre lies in the other box, give or take SHIFT_M. Neighbouring
    rows of a solar field stay separate arrays, so an extension next to old rows counts."""
    ax, ay = offset_m(lat0, lon0, a.lat, a.lon)
    bx, by = offset_m(lat0, lon0, b.lat, b.lon)
    return (abs(ax - bx) <= max(a.width_m, b.width_m) / 2 + SHIFT_M
            and abs(ay - by) <= max(a.height_m, b.height_m) / 2 + SHIFT_M)


def verdict(share: float) -> Tuple[str, str]:
    for threshold, key, label in VERDICTS:
        if share >= threshold:
            return key, label
    return VERDICTS[-1][1], VERDICTS[-1][2]


def credit(share: float) -> float:
    """Share of the committee's score a project keeps: all of it from 90% delivered, less below."""
    return max(MIN_CREDIT, min(1.0, share / (1.0 - TOLERANCE)))


def check(before: Iterable[Detection], after: Iterable[Detection], lat: float, lon: float, reported_kwp: float,
          radius_m: float = RADIUS_M, min_confidence: float = MIN_CONFIDENCE) -> dict:
    """Compare the capacity added at the site with the capacity the NGO reports."""
    if not reported_kwp or reported_kwp <= 0:
        raise ValueError("reported_kwp must be positive")
    old = site_arrays(before, lat, lon, radius_m, min_confidence)
    now = site_arrays(after, lat, lon, radius_m, min_confidence)
    is_new = [not any(same_spot(d, o, lat, lon) for o in old) for d in now]
    new = [d for d, flag in zip(now, is_new) if flag]
    added_kwp = sum(d.footprint_m2 for d in new) * FILL_FACTOR * KWP_PER_M2
    share = added_kwp / reported_kwp
    key, label = verdict(share)

    def box(d: Detection, **extra) -> dict:
        x, y = offset_m(lat, lon, d.lat, d.lon)
        return dict(x=round(x, 1), y=round(y, 1), w=round(d.width_m, 1), h=round(d.height_m, 1), **extra)

    return {
        "before": capacity(old),
        "after": capacity(now),
        "new": capacity(new),
        "reported_kwp": reported_kwp,
        "share": round(share, 3),
        "share_pct": int(share * 100 + 0.5),  # one rounding for every place that shows it
        "credit": round(credit(share), 4),
        "verdict": key,
        "verdict_label": label,
        "radius_m": radius_m,
        "min_confidence": min_confidence,
        # Site map in metres from the project's coordinates (x east, y north).
        "map": {
            "before": [box(d) for d in old[:MAP_LIMIT]],
            "after": [box(d, new=flag) for d, flag in list(zip(now, is_new))[:MAP_LIMIT]],
        },
    }
