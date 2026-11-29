import math
import unittest

from app import solar
from app.solar import Detection

LAT, LON = -1.37, 38.01


def at(east, north, w=7.5, h=2.0, conf=0.9):
    """An array `east` and `north` metres from the site."""
    lat = LAT + north / solar.M_PER_DEG_LAT
    lon = LON + east / (solar.M_PER_DEG_LON * math.cos(math.radians(LAT)))
    return Detection(lat, lon, w, h, conf)


def rows(n, east=100.0, w=7.5, h=2.0):
    """n rows of a mini-grid, 4 m apart."""
    return [at(east, 60.0 + 4 * i, w, h) for i in range(n)]


class CapacityTest(unittest.TestCase):
    def test_box_area_becomes_panel_area_and_kwp(self):
        # 10 boxes of 8 m x 2 m = 160 m², 75% of it panels = 120 m², at 0.2 kWp/m² = 24 kWp
        self.assertEqual(solar.capacity(rows(10, w=8.0)), {"arrays": 10, "panel_m2": 120.0, "kwp": 24.0})

    def test_offsets(self):
        d = at(120, -80)
        east, north = solar.offset_m(LAT, LON, d.lat, d.lon)
        self.assertAlmostEqual(east, 120, places=6)
        self.assertAlmostEqual(north, -80, places=6)
        self.assertAlmostEqual(solar.distance_m(LAT, LON, d.lat, d.lon), math.hypot(120, 80), places=6)

    def test_credit(self):
        self.assertEqual(solar.credit(0.95), 1.0)  # within the 10% tolerance
        self.assertAlmostEqual(solar.credit(0.45), 0.5)
        self.assertEqual(solar.credit(0.0), solar.MIN_CREDIT)


class CheckTest(unittest.TestCase):
    def test_only_arrays_added_since_the_first_image_count(self):
        roof = at(-50, 30, 4, 3)
        r = solar.check([roof], [roof] + rows(20), LAT, LON, reported_kwp=50)  # 20 x 15 m² -> 45 kWp
        self.assertEqual((r["before"]["arrays"], r["after"]["arrays"], r["new"]["arrays"]), (1, 21, 20))
        self.assertAlmostEqual(r["new"]["kwp"], 45.0)
        self.assertEqual(r["share"], 0.9)
        self.assertEqual((r["verdict"], r["credit"]), ("verified", 1.0))
        self.assertEqual(sum(1 for b in r["map"]["after"] if b["new"]), 20)

    def test_arrays_outside_the_site_or_below_the_confidence_threshold_are_ignored(self):
        r = solar.check([], [at(400, 0), at(10, 10, conf=0.3)], LAT, LON, reported_kwp=10)
        self.assertEqual(r["after"]["arrays"], 0)
        self.assertEqual((r["verdict"], r["credit"]), ("missing", solar.MIN_CREDIT))

    def test_images_a_metre_or_two_apart_still_match(self):
        r = solar.check([at(0, 0, 4, 3)], [at(1.5, -1.0, 4, 3)], LAT, LON, reported_kwp=5)
        self.assertEqual(r["new"]["arrays"], 0)

    def test_neighbouring_rows_are_separate_arrays(self):
        r = solar.check(rows(1), rows(2), LAT, LON, reported_kwp=5)
        self.assertEqual(r["new"]["arrays"], 1)

    def test_partial_delivery(self):
        r = solar.check([], rows(10), LAT, LON, reported_kwp=50)  # 22.5 of 50 kWp
        self.assertEqual((r["share"], r["verdict"]), (0.45, "partial"))
        self.assertAlmostEqual(r["credit"], 0.5)

    def test_reported_capacity_must_be_positive(self):
        with self.assertRaises(ValueError):
            solar.check([], [], LAT, LON, reported_kwp=0)


if __name__ == "__main__":
    unittest.main()
