"""The parts of the solar detector that need no ML libraries: dataset conversion and geometry."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from solar import geo
from solar.prepare_dataset import convert_labels, main, prepare


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class PrepareDatasetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = self.tmp.name
        self.labels, self.images, self.out = (os.path.join(base, d) for d in ("labels", "chips", "out"))
        # tile 1 (training): one sure, one moderate and one unsure array
        write(os.path.join(self.labels, "solarpanels_native_1__x0_0_y0_0_dxdy_416.txt"),
              "0 0.5 0.5 0.1 0.1\n1 0.7 0.7 0.1 0.1\n2 0.2 0.2 0.05 0.05\n")
        write(os.path.join(self.images, "solarpanels_native_1__x0_0_y0_0_dxdy_416.tif"), "img")
        # tile 3 (held out)
        write(os.path.join(self.labels, "solarpanels_native_3__x0_10_y0_20_dxdy_416.txt"), "0 0.5 0.5 0.2 0.2\n")
        write(os.path.join(self.images, "sub", "solarpanels_native_3__x0_10_y0_20_dxdy_416.tif"), "img")
        # an HD chip and a label without an image
        write(os.path.join(self.labels, "solarpanels_hd_1__x0_0_y0_0_dxdy_832.txt"), "0 0.5 0.5 0.1 0.1\n")
        write(os.path.join(self.images, "solarpanels_hd_1__x0_0_y0_0_dxdy_832.tif"), "img")
        write(os.path.join(self.labels, "solarpanels_native_2__x0_5_y0_5_dxdy_416.txt"), "0 0.5 0.5 0.1 0.1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_split_by_tile_and_drop_unsure_labels(self):
        counts = prepare(self.labels, self.images, self.out)
        self.assertEqual((counts["train"], counts["val"], counts["boxes"], counts["dropped"], counts["no_image"]),
                         (1, 1, 3, 1, 1))
        with open(os.path.join(self.out, "labels", "train", "solarpanels_native_1__x0_0_y0_0_dxdy_416.txt")) as fh:
            self.assertEqual(fh.read(), "0 0.500000 0.500000 0.100000 0.100000\n0 0.700000 0.700000 0.100000 0.100000\n")
        self.assertTrue(os.path.exists(os.path.join(self.out, "images", "val", "solarpanels_native_3__x0_10_y0_20_dxdy_416.tif")))
        with open(os.path.join(self.out, "data.yaml")) as fh:
            yaml = fh.read()
        self.assertIn("val: images/val", yaml)
        self.assertIn("0: solar", yaml)

    def test_high_confidence_only(self):
        counts = prepare(self.labels, self.images, self.out, min_confidence="high")
        self.assertEqual((counts["boxes"], counts["dropped"]), (2, 2))

    def test_unknown_resolution_explains_what_it_found(self):
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = main(["--labels", self.labels, "--images", self.images, "--out", self.out, "--resolution", "x"])
        self.assertEqual(code, 1)
        self.assertIn("hd, native", err.getvalue())

    def test_label_rows(self):
        self.assertEqual(convert_labels("\n2 0.1 0.1 0.1 0.1\n", 1), ([], 1))
        with self.assertRaises(ValueError):
            convert_labels("0 0.5 0.5", 1)


class GeoTest(unittest.TestCase):
    def test_windows_cover_the_image(self):
        windows = geo.tile_windows(1000, 500, tile=416, overlap=96)
        self.assertEqual(sorted({w[0] for w in windows}), [0, 320, 584])
        self.assertEqual(sorted({w[1] for w in windows}), [0, 84])
        points = [(x, y) for x in list(range(0, 1000, 7)) + [999] for y in list(range(0, 500, 7)) + [499]]
        for x, y in points:
            self.assertTrue(any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in windows), (x, y))
        self.assertTrue(all(x1 - x0 <= 416 and y1 - y0 <= 416 for x0, y0, x1, y1 in windows))
        self.assertEqual(geo.tile_windows(300, 200), [(0, 0, 300, 200)])

    def test_nms_merges_detections_from_overlapping_windows(self):
        whole = (100, 100, 140, 110, 0.9)
        same = (101, 100, 141, 110, 0.8)    # the same array seen from the next window
        part = (100, 100, 120, 110, 0.85)   # cut by a window edge
        other = (200, 200, 230, 210, 0.6)
        self.assertEqual(geo.nms([part, other, same, whole]), [whole, other])

    def test_bounds_ref(self):
        lat, lon = -1.37, 38.01
        ref = geo.BoundsRef(*geo.site_box(lat, lon, 150), width=1000, height=1000)  # 300 m over 1000 px
        self.assertAlmostEqual(ref.gsd_m(), 0.3, places=3)
        col, row = ref.to_pixel(*ref.to_lonlat(123.5, 456.25))
        self.assertAlmostEqual(col, 123.5)
        self.assertAlmostEqual(row, 456.25)
        lon_c, lat_c = ref.to_lonlat(500, 500)
        self.assertAlmostEqual((lat_c, lon_c), (lat, lon))
        self.assertEqual(geo.parse_bounds("38.0,-1.4,38.1,-1.3"), (38.0, -1.4, 38.1, -1.3))
        with self.assertRaises(ValueError):
            geo.parse_bounds("38.0,-1.4")


if __name__ == "__main__":
    unittest.main()
