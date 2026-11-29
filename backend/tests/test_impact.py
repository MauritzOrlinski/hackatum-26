"""Organisation profiles: the statistics, and the API on a small hand-made database."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from waterpoint import config, impact
from waterpoint.db import core as db


def test_verdict_needs_a_beneficial_estimate_and_an_interval_clear_of_zero():
    assert impact.verdict(-0.5, -0.9, -0.1, higher_is_better=False) == impact.FOUND
    assert impact.verdict(-0.5, -0.9, 0.2, higher_is_better=False) == impact.INCONCLUSIVE
    assert impact.verdict(-0.5, None, None, higher_is_better=False) == impact.INCONCLUSIVE
    assert impact.verdict(0.5, 0.1, 0.9, higher_is_better=False) == impact.NONE
    assert impact.verdict(0.5, 0.1, 0.9, higher_is_better=True) == impact.FOUND


def test_site_effect_is_the_change_in_the_site_minus_ring_gap():
    years = range(2010, 2021)
    control = {y: 1.0 + 0.01 * (y % 3) for y in years}
    # before 2015 the site loses as much as the ring, afterwards 0.6 less
    site = {y: control[y] - (0.6 if y > 2015 else 0) + 0.02 * (y % 2) for y in years}
    e = impact.site_effect(site, control, 2015)
    assert e["value"] == pytest.approx(-0.6, abs=0.02)
    assert (e["years_before"], e["years_after"]) == (5, 5)  # the start year counts as neither
    assert e["low"] < e["value"] < e["high"] < 0
    assert impact.site_effect(site, control, 2005) is None  # nothing before the start


def test_too_few_years_give_no_interval():
    e = impact.site_effect({2014: 1, 2015: 1, 2016: 0, 2017: 0}, {y: 1 for y in range(2014, 2018)}, 2015)
    assert e["value"] == -1 and e["low"] is None


def test_window_change_uses_three_years_before_and_up_to_five_after():
    series = {y: (2.0 if y >= 2015 else 1.0) for y in range(2005, 2026)}
    assert impact.window_change(series, 2015) == (1.0, 5)
    assert impact.window_change(series, 2025) is None  # one year after the start is not enough


def test_peer_difference_compares_within_age_bands_and_leaves_out_bands_without_peers():
    # young points: mine 10 of 10 work, the 20 others 10 of 20. Old points: nobody else has any.
    mine = {0: (10, 10), 3: (4, 0)}
    everyone = {0: (30, 20), 3: (4, 0)}
    assert impact.peer_difference(mine, everyone) == (50.0, 10)
    assert impact.peer_difference({0: (4, 4)}, everyone) is None  # too few points of its own


def test_weighted_mean_interval_weights_districts_by_their_points():
    value, low, high = impact.weighted_mean_interval([10, 10, 40], [45, 45, 10])
    assert value == pytest.approx(13)
    assert low < value < high
    assert impact.weighted_mean_interval([10, 20], [1, 1]) == (15, None, None)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()
    with db.connect() as con:
        con.execute("INSERT INTO organisation VALUES ('GB-CHC-1/2', 'Forest Friends', 'ngo', '21', 'test')")
        con.execute(
            "INSERT INTO organisation VALUES ('name:forest friends', 'Forest friends', NULL, NULL, 'test')"
        )
        con.execute("INSERT INTO organisation VALUES ('name:wells', 'Wells Ltd', 'private', NULL, 'test')")
        con.execute(
            """INSERT INTO intervention (id, sector, source, source_id, title, organisation_id, org_role,
                                         country, location_precision, start_date, budget_usd)
               VALUES ('forest:P1', 'forest', 'karnik2024', 'P1', 'Test forest', 'GB-CHC-1/2', 'developer',
                       'UGA', 'area', '2015-03-01', NULL),
                      ('iati:A1:0', 'forest', 'iati', 'A1', 'Tree planting', 'GB-CHC-1/2', 'implementing',
                       'UGA', 'country', '2018-01-01', 1000),
                      ('wpdx:W1', 'water', 'wpdx', 'W1', 'Hand pump', 'name:wells', 'installer',
                       'UGA', 'point', '2019-07-01', NULL),
                      ('wpdx:W2', 'water', 'wpdx', 'W2', 'Hand pump', 'name:wells', 'installer',
                       'UGA', 'point', '2019-07-01', NULL)"""
        )
        con.execute("INSERT INTO intervention_org VALUES ('iati', 'A1', 'GB-CHC-1/2', 'implementing')")
        con.execute("INSERT INTO intervention_area VALUES ('forest:P1', ST_Point(33, 2), 12.5, 1, 4)")
        for wpdx_id, status, people in (("W1", "Yes", 2000), ("W2", "No", 300)):
            con.execute(
                """INSERT INTO water_point (wpdx_id, lat, lon, status_id, local_population, report_date,
                                            geom, dataset, loaded_at)
                   VALUES (?, 2, 33, ?, ?, '2021-05-01', ST_Point(33, 2), 'test', now()::TIMESTAMP)""",
                [wpdx_id, status, people],
            )
        for kind in ("site", "control"):
            con.execute(
                """INSERT INTO aoi VALUES (?, 'Test forest', ?, 'forest:P1', ST_Point(33, 2), '2015-03-01', ?)""",
                [f"forest:P1-{kind}", kind, json.dumps({"sector": "forest"})],
            )
            for year in range(2010, 2021):
                loss = 1.0 + 0.01 * (year % 3)
                if kind == "site" and year > 2015:
                    loss -= 0.6 + 0.02 * (year % 2)
                con.execute(
                    "INSERT INTO indicator_value VALUES (?, 'forest_loss_pct', ?, ?, ?, NULL, 't', '{}', now()::TIMESTAMP)",
                    [f"forest:P1-{kind}", date(year, 1, 1), date(year, 12, 31), loss],
                )

    from waterpoint.api.main import app

    with TestClient(app) as c:
        yield c


def test_directory_can_be_searched_and_filtered(client):
    body = client.get("/organisations").json()
    assert body["total"] == 2  # the name-only duplicate has no activity of its own
    assert [o["name"] for o in body["organisations"]] == ["Forest Friends", "Wells Ltd"]
    friends = body["organisations"][0]
    assert (friends["activities"], friends["measured_sites"], friends["sectors"]) == (2, 1, ["forest"])
    assert client.get("/organisations", params={"q": "well"}).json()["total"] == 1
    assert (
        client.get("/organisations", params={"sector": "water"}).json()["organisations"][0]["water_points"]
        == 2
    )
    assert client.get("/organisations", params={"measured": True, "org_type": "ngo"}).json()["total"] == 1


def test_profile_lists_projects_and_a_site_estimate_with_its_verdict(client):
    body = client.get("/organisations/GB-CHC-1/2").json()  # ids may contain slashes
    assert body["organisation"]["same_name"] == [{"id": "name:forest friends", "name": "Forest friends"}]
    assert body["summary"]["activities"] == 2 and body["summary"]["budget_usd"] == 1000
    assert {p["title"]: p["measured_site_id"] for p in body["projects"]} == {
        "Tree planting": None,
        "Test forest": "forest:P1",
    }
    by_metric = {(e["level"], e["metric"]): e for e in body["estimates"]}
    assert by_metric[("output", "Project area")]["value"] == 12.5
    site = by_metric[("site", "Forest loss per year")]
    assert site["value"] == pytest.approx(-0.61, abs=0.02)
    assert site["evidence"] == "evidence found" and site["sites"][0]["site_id"] == "forest:P1"
    assert client.get("/organisations/nope").status_code == 404


def test_water_points_are_counted_not_listed(client):
    body = client.get("/organisations/name:wells").json()
    assert body["projects"] == [] and body["summary"]["water_points"] == 2
    values = {e["metric"]: e["value"] for e in body["estimates"]}
    assert values["Water points in the registry"] == 2
    assert values["Had water at the last visit"] == 50
    assert values["People the working points can serve, at most"] == 500  # 2,000 nearby, capped
    assert all(e["evidence"] == "reported" for e in body["estimates"])


def test_heatmap_ranks_run_from_0_to_1_and_ties_share_the_lower_rank():
    from waterpoint import heatmap

    assert heatmap.ranks({"a": 1, "b": 2}) == {}  # too few to rank
    assert heatmap.ranks({"a": 5, "b": 1, "c": 9}) == {"a": 0.5, "b": 0, "c": 1}
    assert heatmap.ranks({"a": 0, "b": 0, "c": 0, "d": 4}) == {"a": 0, "b": 0, "c": 0, "d": 1}


def test_heatmap_outcome_index_ranks_across_all_districts_with_better_always_higher():
    from waterpoint import heatmap

    outcomes = {
        "forest": {"a": -0.5, "b": 0.0, "c": 0.4},  # change in loss: lower is better
        "water": {"a": -5.0, "b": 0.0, "c": 5.0, "d": 10.0},  # change in share with water
        "energy": {"a": 1.0},  # a single district cannot be ranked
    }
    index = heatmap.outcome_index(outcomes)
    assert index == {"a": 0.5, "b": pytest.approx(5 / 12), "c": pytest.approx(1 / 3), "d": 1.0}


def test_heatmap_activity_weight_gives_each_sector_diminishing_returns():
    from waterpoint import heatmap

    one_sector = heatmap.activity_weight({"water": 1000}, scale=20)
    two_sectors = heatmap.activity_weight({"water": 500, "forest": 500}, scale=20)
    assert 0 < one_sector < two_sectors < 1
    assert heatmap.activity_weight({"water": 10**9}, scale=5) == 1.0


def test_heatmap_window_change():
    from waterpoint import heatmap

    series = {y: 2.0 for y in range(2016, 2021)} | {y: 3.0 for y in range(2021, 2026)}
    assert heatmap.window_change(series, relative=False) == pytest.approx(1.0)
    assert heatmap.window_change(series, relative=True) == pytest.approx(50.0)
    assert heatmap.window_change({2024: 1.0, 2017: 1.0}, relative=False) is None


def test_night_lights_lose_their_yearly_background():
    from waterpoint import heatmap

    # ten dark districts carry only the floor, which jumps in 2017; one town is lit
    series = {f"dark{i}": {2016: 0.0, 2017: 0.2} for i in range(10)} | {"town": {2016: 1.0, 2017: 1.5}}
    clean = heatmap.remove_background(series)
    assert clean["dark0"] == {2016: 0.0, 2017: 0.0}
    assert clean["town"] == {2016: 1.0, 2017: pytest.approx(1.3)}


def test_light_change_is_damped_and_zero_where_nothing_is_lit():
    from waterpoint import heatmap

    assert heatmap.light_change(0.01, 0.03) == 0.0  # below detection in both windows
    assert heatmap.light_change(0.0, 0.25) == pytest.approx(1.0)  # 0.25 / (0 + 0.25)
    assert heatmap.light_change(1.0, 1.5) == pytest.approx(0.4)  # 0.5 / 1.25
    assert heatmap.light_change(1.0, 0.5) < 0


def test_wealth_is_ranked_within_each_country(tmp_path, monkeypatch):
    from waterpoint import heatmap

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()

    with db.connect() as con:
        for region_id, country, value in (("a", "UGA", -0.5), ("b", "UGA", 0.1), ("c", "UGA", 0.9),
                                          ("x", "KEN", 5.0), ("y", "KEN", 6.0), ("z", "KEN", 7.0)):  # fmt: skip
            con.execute("INSERT INTO region VALUES (?, ?, 2, ?, ST_GeomFromText('POINT(0 0)'), 'test')",
                        [region_id, country, region_id])  # fmt: skip
            con.execute("INSERT INTO region_indicator VALUES (?, 'rwi', DATE '2021-01-01', DATE '2021-12-31', ?, 'test', now())",
                        [region_id, value])  # fmt: skip
        wealth = heatmap.relative_wealth(con)
    # Kenya's lowest value is far above Uganda's highest, yet both countries span 0 to 1
    assert wealth == {"a": 0, "b": 0.5, "c": 1, "x": 0, "y": 0.5, "z": 1}


def test_health_access_ranks_the_shortest_walk_highest(tmp_path, monkeypatch):
    from waterpoint import heatmap

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()
    with db.connect() as con:
        for region_id, minutes in (("near", 20.0), ("middle", 90.0), ("far", 600.0)):
            con.execute(
                "INSERT INTO region_indicator VALUES (?, 'health_walk_min', DATE '2019-01-01', DATE '2019-12-31', ?, 'test', now())",
                [region_id, minutes],
            )
        assert heatmap.health_access(con) == {"near": 1, "middle": 0.5, "far": 0}


def test_wellbeing_averages_the_parts_a_district_has(monkeypatch):
    from waterpoint import heatmap

    monkeypatch.setattr(heatmap, "economic_state", lambda con: {"a": 1.0, "b": 0.0})
    monkeypatch.setattr(heatmap, "health_access", lambda con: {"a": 0.5, "c": 0.4})
    monkeypatch.setattr(heatmap, "relative_wealth", lambda con: {"a": 0.0})
    monkeypatch.setattr(heatmap, "_countries", lambda con: {})
    monkeypatch.setattr(heatmap, "national_ranks", lambda countries, kind: [])
    # means: a 0.5, b 0.0, c 0.4; ranked again among the three
    assert heatmap.economic_wellbeing(None) == {"a": 1.0, "b": 0.0, "c": 0.5}


def test_top_ngos_counts_located_activity_of_ngos_inside_the_window(tmp_path, monkeypatch):
    from waterpoint import heatmap

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()
    with db.connect() as con:
        for org, name, kind in (("W", "Well NGO", "ngo"), ("G", "A Ministry", "government")):
            con.execute(
                "INSERT INTO organisation (id, name, org_type, source) VALUES (?, ?, ?, 'test')",
                [org, name, kind],
            )
        points = [
            ("W", 33.0, 1.0),
            ("W", 33.1, 1.1),
            ("W", 40.0, 9.0),
            ("G", 33.0, 1.0),
        ]  # one of W's is far away
        for i, (org, lon, lat) in enumerate(points):
            con.execute(
                """INSERT INTO intervention (id, sector, source, source_id, organisation_id, country, lat, lon,
                                             location_precision)
                   VALUES (?, 'water', 'wpdx', ?, ?, 'UGA', ?, ?, 'point')""",
                [f"p{i}", f"p{i}", org, lat, lon],
            )
        activity = (
            "INSERT INTO ngo_activity (activity_id, source, map_key, organisation_id, org_name, org_type,"
            " sector, lat, lon) VALUES (?, 'iati', ?, ?, ?, ?, ?, 1.0, 33.0)"
        )
        for i in range(3):
            con.execute(activity, [f"a{i}", f"a{i}", "S", "School NGO", "National NGO", "other"])
        con.execute(activity, ["un", "un", "UN", "A UN agency", "United Nations", "other"])
        window = (32.5, 0.5, 33.5, 1.5)
        assert heatmap.top_ngos(con, window) == [
            {"id": "S", "name": "School NGO", "activities": 3, "water_points": 0},
            {"id": "W", "name": "Well NGO", "activities": 2, "water_points": 2},
        ]  # the ministry and the UN agency are not NGOs
        assert [n["id"] for n in heatmap.top_ngos(con, window, sectors=["water"])] == ["W"]
        assert heatmap.top_ngos(con, (0, 0, 1, 1)) == []


def test_strength_is_a_logarithmic_scale_of_the_size_not_of_the_rank():
    from waterpoint import heatmap

    values = {f"d{i}": float(i) for i in range(21)}  # 0 .. 20; the best twentieth starts at 19
    scaled = heatmap.strength(values, bottom=0.0)
    assert scaled["d0"] == 0 and scaled["d19"] == scaled["d20"] == 1
    # small values are lifted into view, and a larger value always shows stronger
    assert 0.1 < scaled["d1"] < 0.2 and 0.65 < scaled["d10"] < 0.75
    assert [scaled[f"d{i}"] for i in range(20)] == sorted(scaled[f"d{i}"] for i in range(20))
    # a worse-than-nothing change shows as nothing, and one extreme district does not set the scale
    assert heatmap.strength(values | {"bad": -5.0, "huge": 1e6}, bottom=0.0)["bad"] == 0
    assert heatmap.strength(values | {"huge": 1e6}, bottom=0.0)["d10"] > 0.1


def test_absolute_change_weights_sectors_by_how_well_they_are_measured():
    from waterpoint import heatmap

    lights = {f"d{i}": float(i) for i in range(21)}
    water = {f"d{i}": 0.0 for i in range(21)} | {"d20": 10.0, "d19": 10.0, "d18": 10.0}
    both = heatmap.outcome_strength({"energy": lights, "water": water})
    # d18: lights below full strength, water at full; water counts half as much
    lit = heatmap.strength(lights, 0.0)["d18"]
    assert both["d18"] == pytest.approx((1.0 * lit + 0.5 * 1.0) / 1.5)
    # more forest loss everywhere is no improvement anywhere: nothing to show
    assert heatmap.outcome_strength({"forest": {f"d{i}": float(i) for i in range(21)}}) == {}


def test_national_indicators_scale_an_absolute_score_and_never_make_one():
    from waterpoint import heatmap

    local = {"a": 0.4, "b": 0.0, "c": 0.9}
    best, worst = [{"a": 1.0, "b": 1.0, "c": 1.0}], [{"a": 0.0}]
    assert heatmap.adjusted(local, best) == pytest.approx({"a": 0.5, "b": 0.0, "c": 1.0})  # +25 %, capped
    assert heatmap.adjusted(local, worst)["a"] == pytest.approx(0.3)
    assert heatmap.adjusted(local, [{"a": 0.5}]) == local and heatmap.adjusted(local, []) == local
