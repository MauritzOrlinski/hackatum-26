"""Sentinel-2 provider with the network (`_search`, `_load`) mocked out."""

from datetime import date, datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from shapely.geometry import box

from waterpoint.providers.sentinel2 import Sentinel2DrySeasonNdvi, one_item_per_day, scene_stats

AOI = box(33.19, 2.44, 33.21, 2.46)


def test_scene_stats_masks_clouds_nodata_and_outside():
    red = np.array([[1000, 1000], [1000, 0]])
    nir = np.array([[3000, 9000], [3000, 0]])
    scl = np.array([[4, 9], [4, 0]])  # vegetation, cloud, vegetation, nodata
    inside = np.array([[True, True], [False, True]])

    stats = scene_stats(red, nir, scl, inside)

    # only the top-left pixel is inside, has data and is clear
    assert stats["ndvi_median"] == pytest.approx(0.5)
    assert stats["valid_fraction"] == pytest.approx(1 / 3)
    assert stats["data_fraction"] == pytest.approx(2 / 3)


def test_scene_stats_all_cloud():
    ones = np.ones((2, 2))
    stats = scene_stats(ones * 1000, ones * 3000, ones * 9, ones.astype(bool))
    assert stats["ndvi_median"] is None
    assert stats["valid_fraction"] == 0.0


def fake_dataset(scenes: list[tuple[str, int, int, int]]) -> xr.Dataset:
    """4x4 px scenes with uniform (red, nir, scl) values per date."""
    times = pd.to_datetime([s[0] for s in scenes])

    def band(i, dtype):
        return (("time", "y", "x"), np.stack([np.full((4, 4), s[i], dtype) for s in scenes]))

    return xr.Dataset(
        {"red": band(1, "uint16"), "nir": band(2, "uint16"), "scl": band(3, "uint8")},
        coords={"time": times},
    )


@pytest.fixture
def provider(tmp_path, monkeypatch):
    p = Sentinel2DrySeasonNdvi([12, 1, 2], cache_dir=tmp_path)
    calls = {"search": 0, "load": 0}

    def search(geometry, s, e):
        calls["search"] += 1
        return ["item"] if s == date(2019, 12, 1) else []  # only season 2020 has scenes

    def load(items, geometry):
        calls["load"] += 1
        ds = fake_dataset(
            [
                ("2019-12-10", 1000, 3000, 4),  # clear, NDVI 0.5
                ("2020-01-05", 1000, 9000, 9),  # cloud -> ignored
                ("2020-01-20", 2000, 3000, 5),  # clear, NDVI 0.2
                ("2020-02-01", 1000, 4000, 4),  # clear, NDVI 0.6
                ("2020-02-15", 0, 0, 0),  # outside the swath -> not counted at all
            ]
        )
        return ds, np.ones((4, 4), dtype=bool)

    monkeypatch.setattr(p, "_search", search)
    monkeypatch.setattr(p, "_load", load)
    p.calls = calls
    return p


def test_season_value_is_median_of_clear_scenes(provider):
    rows = provider.fetch_timeseries(AOI, date(2019, 6, 1), date(2020, 6, 1))

    assert len(rows) == 1
    row = rows[0]
    assert (row.period_start, row.period_end) == (date(2019, 12, 1), date(2020, 2, 29))
    assert row.value == pytest.approx(0.5)  # median of 0.5, 0.2, 0.6
    assert row.quality == pytest.approx(3 / 4)  # 3 of the 4 covering scenes are clear
    assert row.meta == {"season": 2020, "n_scenes": 4, "n_scenes_used": 3, "partial_season": False}


def test_season_without_scenes_gives_null_value(provider):
    rows = provider.fetch_timeseries(AOI, date(2020, 6, 1), date(2021, 6, 1))
    assert [(r.value, r.quality, r.meta["n_scenes"]) for r in rows] == [(None, 0.0, 0)]


def test_finished_seasons_are_cached_on_disk(provider):
    first = provider.fetch_timeseries(AOI, date(2019, 6, 1), date(2020, 6, 1))
    second = provider.fetch_timeseries(AOI, date(2019, 6, 1), date(2020, 6, 1))

    assert provider.calls == {"search": 1, "load": 1}
    assert second[0].value == first[0].value


def test_season_in_progress_is_not_cached(provider):
    today = date(2020, 1, 25)  # inside season 2020
    rows = provider.fetch_timeseries(AOI, date(2019, 6, 1), today)
    provider.fetch_timeseries(AOI, date(2019, 6, 1), today)

    assert rows[0].meta["partial_season"] is True
    assert provider.calls["search"] == 2


def fake_item(id, day, footprint):
    return SimpleNamespace(
        id=id,
        datetime=datetime.fromisoformat(day),
        geometry=footprint.__geo_interface__,
        properties={},
    )


def test_overlapping_tiles_are_reduced_to_one_scene_per_day():
    whole = box(33.0, 2.0, 34.0, 3.0)  # covers the AOI
    edge = box(33.2, 2.0, 34.0, 3.0)  # swath edge cuts through the AOI
    items = [
        fake_item("S2A_36NWH_20200105_0_L2A", "2020-01-05", whole),
        fake_item("S2A_36NXH_20200105_0_L2A", "2020-01-05", whole),  # same data, other tile
        fake_item("S2B_36NWH_20200110_0_L2A", "2020-01-10", whole),
        fake_item("S2B_36NWH_20200110_1_L2A", "2020-01-10", whole),  # reprocessed duplicate
        fake_item("S2A_36NWH_20200115_0_L2A", "2020-01-15", edge),
        fake_item("S2A_36NXH_20200115_0_L2A", "2020-01-15", edge),  # neither covers: keep both
    ]

    kept = [i.id for i in one_item_per_day(items, AOI)]

    assert kept == [
        "S2A_36NWH_20200105_0_L2A",
        "S2B_36NWH_20200110_1_L2A",
        "S2A_36NWH_20200115_0_L2A",
        "S2A_36NXH_20200115_0_L2A",
    ]
