"""Solar arrays in very-high-resolution images of a site: the solar check.

Solar panels need images of 0.6 m per pixel or finer, and no open archive has
those for our sites, so images are not fetched here. Put one GeoTIFF per date in
data/vhr/<point id>/<YYYY-MM-DD>.tif, with ':' in the point id written as '_'
(data/vhr/energy_TZA_12/2024-03-14.tif). An archive image from Maxar or Airbus, a
basemap exported from QGIS, or a drone orthophoto all work. The detector
(waterpoint/solar/detect.py) reads each image once; the site and its control ring
share the cached result.

value   = capacity of the arrays inside the AOI, kWp (box area x 0.75 x 0.2 kWp/m2,
          see solar/check.py); None when the image is too coarse to see panels
quality = share of the AOI the image covers (1.0 = all of it)
meta    = arrays, panel_m2, gsd_m, image, model, mean confidence and the arrays
          themselves. The baseline is the last image before the install date, else the
          first one. Later images also get the arrays and kWp added since the baseline
          and, where the site reports a solar capacity, the share of it found and a
          verdict (verified from 90%, partial, missing below 10%).

Needs ultralytics (with PyTorch), which is not a project dependency:
    uv run --with ultralytics pipeline compute --indicator solar_kwp --aoi sector:energy
"""

import hashlib
import json
from datetime import date
from pathlib import Path

from shapely.geometry import Point, box
from shapely.geometry.base import BaseGeometry

from waterpoint.providers.base import IndicatorRow
from waterpoint.solar import check
from waterpoint.solar.check import Detection

MAX_ARRAYS_IN_META = 1000


def image_folder(image_dir: Path, point_id: str) -> Path:
    return Path(image_dir) / point_id.replace(":", "_").replace("/", "_")


def reported_solar_kw(point_id: str | None) -> float | None:
    """The capacity an energy site reports, if its type says solar (WRI Energy Access Explorer)."""
    if not point_id:
        return None
    from waterpoint.db import core as db

    with db.connect() as con:
        row = con.execute("SELECT meta FROM intervention WHERE id = ?", [point_id]).fetchone()
    meta = json.loads(row[0]) if row and row[0] else {}
    kind = str(meta.get("type") or "").lower()
    capacity = meta.get("capacity_kw")
    return float(capacity) if capacity and ("solar" in kind or "pv" in kind) else None


class SolarArrays:
    indicator = "solar_kwp"
    source = "vhr/solar-yolo"
    start = date(2000, 1, 1)  # archive images can predate the 2019 default

    def __init__(
        self,
        point_id: str,
        image_dir: Path,
        cache_dir: Path,
        weights: Path,
        install_date: date | None = None,
        reported_kw: float | None = None,
    ):
        self.folder = image_folder(image_dir, point_id)
        self.cache_dir = Path(cache_dir) / "solar"
        self.weights = Path(weights)
        self.install_date = install_date
        self.reported_kw = reported_kw
        self._model = None

    def images(self) -> list[tuple[date, Path]]:
        """The site's GeoTIFFs, oldest first; files not named by date are ignored."""
        found = []
        if self.folder.is_dir():
            for path in self.folder.iterdir():
                if path.suffix.lower() not in (".tif", ".tiff"):
                    continue
                try:
                    found.append((date.fromisoformat(path.stem[:10]), path))
                except ValueError:
                    continue
        return sorted(found)

    def fetch_timeseries(self, aoi_geometry: BaseGeometry, start: date, end: date) -> list[IndicatorRow]:
        scans = [(day, path, self._scan_image(path)) for day, path in self.images() if start <= day <= end]
        usable = [day for day, _, s in scans if s["gsd_m"] <= check.MAX_GSD_M]
        before = [day for day in usable if self.install_date and day < self.install_date]
        baseline_day = before[-1] if before else (usable[0] if usable else None)

        rows, baseline = [], None
        for day, path, scan in scans:
            covered = _coverage(aoi_geometry, scan["footprint"])
            meta = {"image": path.name, "gsd_m": scan["gsd_m"], "model": scan["model"]}
            if scan["gsd_m"] > check.MAX_GSD_M:
                meta["reason"] = f"{scan['gsd_m']:g} m per pixel is too coarse for solar panels"
                rows.append(IndicatorRow(day, day, None, covered, meta))
                continue
            inside = [
                a for a in (Detection(*d) for d in scan["detections"])
                if a.confidence >= check.MIN_CONFIDENCE and aoi_geometry.contains(Point(a.lon, a.lat))
            ]  # fmt: skip
            found = check.capacity(inside)
            meta.update(
                arrays=found["arrays"],
                panel_m2=found["panel_m2"],
                mean_confidence=round(sum(a.confidence for a in inside) / len(inside), 3) if inside else None,
                boxes=[
                    [a.lat, a.lon, a.width_m, a.height_m, a.confidence] for a in inside[:MAX_ARRAYS_IN_META]
                ],
            )
            if day == baseline_day:
                baseline = inside
                meta["baseline"] = True
            elif baseline is not None and day > baseline_day:
                added = check.capacity(check.new_arrays(baseline, inside))
                meta.update(new_arrays=added["arrays"], new_kwp=added["kwp"], baseline_date=str(baseline_day))
                if self.reported_kw:
                    share = added["kwp"] / self.reported_kw
                    meta.update(reported_kwp=self.reported_kw, share_found=round(share, 3),
                                verdict=check.verdict(share))  # fmt: skip
            rows.append(IndicatorRow(day, day, found["kwp"], covered, meta))
        return rows

    def _scan_image(self, path: Path) -> dict:
        """Detections for a whole image, cached by file and weights."""
        stat = path.stat()
        key = f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{self.weights.name}"
        cached = self.cache_dir / f"{hashlib.sha1(key.encode()).hexdigest()[:20]}.json"
        if cached.exists():
            return json.loads(cached.read_text())
        result = self._detect(path)
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(result))
        return result

    # --- detection (mocked in tests) ---------------------------------------

    def _detect(self, path: Path) -> dict:
        from waterpoint.solar import detect

        image = detect.read_geotiff(path)
        result = {"gsd_m": round(image.gsd_m, 3), "footprint": list(image.footprint),
                  "model": self.weights.name, "detections": []}  # fmt: skip
        if image.gsd_m <= check.MAX_GSD_M:
            if self._model is None:
                self._model = detect.load_model(self.weights)
            result["detections"] = [
                [d.lat, d.lon, d.width_m, d.height_m, d.confidence] for d in detect.scan(self._model, image)
            ]
        return result


def _coverage(aoi: BaseGeometry, footprint: list[float]) -> float:
    """Share of the AOI inside the image (areas in degrees, fine at this scale)."""
    return round(aoi.intersection(box(*footprint)).area / aoi.area, 3) if aoi.area else 0.0
