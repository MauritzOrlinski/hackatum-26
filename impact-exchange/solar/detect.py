#!/usr/bin/env python3
"""Find solar arrays at a project site, before and after, for the exchange's solar check.

    python3 solar/detect.py --weights runs/detect/solar/weights/best.pt --symbol SB.GRID \\
        --exchange http://127.0.0.1:8000 \\
        --before imagery/sb_grid_2024.tif --before-date 2024-03-14 \\
        --after imagery/sb_grid_2026.tif --after-date 2026-06-02 \\
        --source "WorldView-3" --out results/SB.GRID.json

Images are GeoTIFFs (needs rasterio) or PNG/JPEG files with --before-bounds and
--after-bounds "west,south,east,north" in degrees. Images coarser than 0.6 m per pixel
are refused, because solar panels are too small to see in them. Finer or coarser
images are resized to the 31 cm the model learned from.

The site comes from the exchange (--exchange; it lists solar sites at /api/solar/sites)
or from --lat, --lon and --radius. Upload the output under Committee -> Solar check, or
send it with tools/import_solar.py.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.request

try:
    from . import geo
except ImportError:  # run as a script
    import geo

MAX_GSD_M = 0.6      # same limit as the exchange (app/solar.py)
TARGET_GSD_M = 0.31  # the training chips are 31 cm
MARGIN_M = 60.0      # read a bit more than the site radius


def fetch_site(exchange: str, symbol: str):
    with urllib.request.urlopen(exchange.rstrip("/") + "/api/solar/sites", timeout=10) as response:
        sites = json.loads(response.read())
    for site in sites:
        if site["symbol"] == symbol:
            return site["lat"], site["lon"], site["radius_m"]
    listed = ", ".join(s["symbol"] for s in sites) or "none"
    raise SystemExit(f"{symbol} is not a solar site on the exchange (solar sites: {listed}).")


def to_uint8(arr):
    """8-bit RGB for the model; 16-bit satellite data is stretched band by band."""
    import numpy as np

    if arr.dtype == np.uint8:
        return arr
    out = np.empty(arr.shape, dtype=np.uint8)
    for b in range(arr.shape[2]):
        band = arr[..., b].astype("float32")
        lo, hi = np.percentile(band, (2, 98))
        out[..., b] = np.clip((band - lo) / max(float(hi - lo), 1e-6) * 255, 0, 255).astype(np.uint8)
    return out


class RasterRef:
    """Pixel to lon/lat for a window of a north-up GeoTIFF."""

    def __init__(self, transform, crs):
        self.transform, self.crs = transform, crs

    def to_lonlat_many(self, cols, rows):
        if not cols:
            return []
        from rasterio.warp import transform as reproject

        xs, ys = zip(*(self.transform * (c, r) for c, r in zip(cols, rows)))
        lons, lats = reproject(self.crs, "EPSG:4326", list(xs), list(ys))
        return list(zip(lons, lats))

    def gsd_m(self, lat: float) -> float:
        a, e = abs(self.transform.a), abs(self.transform.e)
        if self.crs.is_geographic:
            return (a * geo.M_PER_DEG_LON * math.cos(math.radians(lat)) + e * geo.M_PER_DEG_LAT) / 2
        units = (self.crs.linear_units or "").lower()
        if units not in ("metre", "meter", "metres", "meters", "m"):
            raise SystemExit(f"GeoTIFF in {units or 'unknown units'}: use one in degrees or metres.")
        size = (a + e) / 2
        if self.crs.to_epsg() == 3857:  # Web Mercator stretches distances by 1 / cos(latitude)
            size *= math.cos(math.radians(lat))
        return size


def read_geotiff(path, lat, lon, half_m, bands=(1, 2, 3)):
    import numpy as np
    import rasterio
    from rasterio.errors import WindowError
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window, from_bounds

    with rasterio.open(path) as src:
        if src.count < max(bands):
            raise SystemExit(f"{path}: has {src.count} bands, --bands asks for {max(bands)}.")
        bounds = transform_bounds("EPSG:4326", src.crs, *geo.site_box(lat, lon, half_m))
        window = from_bounds(*bounds, transform=src.transform).round_offsets().round_lengths()
        try:
            window = window.intersection(Window(0, 0, src.width, src.height))
        except WindowError:
            raise SystemExit(f"{path}: the site is not in this image.")
        data = src.read(list(bands), window=window)
        ref = RasterRef(src.window_transform(window), src.crs)
    return to_uint8(np.transpose(data, (1, 2, 0))), ref, ref.gsd_m(lat)


def read_plain(path, bounds, lat, lon, half_m):
    import numpy as np
    from PIL import Image

    with Image.open(path) as im:
        full = geo.BoundsRef(*bounds, width=im.width, height=im.height)
        west, south, east, north = geo.site_box(lat, lon, half_m)
        x0, y0 = full.to_pixel(west, north)
        x1, y1 = full.to_pixel(east, south)
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(im.width, int(math.ceil(x1))), min(im.height, int(math.ceil(y1)))
        if x1 <= x0 or y1 <= y0:
            raise SystemExit(f"{path}: the site is not inside --bounds.")
        arr = np.asarray(im.convert("RGB").crop((x0, y0, x1, y1)))
    w, n = full.to_lonlat(x0, y0)
    e, s = full.to_lonlat(x1, y1)
    ref = geo.BoundsRef(w, s, e, n, x1 - x0, y1 - y0)
    return arr, ref, ref.gsd_m()


def scan(model, arr, ref, gsd, tile=416, overlap=96, imgsz=832, conf=0.25, batch=16):
    """Solar arrays in one image, as the exchange expects them: lat, lon, width_m, height_m, confidence."""
    import numpy as np
    from PIL import Image

    scale = gsd / TARGET_GSD_M
    if abs(scale - 1) > 0.15:
        h, w = arr.shape[:2]
        bicubic = getattr(Image, "Resampling", Image).BICUBIC
        arr = np.asarray(Image.fromarray(arr).resize((round(w * scale), round(h * scale)), bicubic))
    else:
        scale = 1.0
    px_m = gsd / scale
    h, w = arr.shape[:2]
    windows = geo.tile_windows(w, h, tile, overlap)
    boxes = []
    for i in range(0, len(windows), batch):
        chunk = windows[i:i + batch]
        # ultralytics reads numpy images as BGR, like OpenCV does
        tiles = [np.ascontiguousarray(arr[y0:y1, x0:x1, ::-1]) for x0, y0, x1, y1 in chunk]
        for (x0, y0, _, _), result in zip(chunk, model.predict(tiles, imgsz=imgsz, conf=conf, verbose=False)):
            for (bx0, by0, bx1, by1), c in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist()):
                boxes.append((bx0 + x0, by0 + y0, bx1 + x0, by1 + y0, c))
    kept = geo.nms(boxes)
    centres = ref.to_lonlat_many([(b[0] + b[2]) / 2 / scale for b in kept],
                                 [(b[1] + b[3]) / 2 / scale for b in kept])
    return [{"lat": round(lat, 7), "lon": round(lon, 7),
             "width_m": round((b[2] - b[0]) * px_m, 2), "height_m": round((b[3] - b[1]) * px_m, 2),
             "confidence": round(b[4], 3)} for b, (lon, lat) in zip(kept, centres)]


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--weights", required=True, help="best.pt from train.py")
    parser.add_argument("--symbol", required=True, help="project symbol on the exchange, e.g. SB.GRID")
    parser.add_argument("--exchange", help="exchange URL to look up the site, e.g. http://127.0.0.1:8000")
    parser.add_argument("--lat", type=float)
    parser.add_argument("--lon", type=float)
    parser.add_argument("--radius", type=float, default=300.0, help="metres around the site (default 300)")
    for key in ("before", "after"):
        parser.add_argument(f"--{key}", required=True, help=f"{key} image: GeoTIFF, or PNG/JPEG with --{key}-bounds")
        parser.add_argument(f"--{key}-bounds", help="west,south,east,north in degrees, for PNG/JPEG")
        parser.add_argument(f"--{key}-date", help="date the image was taken, YYYY-MM-DD")
    parser.add_argument("--source", default="", help="where the images come from, e.g. WorldView-3")
    parser.add_argument("--bands", default="1,2,3", help="GeoTIFF bands for red, green, blue (default 1,2,3)")
    parser.add_argument("--conf", type=float, default=0.25, help="lowest confidence to keep (the exchange counts from 0.5)")
    parser.add_argument("--imgsz", type=int, default=832, help="same as in training")
    parser.add_argument("--model-name", default="YOLOv8n fine-tuned on the Maxar solar panel labels")
    parser.add_argument("--out", required=True, help="JSON file to write")
    args = parser.parse_args(argv)

    if args.lat is not None and args.lon is not None:
        lat, lon, radius = args.lat, args.lon, args.radius
    elif args.exchange:
        lat, lon, radius = fetch_site(args.exchange, args.symbol)
    else:
        parser.error("give --lat and --lon, or --exchange to look the site up")

    from ultralytics import YOLO

    model = YOLO(args.weights)
    bands = tuple(int(b) for b in args.bands.split(","))
    out = {"symbol": args.symbol, "model": args.model_name, "radius_m": radius}
    for key in ("before", "after"):
        path, bounds = getattr(args, key), getattr(args, f"{key}_bounds")
        if bounds:
            arr, ref, gsd = read_plain(path, geo.parse_bounds(bounds), lat, lon, radius + MARGIN_M)
        else:
            arr, ref, gsd = read_geotiff(path, lat, lon, radius + MARGIN_M, bands)
        if gsd > MAX_GSD_M:
            raise SystemExit(f"{path}: {gsd:.2f} m per pixel. Solar panels need {MAX_GSD_M} m or finer.")
        detections = scan(model, arr, ref, gsd, imgsz=args.imgsz, conf=args.conf)
        out[key] = {"date": getattr(args, f"{key}_date"), "source": args.source or None,
                    "gsd_m": round(gsd, 3), "detections": detections}
        print(f"{key}: {len(detections)} arrays in {path} ({gsd:.2f} m per pixel)")

    folder = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(folder, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print(f"Wrote {args.out}. Upload it under Committee -> Solar check, or run: "
          f"python3 tools/import_solar.py {args.out}")


if __name__ == "__main__":
    sys.exit(main())
