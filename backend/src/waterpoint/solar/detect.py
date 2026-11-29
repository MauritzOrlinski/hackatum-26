"""Find solar arrays in a very-high-resolution GeoTIFF.

The model is a YOLOv8 detector fine-tuned on Maxar's labelled solar arrays
(train.py). An image is resized to the 31 cm the model learned from, cut into
overlapping 416 px tiles, and boxes are merged where tiles overlap. Each box
becomes a Detection: centre in lon/lat, size in metres, confidence.

Needs ultralytics (with PyTorch), which is not a project dependency:

    uv run --with ultralytics python -m waterpoint.solar.detect data/vhr/<point>/<date>.tif \\
        --geojson arrays.geojson

The GeoJSON holds one rectangle per array; drop it on the image in QGIS to check the result.
"""

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from waterpoint import config
from waterpoint.solar import geo
from waterpoint.solar.check import (
    M_PER_DEG_LAT,
    M_PER_DEG_LON,
    MAX_GSD_M,
    MIN_CONFIDENCE,
    Detection,
    capacity,
)

TARGET_GSD_M = 0.31  # the training chips are 31 cm
TILE = 416
OVERLAP = 96
IMGSZ = 832  # as in training: twice the chip size helps with small rooftop arrays


@dataclass
class Image:
    rgb: np.ndarray  # height x width x 3, uint8
    transform: object  # rasterio Affine of the pixel grid (north up)
    crs: object  # rasterio CRS
    gsd_m: float  # metres per pixel
    footprint: tuple[float, float, float, float]  # west, south, east, north in degrees


def load_model(weights: Path):
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError(
            "the solar detector needs ultralytics: run it as `uv run --with ultralytics ...`"
        ) from exc
    if not Path(weights).exists():
        raise FileNotFoundError(
            f"no detector weights at {weights}: train them (solar/train.py) or set SOLAR_WEIGHTS"
        )
    return YOLO(str(weights))


def to_uint8(arr: np.ndarray) -> np.ndarray:
    """8-bit RGB for the model; 16-bit satellite data is stretched band by band."""
    if arr.dtype == np.uint8:
        return arr
    out = np.empty(arr.shape, dtype=np.uint8)
    for b in range(arr.shape[2]):
        band = arr[..., b].astype("float32")
        lo, hi = np.percentile(band, (2, 98))
        out[..., b] = np.clip((band - lo) / max(float(hi - lo), 1e-6) * 255, 0, 255).astype(np.uint8)
    return out


def gsd_m(transform, crs, lat: float) -> float:
    a, e = abs(transform.a), abs(transform.e)
    if crs.is_geographic:
        return (a * M_PER_DEG_LON * math.cos(math.radians(lat)) + e * M_PER_DEG_LAT) / 2
    units = (crs.linear_units or "").lower()
    if units not in ("metre", "meter", "metres", "meters", "m"):
        raise ValueError(f"GeoTIFF in {units or 'unknown units'}: use one in degrees or metres")
    size = (a + e) / 2
    if crs.to_epsg() == 3857:  # Web Mercator stretches distances by 1 / cos(latitude)
        size *= math.cos(math.radians(lat))
    return size


def read_geotiff(path: Path, bands: tuple[int, ...] = (1, 2, 3)) -> Image:
    import rasterio
    from rasterio.warp import transform_bounds

    with rasterio.open(path) as src:
        if src.count < max(bands):
            raise ValueError(f"{path}: has {src.count} bands, but bands {bands} should be red, green, blue")
        data = src.read(list(bands))
        west, south, east, north = transform_bounds(src.crs, "EPSG:4326", *src.bounds)
        return Image(
            rgb=to_uint8(np.transpose(data, (1, 2, 0))),
            transform=src.transform,
            crs=src.crs,
            gsd_m=gsd_m(src.transform, src.crs, (south + north) / 2),
            footprint=(west, south, east, north),
        )


def _to_lonlat(image: Image, cols: list[float], rows: list[float]) -> list[tuple[float, float]]:
    if not cols:
        return []
    from rasterio.warp import transform as reproject

    xs, ys = zip(*(image.transform @ (c, r) for c, r in zip(cols, rows, strict=True)), strict=True)
    lons, lats = reproject(image.crs, "EPSG:4326", list(xs), list(ys))
    return list(zip(lons, lats, strict=True))


def scan(model, image: Image, conf: float = 0.25, batch: int = 16) -> list[Detection]:
    """Every solar array in the image. `model` is an ultralytics YOLO model (or anything
    with the same `predict`), which reads numpy images as BGR like OpenCV."""
    from PIL import Image as PILImage

    arr = image.rgb
    scale = image.gsd_m / TARGET_GSD_M
    if abs(scale - 1) > 0.15:
        h, w = arr.shape[:2]
        resized = PILImage.fromarray(arr).resize(
            (round(w * scale), round(h * scale)), PILImage.Resampling.BICUBIC
        )
        arr = np.asarray(resized)
    else:
        scale = 1.0
    px_m = image.gsd_m / scale
    h, w = arr.shape[:2]
    windows = geo.tile_windows(w, h, TILE, OVERLAP)
    boxes: list[geo.Box] = []
    for i in range(0, len(windows), batch):
        chunk = windows[i : i + batch]
        tiles = [np.ascontiguousarray(arr[y0:y1, x0:x1, ::-1]) for x0, y0, x1, y1 in chunk]
        results = model.predict(tiles, imgsz=IMGSZ, conf=conf, verbose=False)
        for (x0, y0, _, _), result in zip(chunk, results, strict=True):
            for (bx0, by0, bx1, by1), c in zip(
                result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), strict=True
            ):
                boxes.append((bx0 + x0, by0 + y0, bx1 + x0, by1 + y0, float(c)))
    kept = geo.nms(boxes)
    centres = _to_lonlat(
        image, [(b[0] + b[2]) / 2 / scale for b in kept], [(b[1] + b[3]) / 2 / scale for b in kept]
    )
    return [
        Detection(
            lat=lat, lon=lon, width_m=round((b[2] - b[0]) * px_m, 2), height_m=round((b[3] - b[1]) * px_m, 2),
            confidence=round(b[4], 3),
        )
        for b, (lon, lat) in zip(kept, centres, strict=True)
    ]  # fmt: skip


def to_geojson(detections: list[Detection]) -> dict:
    """One rectangle per array, to check the result on top of the image in QGIS."""
    features = []
    for d in detections:
        dlat = d.height_m / 2 / M_PER_DEG_LAT
        dlon = d.width_m / 2 / (M_PER_DEG_LON * math.cos(math.radians(d.lat)))
        w, s, e, n = d.lon - dlon, d.lat - dlat, d.lon + dlon, d.lat + dlat
        features.append({
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]},
            "properties": {"confidence": d.confidence, "width_m": d.width_m, "height_m": d.height_m},
        })  # fmt: skip
    return {"type": "FeatureCollection", "features": features}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Find solar arrays in a GeoTIFF.")
    parser.add_argument("image", type=Path)
    parser.add_argument("--weights", type=Path, default=config.SOLAR_WEIGHTS)
    parser.add_argument(
        "--geojson", type=Path, help="write the arrays as rectangles, e.g. to check them in QGIS"
    )
    parser.add_argument("--bands", default="1,2,3", help="bands holding red, green, blue (default 1,2,3)")
    parser.add_argument("--conf", type=float, default=0.25, help="lowest confidence to keep")
    args = parser.parse_args(argv)

    image = read_geotiff(args.image, tuple(int(b) for b in args.bands.split(",")))
    if image.gsd_m > MAX_GSD_M:
        raise SystemExit(
            f"{args.image}: {image.gsd_m:.2f} m per pixel; solar panels need {MAX_GSD_M} m or finer"
        )
    detections = scan(load_model(args.weights), image, conf=args.conf)
    sure = capacity([d for d in detections if d.confidence >= MIN_CONFIDENCE])
    print(f"{len(detections)} arrays, {sure['arrays']} of them at {MIN_CONFIDENCE:.0%} confidence or more: "
          f"about {sure['kwp']:g} kWp ({image.gsd_m:.2f} m per pixel)")  # fmt: skip
    if args.geojson:
        args.geojson.write_text(json.dumps(to_geojson(detections)))
        print(f"wrote {args.geojson}")


if __name__ == "__main__":
    main()
