import math
from datetime import date

import pytest
from shapely.geometry import Point

from waterpoint.pipeline.geometry import reproject, site_and_control, utm_epsg
from waterpoint.pipeline.periods import dry_seasons

LON, LAT = 33.2, 2.45  # northern Uganda, UTM zone 36N


def test_utm_epsg():
    assert utm_epsg(33.2, 2.45) == 32636
    assert utm_epsg(30.95, -0.75) == 32736  # south of the equator
    assert utm_epsg(29.9, 1.0) == 32635  # west of 30 E is zone 35


def test_site_is_a_1km_disc():
    site, _ = site_and_control(LON, LAT)
    site_m = reproject(site, 4326, utm_epsg(LON, LAT))
    assert site_m.area == pytest.approx(math.pi * 1000**2, rel=0.01)
    assert site.contains(Point(LON, LAT))


def test_control_is_a_2_to_5km_ring_that_excludes_the_site():
    site, control = site_and_control(LON, LAT)
    epsg = utm_epsg(LON, LAT)
    control_m = reproject(control, 4326, epsg)
    centre = reproject(Point(LON, LAT), 4326, epsg)

    assert control_m.area == pytest.approx(math.pi * (5000**2 - 2000**2), rel=0.01)
    assert len(control_m.interiors) == 1
    assert not control.intersects(site)
    assert not control.contains(Point(LON, LAT))
    # 1 km gap between site edge and ring, ring ends at 5 km
    assert control_m.distance(centre) == pytest.approx(2000, rel=0.01)
    assert control_m.hausdorff_distance(centre) == pytest.approx(5000, rel=0.01)


def test_custom_radii():
    site, control = site_and_control(LON, LAT, 500, 1000, 2000)
    epsg = utm_epsg(LON, LAT)
    assert reproject(site, 4326, epsg).area == pytest.approx(math.pi * 500**2, rel=0.01)
    assert reproject(control, 4326, epsg).area == pytest.approx(math.pi * (2000**2 - 1000**2), rel=0.01)


def test_dry_seasons_wrapping_year_end():
    seasons = dry_seasons([12, 1, 2], date(2019, 1, 1), date(2021, 6, 30))
    assert seasons == [
        (2019, date(2018, 12, 1), date(2019, 2, 28)),
        (2020, date(2019, 12, 1), date(2020, 2, 29)),  # leap year
        (2021, date(2020, 12, 1), date(2021, 2, 28)),
    ]


def test_dry_seasons_includes_season_in_progress_but_not_future_ones():
    seasons = dry_seasons([12, 1, 2], date(2024, 1, 1), date(2024, 12, 15))
    assert [y for y, _, _ in seasons] == [2024, 2025]
    assert dry_seasons([6, 7, 8], date(2024, 1, 1), date(2024, 5, 1)) == []


def test_dry_seasons_within_one_year():
    assert dry_seasons([6, 7, 8], date(2023, 1, 1), date(2023, 12, 31)) == [
        (2023, date(2023, 6, 1), date(2023, 8, 31))
    ]
