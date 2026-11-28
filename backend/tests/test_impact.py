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
