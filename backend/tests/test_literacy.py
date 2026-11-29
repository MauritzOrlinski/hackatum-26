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
    monkeypatch.setattr(heatmap, "national_ranks", lambda countries, kind: [{"a": 1, "b": 0, "no_local_data": 1}])
    # a: (0.5 + 0.25) / 1.25 = 0.60 overtakes b: 0.55 / 1.25 = 0.44; c has no national figure: 0.40
    assert heatmap.economic_wellbeing(None) == {"a": 1, "b": 0.5, "c": 0}


def test_snapshot_coverage_and_values():
    data = literacy.snapshot()
    assert len(data["countries"]) == 54
    assert sum(len(v) >= 2 for v in data["countries"].values()) == 49
    for series in data["countries"].values():
        assert [p["year"] for p in series] == sorted({p["year"] for p in series})
        assert all(0 <= p["value"] <= 100 for p in series)


def test_country_rank_is_shared_by_districts(monkeypatch):
    monkeypatch.setattr(literacy, "snapshot", lambda: {"countries": {"A": [], "B": [], "C": []}})
    monkeypatch.setattr(
        literacy, "context", lambda c: {"eligible": True, "latest": {"value": {"A": 30, "B": 60, "C": 90}[c]}}
    )

    class Connection:
        def execute(self, sql):
            return self

        def fetchall(self):
            return [("a1", "A"), ("a2", "A"), ("b", "B"), ("c", "C"), ("missing", "D")]

    assert literacy.district_ranks(Connection()) == {"a1": 0, "a2": 0, "b": 0.5, "c": 1}


def test_literacy_map_preserves_rates_and_marks_stale_data(monkeypatch):
    import json

    monkeypatch.setattr(
        literacy,
        "context",
        lambda country: {
            "eligible": country == "A",
            "latest": {"value": 73.5, "year": 2022 if country == "A" else 1990},
            "status": "included" if country == "A" else "stale",
        },
    )

    class Connection:
        def execute(self, sql):
            assert "level = 1" in sql
            return self

        def fetchall(self):
            geometry = '{"type":"Polygon","coordinates":[]}'
            return [("A", geometry), ("B", geometry)]

    features = json.loads(heatmap.outcome_geojson(Connection(), mode="literacy"))["features"]
    assert features[0]["properties"]["value"] == 73.5
    assert features[0]["properties"]["year"] == 2022
    assert features[1]["properties"]["value"] is None
    assert features[1]["properties"]["status"] == "stale"
