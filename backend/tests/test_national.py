import json

import pytest

from waterpoint import heatmap, national


@pytest.mark.parametrize("indicator", national.INDICATORS)
def test_snapshot_coverage(indicator):
    data = national.snapshot(indicator)
    assert len(data["countries"]) == 54
    for series in data["countries"].values():
        assert [p["year"] for p in series] == sorted({p["year"] for p in series})
        if indicator != "basic_sanitation":
            assert len([p for p in series if 2000 <= p["year"] <= 2024]) == 25
        else:
            assert series  # Sanitation has genuine gaps; do not invent observations.
        assert all(0 <= p["value"] <= (1000 if indicator == "under_five_mortality" else 100) for p in series)


def test_freshness_and_units(monkeypatch):
    monkeypatch.setattr(national, "snapshot", lambda key: {
        "source": "test", "updated": "2026", "countries": {
            "A": [{"year": 2000, "value": 120}, {"year": 2016, "value": 60}],
            "B": [{"year": 2015, "value": 50}], "C": [{"year": 2027, "value": 20}],
        },
    })
    assert national.context("under_five_mortality", "A", year=2026)["change"] == -60
    assert national.context("under_five_mortality", "A", year=2026)["weight"] == 0.25
    assert national.context("under_five_mortality", "B", year=2026)["status"] == "stale"
    assert national.context("under_five_mortality", "C", year=2026)["status"] == "missing"
    assert national.context("under_five_mortality", "D", year=2026)["latest"] is None


@pytest.mark.parametrize("indicator,expected", [("under_five_mortality", {"a": 1, "a2": 1, "b": 0, "c": .5}),
                                                ("clean_cooking", {"a": 0, "a2": 0, "b": 1, "c": .5})])
def test_direction_and_country_weight(monkeypatch, indicator, expected):
    monkeypatch.setattr(national, "snapshot", lambda key: {"countries": {"A": [], "B": [], "C": []}})
    monkeypatch.setattr(national, "context", lambda key, c: {
        "eligible": True, "latest": {"value": {"A": 20, "B": 80, "C": 50}[c]},
    })

    class Connection:
        def execute(self, sql):
            return self

        def fetchall(self):
            return [("a", "A"), ("a2", "A"), ("b", "B"), ("c", "C"), ("missing", "D")]

    assert national.district_ranks(Connection(), indicator) == expected


def test_national_indicators_adjust_wellbeing_with_a_quarter_weight_and_never_create_a_district(monkeypatch):
    monkeypatch.setattr(heatmap, "economic_state", lambda con: {"a": .6, "b": .5, "c": .4})
    monkeypatch.setattr(heatmap, "health_access", lambda con: {})
    monkeypatch.setattr(heatmap, "relative_wealth", lambda con: {})
    monkeypatch.setattr(heatmap, "_countries", lambda con: {})
    monkeypatch.setattr(heatmap, "national_ranks", lambda countries, kind: [{"a": 0, "b": 1, "no_local": 1}])
    # a: (0.6 + 0.25 * 0) / 1.25 = 0.48, b: (0.5 + 0.25 * 1) / 1.25 = 0.60, c: 0.40 (no national figure)
    assert heatmap.economic_wellbeing(None) == {"a": .5, "b": 1, "c": 0}


def test_national_level_needs_a_recent_observation_and_change_one_in_each_window():
    series = [{"year": 2012, "value": 40}, {"year": 2018, "value": 50}, {"year": 2023, "value": 62}]
    assert heatmap.national_level(series, 2026) == 62
    assert heatmap.national_level(series[:1], 2026) is None  # 14 years old
    assert heatmap.national_change(series) == 12  # 2023 against 2018
    assert heatmap.national_change(series[:2]) is None  # nothing in 2021-25


def test_national_ranks_rank_countries_once_and_turn_mortality_around(monkeypatch):
    monkeypatch.setattr(heatmap, "_national_series", lambda: {
        "under_five_mortality": {c: [{"year": 2024, "value": v}] for c, v in (("A", 20), ("B", 80), ("C", 50))},
        "clean_cooking": {c: [{"year": 2024, "value": v}] for c, v in (("A", 20), ("B", 80), ("C", 50))},
    })
    countries = {"a": "A", "a2": "A", "b": "B", "c": "C", "elsewhere": "D"}
    mortality, cooking = heatmap.national_ranks(countries, "level", year=2026)
    assert mortality == {"a": 1, "a2": 1, "b": 0, "c": .5}  # fewer deaths is better
    assert cooking == {"a": 0, "a2": 0, "b": 1, "c": .5}


@pytest.mark.parametrize("indicator", national.INDICATORS)
def test_map_keeps_raw_units_and_stale_geometry(monkeypatch, indicator):
    monkeypatch.setattr(national, "context", lambda key, c: {
        "eligible": c == "A", "latest": {"value": 155, "year": 2024},
        "status": "included" if c == "A" else "stale",
    })

    class Connection:
        def execute(self, sql):
            assert "level = 1" in sql
            return self

        def fetchall(self):
            return [(c, '{"type":"Polygon","coordinates":[]}') for c in ("A", "B")]

    features = json.loads(heatmap.outcome_geojson(Connection(), mode=indicator))["features"]
    assert features[0]["properties"]["value"] == 155
    assert features[1]["properties"]["value"] is None
