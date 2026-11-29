"""Solar check: capacity and verdicts, the detector's image handling (with a stand-in
model instead of YOLO), the dataset converter, and the provider with detection mocked out."""

import json
import math
from datetime import date

import numpy as np
import pytest

from waterpoint import config
from waterpoint.db import core as db
from waterpoint.pipeline import run
from waterpoint.pipeline.geometry import site_and_control
from waterpoint.providers import solar as solar_provider
from waterpoint.providers.solar import SolarArrays, image_folder, reported_solar_kw
from waterpoint.solar import check, detect, geo
from waterpoint.solar.check import Detection
from waterpoint.solar.prepare_dataset import convert_labels, prepare
from waterpoint.solar.prepare_dataset import main as prepare_main

LAT, LON = -6.8, 37.6
SITE, CONTROL = site_and_control(LON, LAT, 1000, 2000, 5000)


def at(east, north, w=7.5, h=2.0, conf=0.9) -> Detection:
    """An array `east` and `north` metres from the site."""
    lat = LAT + north / check.M_PER_DEG_LAT
    lon = LON + east / (check.M_PER_DEG_LON * math.cos(math.radians(LAT)))
    return Detection(lat, lon, w, h, conf)


def grid(n, east=100.0) -> list[Detection]:
    """n rows of a mini-grid, 7.5 m x 2 m (2.25 kWp each), 4 m apart."""
    return [at(east, 60.0 + 4 * i) for i in range(n)]


# --- check ---------------------------------------------------------------------


def test_box_area_becomes_kwp():
    # 10 boxes of 8 m x 2 m = 160 m2, 75% of it panels = 120 m2, at 0.2 kWp/m2 = 24 kWp
    rows = [at(0, 4 * i, w=8.0) for i in range(10)]
    assert check.capacity(rows) == {"arrays": 10, "panel_m2": 120.0, "kwp": 24.0}


def test_new_arrays_ignore_old_ones_seen_a_little_shifted():
    roof = at(-50, 30, 4, 3)
    same_roof = at(-48.5, 29.0, 4, 3)  # images a metre or two apart
    assert check.new_arrays([roof], [same_roof, *grid(3)]) == grid(3)


def test_neighbouring_rows_stay_separate_arrays():
    assert len(check.new_arrays(grid(1), grid(2))) == 1


def test_verdicts():
    assert [check.verdict(s) for s in (0.95, 0.9, 0.45, 0.05)] == [
        "verified",
        "verified",
        "partial",
        "missing",
    ]


# --- detector geometry -------------------------------------------------------------


def test_windows_cover_the_image():
    windows = geo.tile_windows(1000, 500)
    assert sorted({w[0] for w in windows}) == [0, 320, 584]
    assert sorted({w[1] for w in windows}) == [0, 84]
    for x in (*range(0, 1000, 7), 999):
        for y in (*range(0, 500, 7), 499):
            assert any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in windows)
    assert geo.tile_windows(300, 200) == [(0, 0, 300, 200)]


def test_nms_merges_detections_from_overlapping_windows():
    whole = (100, 100, 140, 110, 0.9)
    same = (101, 100, 141, 110, 0.8)  # the same array seen from the next window
    part = (100, 100, 120, 110, 0.85)  # cut by a window edge
    other = (200, 200, 230, 210, 0.6)
    assert geo.nms([part, other, same, whole]) == [whole, other]


# --- detector on real GeoTIFFs, with a stand-in for YOLO ------------------------------


class _List(list):
    def tolist(self):
        return list(self)


class _Result:
    def __init__(self, xyxy, conf):
        self.boxes = type("Boxes", (), {"xyxy": _List(xyxy), "conf": _List(conf)})()


class BrightBoxModel:
    """Answers like YOLO's `predict`: the bright pixels of each tile are one array."""

    def predict(self, tiles, imgsz, conf, verbose):
        out = []
        for tile in tiles:
            ys, xs = np.nonzero(tile.min(axis=2) > 200)
            box = [[xs.min(), ys.min(), xs.max() + 1, ys.max() + 1]] if len(xs) else []
            out.append(_Result(box, [0.9] * len(box)))
        return out


def write_geotiff(path, crs, transform, rgb):
    import rasterio

    with rasterio.open(path, "w", driver="GTiff", width=rgb.shape[1], height=rgb.shape[0], count=3,
                       dtype="uint8", crs=crs, transform=transform) as dst:  # fmt: skip
        dst.write(np.transpose(rgb, (2, 0, 1)))


def test_scan_finds_an_array_cut_by_tile_edges(tmp_path):
    from rasterio.transform import from_origin

    dlon = 0.31 / (check.M_PER_DEG_LON * math.cos(math.radians(LAT)))
    dlat = 0.31 / check.M_PER_DEG_LAT
    rgb = np.zeros((600, 1000, 3), dtype=np.uint8)
    rgb[200:207, 300:340] = 255  # 40 x 7 px across the edge of the first column of tiles
    write_geotiff(tmp_path / "site.tif", "EPSG:4326", from_origin(LON, LAT, dlon, dlat), rgb)

    image = detect.read_geotiff(tmp_path / "site.tif")
    assert image.gsd_m == pytest.approx(0.31, abs=0.001)
    (d,) = detect.scan(BrightBoxModel(), image)  # four overlapping tiles see it, one box is left
    assert (d.width_m, d.height_m) == (pytest.approx(12.4, abs=0.01), pytest.approx(2.17, abs=0.01))
    assert (d.lon, d.lat) == (
        pytest.approx(LON + 320 * dlon, abs=1e-7),
        pytest.approx(LAT - 203.5 * dlat, abs=1e-7),
    )


def test_scan_resizes_a_coarser_utm_image_to_the_training_resolution(tmp_path):
    from rasterio.transform import from_origin
    from rasterio.warp import transform

    rgb = np.zeros((400, 400, 3), dtype=np.uint8)
    rgb[100:104, 150:170] = 255  # 20 x 4 px at 0.5 m = 10 m x 2 m
    write_geotiff(tmp_path / "utm.tif", "EPSG:32737", from_origin(500000, 9248000, 0.5, 0.5), rgb)

    image = detect.read_geotiff(tmp_path / "utm.tif")
    assert image.gsd_m == pytest.approx(0.5)
    (d,) = detect.scan(BrightBoxModel(), image)
    assert (d.width_m, d.height_m) == (pytest.approx(10, abs=0.7), pytest.approx(2, abs=0.7))
    (lon,), (lat,) = transform("EPSG:32737", "EPSG:4326", [500000 + 160 * 0.5], [9248000 - 102 * 0.5])
    assert (d.lon, d.lat) == (pytest.approx(lon, abs=5e-6), pytest.approx(lat, abs=5e-6))


def test_geojson_rectangles_for_qgis():
    ring = detect.to_geojson([at(0, 0, 8, 2)])["features"][0]["geometry"]["coordinates"][0]
    (w, s), (e, _), (_, n) = ring[:3]
    assert (e - w) * check.M_PER_DEG_LON * math.cos(math.radians(LAT)) == pytest.approx(8, abs=0.01)
    assert (n - s) * check.M_PER_DEG_LAT == pytest.approx(2, abs=0.01)


# --- provider ----------------------------------------------------------------------

ROOF = at(-50, 30, 4, 3)
FAR = at(3000, 0)  # in the control ring, not on the site
SCANS = {
    "2023-01-10.tif": (0.31, [ROOF]),  # before the install date
    "2024-03-14.tif": (0.31, [ROOF, *grid(20), FAR]),
    "2024-08-01.tif": (10.0, []),  # a Sentinel-2 export: too coarse
}


@pytest.fixture
def make(tmp_path, monkeypatch):
    folder = image_folder(tmp_path / "vhr", "energy:TZA:12")
    folder.mkdir(parents=True)
    for name in [*SCANS, "notes.txt"]:
        (folder / name).write_text("x")
    calls = []

    def build(reported_kw=None):
        p = SolarArrays("energy:TZA:12", tmp_path / "vhr", tmp_path / "cache", tmp_path / "solar.pt",
                        install_date=date(2023, 7, 1), reported_kw=reported_kw)  # fmt: skip

        def fake_detect(path):
            calls.append(path.name)
            gsd, arrays = SCANS[path.name]
            return {"gsd_m": gsd, "footprint": [LON - 0.06, LAT - 0.06, LON + 0.06, LAT + 0.06], "model": "solar.pt",
                    "detections": [[a.lat, a.lon, a.width_m, a.height_m, a.confidence] for a in arrays]}  # fmt: skip

        monkeypatch.setattr(p, "_detect", fake_detect)
        return p

    build.calls = calls
    return build


def test_site_is_compared_with_the_last_image_before_install(make):
    before, after, coarse = make(reported_kw=50).fetch_timeseries(SITE, date(2000, 1, 1), date(2026, 11, 28))
    assert [r.period_start for r in (before, after, coarse)] == [
        date(2023, 1, 10),
        date(2024, 3, 14),
        date(2024, 8, 1),
    ]
    assert before.meta["baseline"] and before.value == check.capacity([ROOF])["kwp"]
    assert after.value == check.capacity([ROOF, *grid(20)])["kwp"]  # the far array is outside the site
    assert (after.meta["new_arrays"], after.meta["new_kwp"]) == (20, 45.0)
    assert (after.meta["share_found"], after.meta["verdict"]) == (0.9, "verified")
    assert coarse.value is None and "too coarse" in coarse.meta["reason"]
    assert [r.quality for r in (before, after, coarse)] == [1.0, 1.0, 1.0]


def test_control_ring_reuses_the_detections_and_gets_no_verdict(make):
    make(reported_kw=50).fetch_timeseries(SITE, date(2000, 1, 1), date(2026, 11, 28))
    ring = make().fetch_timeseries(CONTROL, date(2000, 1, 1), date(2026, 11, 28))
    assert make.calls == ["2023-01-10.tif", "2024-03-14.tif", "2024-08-01.tif"]  # each image once
    assert (ring[1].meta["arrays"], ring[1].meta["new_arrays"]) == (1, 1)
    assert "verdict" not in ring[1].meta


def test_a_site_without_images_has_no_rows(tmp_path):
    p = SolarArrays("energy:TZA:99", tmp_path / "vhr", tmp_path / "cache", tmp_path / "solar.pt")
    assert p.fetch_timeseries(SITE, date(2000, 1, 1), date(2026, 1, 1)) == []


def test_reported_capacity_counts_only_for_solar_sites(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()
    with db.connect() as con:
        for iid, kind in (("energy:TZA:1", "Solar PV"), ("energy:TZA:2", "Hydro")):
            con.execute(
                """INSERT INTO intervention (id, sector, source, source_id, country, location_precision, meta)
                   VALUES (?, 'energy', 'wri-eae', ?, 'TZA', 'point', ?)""",
                [iid, iid, json.dumps({"type": kind, "capacity_kw": 60})],
            )
    assert (reported_solar_kw("energy:TZA:1"), reported_solar_kw("energy:TZA:2"), reported_solar_kw(None)) == (
        60.0, None, None,
    )  # fmt: skip


def test_pipeline_gives_the_reported_capacity_to_the_site_only(monkeypatch):
    monkeypatch.setattr(solar_provider, "reported_solar_kw", lambda point: 60.0)
    aoi = {"id": "energy:TZA:12-site", "parent_point_id": "energy:TZA:12", "kind": "site",
           "install_date": date(2023, 7, 1), "meta": {"sector": "energy"}}  # fmt: skip
    site = run.make_provider("solar_kwp", aoi)
    assert (site.reported_kw, site.install_date, site.folder.name) == (
        60.0,
        date(2023, 7, 1),
        "energy_TZA_12",
    )
    assert run.make_provider("solar_kwp", {**aoi, "kind": "control"}).reported_kw is None


# --- training data ---------------------------------------------------------------------


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def dataset(tmp_path):
    labels, chips = tmp_path / "labels", tmp_path / "chips"
    # tile 1 (training): one sure, one moderate and one unsure array
    write(
        labels / "solarpanels_native_1__x0_0_y0_0_dxdy_416.txt",
        "0 0.5 0.5 0.1 0.1\n1 0.7 0.7 0.1 0.1\n2 0.2 0.2 0.05 0.05\n",
    )
    write(chips / "solarpanels_native_1__x0_0_y0_0_dxdy_416.tif", "img")
    # tile 3 (held out)
    write(labels / "solarpanels_native_3__x0_10_y0_20_dxdy_416.txt", "0 0.5 0.5 0.2 0.2\n")
    write(chips / "sub" / "solarpanels_native_3__x0_10_y0_20_dxdy_416.tif", "img")
    # an HD chip, and a label without an image
    write(labels / "solarpanels_hd_1__x0_0_y0_0_dxdy_832.txt", "0 0.5 0.5 0.1 0.1\n")
    write(chips / "solarpanels_hd_1__x0_0_y0_0_dxdy_832.tif", "img")
    write(labels / "solarpanels_native_2__x0_5_y0_5_dxdy_416.txt", "0 0.5 0.5 0.1 0.1\n")
    return labels, chips, tmp_path / "out"


def test_dataset_holds_out_a_tile_and_drops_unsure_labels(dataset):
    labels, chips, out = dataset
    counts = prepare(str(labels), str(chips), str(out))
    assert [counts[k] for k in ("train", "val", "boxes", "dropped", "no_image")] == [1, 1, 3, 1, 1]
    train_label = out / "labels" / "train" / "solarpanels_native_1__x0_0_y0_0_dxdy_416.txt"
    assert (
        train_label.read_text()
        == "0 0.500000 0.500000 0.100000 0.100000\n0 0.700000 0.700000 0.100000 0.100000\n"
    )
    assert (out / "images" / "val" / "solarpanels_native_3__x0_10_y0_20_dxdy_416.tif").exists()
    assert "0: solar" in (out / "data.yaml").read_text()
    assert prepare(str(labels), str(chips), str(out), min_confidence="high")["boxes"] == 2


def test_dataset_explains_an_unknown_resolution(dataset, capsys):
    labels, chips, out = dataset
    assert (
        prepare_main(
            ["--labels", str(labels), "--images", str(chips), "--out", str(out), "--resolution", "x"]
        )
        == 1
    )
    assert "hd, native" in capsys.readouterr().err


def test_label_rows():
    assert convert_labels("\n2 0.1 0.1 0.1 0.1\n", 1) == ([], 1)
    with pytest.raises(ValueError):
        convert_labels("0 0.5 0.5", 1)


def test_compute_writes_the_check_and_the_api_serves_it(tmp_path, monkeypatch):
    """pipeline compute -> DuckDB -> API for one energy site, with the stand-in model instead of YOLO."""
    from fastapi.testclient import TestClient
    from rasterio.transform import from_origin

    for name, path in (("DATA_DIR", tmp_path), ("DB_PATH", tmp_path / "test.duckdb"),
                       ("VHR_DIR", tmp_path / "vhr"), ("CACHE_DIR", tmp_path / "cache")):  # fmt: skip
        monkeypatch.setattr(config, name, path)
    monkeypatch.setattr(detect, "load_model", lambda weights: BrightBoxModel())
    db.init_db()
    with db.connect() as con:
        con.execute(
            """INSERT INTO intervention (id, sector, source, source_id, title, country, lat, lon, location_precision,
                                         start_date, meta)
               VALUES ('energy:TZA:7', 'energy', 'wri-eae', 'TZA:7', 'Mini-grid', 'TZA', ?, ?, 'point', DATE '2023-07-01', ?)""",
            [LAT, LON, json.dumps({"type": "Solar PV", "capacity_kw": 10})],
        )
    assert run.add_intervention_aois("energy") == 1

    # 1000 x 1000 px at 31 cm around the point: empty before, four arrays of 24 x 6 px after,
    # one per tile so the stand-in model sees each on its own.
    dlon = 0.31 / (check.M_PER_DEG_LON * math.cos(math.radians(LAT)))
    dlat = 0.31 / check.M_PER_DEG_LAT
    origin = from_origin(LON - 500 * dlon, LAT + 500 * dlat, dlon, dlat)
    folder = image_folder(config.VHR_DIR, "energy:TZA:7")
    folder.mkdir(parents=True)
    empty = np.zeros((1000, 1000, 3), dtype=np.uint8)
    write_geotiff(folder / "2023-01-10.tif", "EPSG:4326", origin, empty)
    built = empty.copy()
    for x, y in ((100, 100), (450, 100), (100, 450), (850, 850)):
        built[y : y + 6, x : x + 24] = 255
    write_geotiff(folder / "2024-03-14.tif", "EPSG:4326", origin, built)

    assert run.compute("solar_kwp", "sector:energy", echo=lambda _: None) == "ok"

    from waterpoint.api.main import app

    with TestClient(app) as client:
        body = client.get("/aois/energy:TZA:7/timeseries", params={"indicator": "solar_kwp"}).json()
    before, after = body["site"]["values"]
    assert (before["value"], before["meta"]["baseline"]) == (0.0, True)
    assert after["meta"]["new_arrays"] == 4
    assert after["value"] == pytest.approx(8.3, abs=0.01)  # 4 x 7.44 m x 1.86 m x 0.75 x 0.2 kWp/m2
    assert (after["meta"]["share_found"], after["meta"]["verdict"]) == (0.83, "partial")  # of 10 kW reported
    assert 0 < after["quality"] < 0.05  # the image covers only a corner of the 1 km site
    assert "verdict" not in body["control"]["values"][1]["meta"]
