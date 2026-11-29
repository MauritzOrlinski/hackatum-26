import pytest

from waterpoint import heatmap


@pytest.mark.parametrize("compute", [heatmap.national_ranks, heatmap.national_strengths])
def test_national_indicator_selection(monkeypatch, compute):
    series = {
        "literacy": {c: [{"year": 2025, "value": v}] for c, v in zip("ABC", [10, 20, 30])},
        "clean_cooking": {c: [{"year": 2025, "value": v}] for c, v in zip("ABC", [30, 20, 10])},
    }
    monkeypatch.setattr(heatmap, "_national_series", lambda: series)
    countries = dict(zip("abc", "ABC"))
    selected = compute(countries, "level", 2026, ["literacy"])
    assert len(selected) == 1
    assert selected[0]["a"] < selected[0]["b"] <= selected[0]["c"]
    assert compute(countries, "level", 2026, []) == []


def test_wellbeing_uses_only_selected_local_indicators(monkeypatch):
    monkeypatch.setattr(heatmap, "economic_state", lambda con: {"a": 0, "b": 0.5, "c": 1})
    monkeypatch.setattr(heatmap, "health_access", lambda con: {"a": 1, "b": 0.5, "c": 0})
    monkeypatch.setattr(heatmap, "relative_wealth", lambda con: {})
    monkeypatch.setattr(heatmap, "_countries", lambda con: {})
    monkeypatch.setattr(heatmap, "_national_series", dict)
    assert heatmap.economic_wellbeing(None, ["energy"]) == {"a": 0, "b": 0.5, "c": 1}
    assert heatmap.economic_wellbeing(None, ["health_access"]) == {"a": 1, "b": 0.5, "c": 0}
    assert heatmap.economic_wellbeing(None, []) == {}


def test_absolute_wellbeing_filters_local_measurements(monkeypatch):
    lights = {f"d{i}": (0.0, float(i)) for i in range(21)}
    monkeypatch.setattr(heatmap, "_night_lights", lambda con: lights)
    monkeypatch.setattr(heatmap, "_countries", lambda con: {})
    monkeypatch.setattr(heatmap, "_national_series", dict)
    # No database is needed when health access is excluded.
    selected = heatmap.wellbeing_strength(None, ["energy"])
    assert selected["d0"] == 0
    assert selected["d20"] == 1
    assert heatmap.wellbeing_strength(None, []) == {}
    # Preserve main's exclusion of relative wealth from the absolute scale.
    assert heatmap.wellbeing_strength(None, ["relative_wealth"]) == {}
