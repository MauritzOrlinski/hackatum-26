"""The contribution test: did an organisation's districts improve, and what is its share?"""

from datetime import date

import pytest

from waterpoint import config, contribution, impact
from waterpoint.db import core as db


def test_change_needs_night_lights_on_both_sides_of_the_start():
    series = {year: 1.0 for year in range(2014, 2020)} | {year: 2.0 for year in range(2020, 2026)}
    assert contribution.window_change(series, 2020) == pytest.approx((2 - 1) / 1.25)
    assert contribution.window_change(series, 2015) is None  # one year before
    assert contribution.window_change(series, 2025) is None  # one year after


def test_a_district_is_judged_against_the_comparison_districts():
    comparison = [i / 10 for i in range(11)]  # 0.0 .. 1.0
    assert contribution.classify(0.9, comparison) == "improved"
    assert contribution.classify(0.5, comparison) == "no effect"
    assert contribution.classify(0.1, comparison) == "worsened"
    assert contribution.classify(0.8, comparison) == "no effect"  # has to beat the limit


def test_shares_go_by_budget_and_by_activities_where_a_budget_is_missing():
    district = [
        {"budget_usd": 300.0, "activities": 1, "without_budget": 0},
        {"budget_usd": 100.0, "activities": 3, "without_budget": 0},
    ]
    contribution.shares(district)
    assert [e["share"] for e in district] == [0.75, 0.25] and district[0]["other_orgs"] == 1
    district[1]["without_budget"] = 1
    contribution.shares(district)
    assert [(e["share"], e["share_method"]) for e in district] == [(0.25, "activities"), (0.75, "activities")]


def test_verdict_needs_enough_districts_and_more_improvement_than_chance():
    assert contribution.verdict(4, 4) == (None, impact.INCONCLUSIVE)
    assert contribution.verdict(10, 6)[1] == impact.FOUND
    assert contribution.verdict(10, 2)[1] == impact.NONE
    assert contribution.verdict(6, 2)[1] == impact.INCONCLUSIVE  # too few to rule a contribution out


def test_summary_counts_results_and_owned_improvements():
    engagements = [
        {"result": "improved", "share": 1.0, "budget_usd": 100.0, "other_orgs": 0},
        {"result": "improved", "share": 0.25, "budget_usd": 50.0, "other_orgs": 3},
        {"result": "worsened", "share": 0.5, "budget_usd": None, "other_orgs": 1},
        {"result": None, "share": 1.0, "budget_usd": None, "other_orgs": 0},
    ]
    s = contribution.summarise(engagements)
    assert (s["districts"], s["measured"], s["improved"], s["no_effect"], s["worsened"]) == (4, 3, 2, 0, 1)
    assert s["owned_improved"] == 1.25 and s["budget_usd"] == 150.0 and s["verdict"] == impact.INCONCLUSIVE


def test_compute_stores_engagements_and_the_summary_of_an_organisation(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()
    with db.connect() as con:
        # twelve districts: the NGO starts in D0 in 2020, where the lights double; the rest stay flat
        for i in range(12):
            con.execute(
                "INSERT INTO region VALUES (?, 'UGA', 2, ?, ST_GeomFromText('POLYGON((0 0,1 0,1 1,0 1,0 0))'), 't')",
                [f"D{i}", f"District {i}"],
            )
            for year in range(2014, 2026):
                value = 2.0 if i == 0 and year >= 2020 else 1.0 + i / 100
                con.execute(
                    "INSERT INTO region_indicator VALUES (?, 'ntl_mean', ?, ?, ?, 't', now()::TIMESTAMP)",
                    [f"D{i}", date(year, 1, 1), date(year, 12, 31), value],
                )
        con.execute(
            """INSERT INTO intervention (id, sector, source, source_id, organisation_id, country,
                                         location_precision, region_id, start_date, budget_usd)
               VALUES ('a', 'water', 'test', 'a', 'NGO-1', 'UGA', 'point', 'D0', DATE '2020-06-01', 5000)"""
        )
        contribution.compute(con, echo=lambda _: None)
        found = contribution.of_organisation(con, "NGO-1")
        assert contribution.of_organisation(con, "NOBODY") is None
    assert (found["districts"], found["measured"], found["improved"]) == (1, 1, 1)
    assert found["owned_improved"] == 1.0 and found["budget_usd"] == 5000
    assert (
        found["engagements"][0] | {"district": "District 0", "result": "improved", "share_method": "budget"}
        == (found["engagements"][0])
    )
