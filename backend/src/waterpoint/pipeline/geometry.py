"""Site / control geometries around a point, buffered in a metric CRS (UTM)."""

import hashlib

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry


def utm_epsg(lon: float, lat: float) -> int:
    """EPSG code of the WGS84 UTM zone containing lon/lat."""
    zone = min(int((lon + 180) // 6) + 1, 60)
    return (32600 if lat >= 0 else 32700) + zone


def reproject(geom: BaseGeometry, src_epsg: int, dst_epsg: int) -> BaseGeometry:
    t = Transformer.from_crs(src_epsg, dst_epsg, always_xy=True)
    return shapely.transform(geom, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))


def site_and_control(
    lon: float,
    lat: float,
    site_radius_m: float = 1000,
    control_inner_m: float = 2000,
    control_outer_m: float = 5000,
) -> tuple[BaseGeometry, BaseGeometry]:
    """Return (site, control) polygons in EPSG:4326.

    site    = disc of `site_radius_m` around the point
    control = ring from `control_inner_m` to `control_outer_m` (site masked out)
    """
    epsg = utm_epsg(lon, lat)
    centre = reproject(Point(lon, lat), 4326, epsg)
    site = centre.buffer(site_radius_m, quad_segs=32)
    control = centre.buffer(control_outer_m, quad_segs=32).difference(
        centre.buffer(control_inner_m, quad_segs=32)
    )
    return reproject(site, epsg, 4326), reproject(control, epsg, 4326)


def geom_hash(geom: BaseGeometry) -> str:
    """Stable short id for a geometry; used as the on-disk cache key."""
    return hashlib.sha1(geom.wkb).hexdigest()[:16]
