import json

import pytest

from waterpoint import heatmap, literacy, national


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
    assert national.context("under_five_mortality", "A", year=2026)["weight"] == 0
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


def test_national_components_do_not_affect_wellbeing(monkeypatch):
    monkeypatch.setattr(heatmap, "economic_state", lambda con: {"a": .6, "b": .5, "c": .4})
    monkeypatch.setattr(heatmap, "health_access", lambda con: {})
    monkeypatch.setattr(heatmap, "relative_wealth", lambda con: {})
    monkeypatch.setattr(literacy, "district_ranks", lambda con: {"a": 0, "b": 1})
    monkeypatch.setattr(national, "district_ranks", lambda con, key: {"a": 0, "b": 1, "no_local": 1})
    # Only local values determine ranking; national-only districts stay absent.
    assert heatmap.economic_wellbeing(None) == {"a": 1, "b": .5, "c": 0}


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
