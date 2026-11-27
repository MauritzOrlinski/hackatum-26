"""VIIRS provider with the Earth Engine round trip (`_query`) mocked out."""

from datetime import date

import pytest
from shapely.geometry import box

from waterpoint.providers.viirs import ViirsMonthlyNtl

AOI = box(33.19, 2.44, 33.21, 2.46)


@pytest.fixture
def provider(tmp_path, monkeypatch):
    p = ViirsMonthlyNtl(cache_dir=tmp_path)
    p.calls = []
    available = {
        date(2024, 1, 1): (0.31, 9.0),
        date(2024, 2, 1): (None, 0.0),  # fully masked month
        date(2024, 3, 1): (0.35, 12.0),
    }

    def query(geometry, start, end):
        p.calls.append((start, end))
        return [
            {"month": m, "avg_rad": rad, "cf_cvg": cov}
            for m, (rad, cov) in available.items()
            if start <= m <= end
        ]

    monkeypatch.setattr(p, "_query", query)
    p.available = available
    return p


def test_monthly_rows(provider):
    rows = provider.fetch_timeseries(AOI, date(2024, 1, 1), date(2024, 3, 31))

    assert [(r.period_start, r.period_end) for r in rows] == [
        (date(2024, 1, 1), date(2024, 1, 31)),
        (date(2024, 2, 1), date(2024, 2, 29)),
        (date(2024, 3, 1), date(2024, 3, 31)),
    ]
    assert [r.value for r in rows] == [0.31, None, 0.35]
    assert [r.quality for r in rows] == [9.0, 0.0, 12.0]


def test_rerun_only_asks_for_months_after_the_cache(provider):
    provider.fetch_timeseries(AOI, date(2024, 1, 1), date(2024, 3, 31))
    provider.available[date(2024, 4, 1)] = (0.4, 10.0)
    rows = provider.fetch_timeseries(AOI, date(2024, 1, 1), date(2024, 4, 30))

    assert provider.calls == [
        (date(2024, 1, 1), date(2024, 3, 31)),
        (date(2024, 4, 1), date(2024, 4, 30)),
    ]
    assert [r.value for r in rows] == [0.31, None, 0.35, 0.4]
