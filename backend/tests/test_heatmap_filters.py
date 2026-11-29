from waterpoint import heatmap


def test_national_indicator_selection(monkeypatch):
    compute = heatmap.national_ranks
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
