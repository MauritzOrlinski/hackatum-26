from waterpoint import heatmap, literacy


def test_freshness_and_history(monkeypatch):
    monkeypatch.setattr(
        literacy,
        "snapshot",
        lambda: {
            "source": "test",
            "updated": "2026-11-11",
            "countries": {
                "AAA": [{"year": 2000, "value": 40}, {"year": 2016, "value": 70}],
                "BBB": [{"year": 2015, "value": 60}],
                "CCC": [{"year": 2027, "value": 90}],
            },
        },
    )
    fresh = literacy.context("AAA", year=2026)
    assert fresh["eligible"] and fresh["weight"] == 0.25
    assert fresh["change_pp"] == 30
    assert literacy.context("BBB", year=2026)["status"] == "stale"
    assert literacy.context("CCC", year=2026)["status"] == "missing"
    assert literacy.context("DDD", year=2026)["latest"] is None


def test_a_national_figure_can_tip_two_districts_that_are_close(monkeypatch):
    monkeypatch.setattr(heatmap, "economic_state", lambda con: {"a": 0.5, "b": 0.55, "c": 0.4})
    monkeypatch.setattr(heatmap, "health_access", lambda con: {})
    monkeypatch.setattr(heatmap, "relative_wealth", lambda con: {})
    monkeypatch.setattr(heatmap, "_countries", lambda con: {})
    monkeypatch.setattr(heatmap, "national_ranks", lambda countries, kind, **kwargs: [{"a": 1, "b": 0, "no_local_data": 1}])
    # a: (0.5 + 0.25) / 1.25 = 0.60 overtakes b: 0.55 / 1.25 = 0.44; c has no national figure: 0.40
    assert heatmap.economic_wellbeing(None) == {"a": 1, "b": 0.5, "c": 0}


def test_snapshot_coverage_and_values():
    data = literacy.snapshot()
    assert len(data["countries"]) == 54
    assert sum(len(v) >= 2 for v in data["countries"].values()) == 49
    for series in data["countries"].values():
        assert [p["year"] for p in series] == sorted({p["year"] for p in series})
        assert all(0 <= p["value"] <= 100 for p in series)
