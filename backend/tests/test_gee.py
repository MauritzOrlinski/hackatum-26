"""Earth Engine indicators with the round trip (`_query`) mocked out."""

from datetime import date

import pytest
from shapely.geometry import box

from waterpoint.pipeline.geometry import site_and_control
from waterpoint.providers.gee import GEE_INDICATORS, BuildingDensity, ModisDryNdvi, Rainfall, calendar_years

AOI = box(33.19, 2.44, 33.21, 2.46)


def mock_query(provider, monkeypatch, value=lambda s: 0.5):
    calls = []

    def query(geometry, periods):
        calls.append([s for s, _ in periods])
        return [{"period_start": s, "period_end": e, "value": value(s), "quality": 6.0} for s, e in periods]

    monkeypatch.setattr(provider, "_query", query)
    return calls


def test_calendar_years_skips_the_running_year():
    assert calendar_years(date(2022, 1, 1), date(2024, 6, 30)) == [
        (date(2022, 1, 1), date(2022, 12, 31)),
        (date(2023, 1, 1), date(2023, 12, 31)),
    ]


def test_dry_season_rows_and_only_missing_periods_are_fetched_again(tmp_path, monkeypatch):
    provider = ModisDryNdvi(tmp_path, [12, 1, 2])
    calls = mock_query(provider, monkeypatch)

    rows = provider.fetch_timeseries(AOI, date(2020, 1, 1), date(2022, 1, 15))
    assert [(r.period_start, r.value, r.meta["partial_period"]) for r in rows] == [
        (date(2019, 12, 1), 0.5, False),
        (date(2020, 12, 1), 0.5, False),
        (date(2021, 12, 1), 0.5, True),  # season still running on 2022-01-15
    ]

    provider.fetch_timeseries(AOI, date(2020, 1, 1), date(2022, 1, 15))
    assert calls[1] == [date(2021, 12, 1)]  # finished seasons come from the cache


def test_building_count_becomes_density_and_stops_in_2023(tmp_path, monkeypatch):
    site, _ = site_and_control(33.2, 2.45)  # 1 km disc = 3.14 km2
    provider = BuildingDensity(tmp_path)
    mock_query(provider, monkeypatch, value=lambda s: 314.0)

    rows = provider.fetch_timeseries(site, provider.start, date(2026, 11, 28))

    assert [r.period_start.year for r in rows] == list(range(2016, 2024))
    assert rows[0].value == pytest.approx(100, rel=0.01)  # 314 buildings / 3.14 km2


def test_period_without_data_is_a_null_value(tmp_path, monkeypatch):
    provider = Rainfall(tmp_path)
    mock_query(provider, monkeypatch, value=lambda s: None)
    rows = provider.fetch_timeseries(AOI, date(2020, 1, 1), date(2021, 12, 31))
    assert [r.value for r in rows] == [None, None]


def test_every_gee_indicator_is_registered_in_the_pipeline():
    from waterpoint.pipeline.run import INDICATORS

    assert set(GEE_INDICATORS) <= set(INDICATORS)
