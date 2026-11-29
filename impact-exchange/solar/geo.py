"""Geometry for running the detector over georeferenced images. Standard library only,
so it can be tested without the ML stack."""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

M_PER_DEG_LAT = 110_574.0
M_PER_DEG_LON = 111_320.0  # at the equator

Box = Tuple[float, float, float, float, float]  # x0, y0, x1, y1 in pixels, confidence


class BoundsRef:
    """A north-up image that covers west..east and south..north in degrees, e.g. an Earth
    Engine export or a mosaic of map tiles. Treating it as linear is fine at the scale of a
    project site; for whole scenes use a GeoTIFF."""

    def __init__(self, west: float, south: float, east: float, north: float, width: int, height: int):
        if not (east > west and north > south and width > 0 and height > 0):
            raise ValueError("bounds must be west,south,east,north with east > west and north > south")
        self.west, self.south, self.east, self.north = west, south, east, north
        self.dx = (east - west) / width    # degrees per pixel
        self.dy = (north - south) / height

    def to_lonlat(self, col: float, row: float) -> Tuple[float, float]:
        return self.west + col * self.dx, self.north - row * self.dy

    def to_lonlat_many(self, cols: Sequence[float], rows: Sequence[float]) -> List[Tuple[float, float]]:
        return [self.to_lonlat(c, r) for c, r in zip(cols, rows)]

    def to_pixel(self, lon: float, lat: float) -> Tuple[float, float]:
        return (lon - self.west) / self.dx, (self.north - lat) / self.dy

    def gsd_m(self) -> float:
        """Metres per pixel, averaged over both axes."""
        lat = (self.north + self.south) / 2
        gx = self.dx * M_PER_DEG_LON * math.cos(math.radians(lat))
        gy = self.dy * M_PER_DEG_LAT
        return (gx + gy) / 2


def parse_bounds(text: str) -> Tuple[float, float, float, float]:
    try:
        west, south, east, north = (float(v) for v in text.split(","))
    except ValueError:
        raise ValueError(f"bounds must be 'west,south,east,north' in degrees, got {text!r}")
    return west, south, east, north


def site_box(lat: float, lon: float, half_m: float) -> Tuple[float, float, float, float]:
    """west, south, east, north of a square of 2 x half_m metres around the site."""
    dlat = half_m / M_PER_DEG_LAT
    dlon = half_m / (M_PER_DEG_LON * math.cos(math.radians(lat)))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def tile_windows(width: int, height: int, tile: int = 416, overlap: int = 96) -> List[Tuple[int, int, int, int]]:
    """Windows (x0, y0, x1, y1) of at most tile x tile pixels that cover the image.
    Neighbours overlap, so an array cut by one window's edge is whole in the next one."""
    if overlap >= tile:
        raise ValueError("overlap must be smaller than the tile")
    stride = tile - overlap

    def starts(n: int) -> List[int]:
        if n <= tile:
            return [0]
        return sorted(set(list(range(0, n - tile, stride)) + [n - tile]))

    return [(x, y, min(x + tile, width), min(y + tile, height)) for y in starts(height) for x in starts(width)]


def _inter(a: Box, b: Box) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _area(a: Box) -> float:
    return max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])


def iou(a: Box, b: Box) -> float:
    inter = _inter(a, b)
    union = _area(a) + _area(b) - inter
    return inter / union if union > 0 else 0.0


def ios(a: Box, b: Box) -> float:
    """Intersection over the smaller box: 1.0 when one box lies inside the other."""
    smaller = min(_area(a), _area(b))
    return _inter(a, b) / smaller if smaller > 0 else 0.0


def nms(boxes: Sequence[Box], iou_threshold: float = 0.5, ios_threshold: float = 0.7) -> List[Box]:
    """Merge detections from overlapping windows: keep the most confident box and drop
    boxes that overlap it, including a part of an array that lies inside the whole one."""
    kept: List[Box] = []
    for b in sorted(boxes, key=lambda b: -b[4]):
        if all(iou(b, k) < iou_threshold and ios(b, k) < ios_threshold for k in kept):
            kept.append(b)
    return kept
