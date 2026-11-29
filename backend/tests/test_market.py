"""The market view: rate estimation and the order book."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from waterpoint import config, market
from waterpoint.db import core as db

STRONG = {"name": "Big NGO", "activities": 400, "first_year": 2005, "last_year": 2025,
          "budget_usd": 2e8, "countries": 9, "funders": 12}  # fmt: skip
WEAK = {"name": "New NGO", "activities": 3, "first_year": 2018, "last_year": 2019,
        "budget_usd": None, "countries": 1, "funders": 0}  # fmt: skip
TODAY = date(2026, 11, 28)


def test_scorecard_gives_full_points_to_a_long_broad_record_with_impact_and_few_to_a_thin_one():
    proven = market.model_rate(STRONG | {"measured": 40, "improved": 20}, TODAY)
    strong = market.model_rate(STRONG, TODAY)
    weak = market.model_rate(WEAK, TODAY)
    assert proven["score"] == 100 and proven["rating"] == "A"
    # without a measured district the impact factor reads as chance: a third of its 40 points
    assert strong["score"] == pytest.approx(60 + 40 / 3, abs=0.1)
    assert weak["rating"] == "D" and weak["score"] < 20
    assert {f["factor"]: f["points"] for f in weak["factors"]}["Active recently"] == 0  # last start 2019


def test_improved_districts_are_the_largest_factor_and_few_districts_say_little():
    points = lambda **districts: market.scorecard(WEAK | districts, TODAY)[0]["points"]
    chance = pytest.approx(40 / 3, abs=0.1)
    assert points() == chance and points(measured=40, improved=8) == chance
    assert points(measured=40, improved=20) == 40 and points(measured=40, improved=0) == 0
    # one lucky district is pulled towards the chance rate
    assert 14 < points(measured=1, improved=1) < 25
    rate = lambda improved: market.model_rate(STRONG | {"measured": 40, "improved": improved}, TODAY)["rate_pct"]
    assert rate(20) < rate(8) < rate(0)


def test_rate_is_risk_free_plus_premium_plus_expected_loss_and_falls_with_every_point():
    a = market.rate_from_score(40)  # the lowest score of rating A
    # 1 % default, 60 % of the loan lost -> 0.6 points of expected loss
    assert (a["rating"], a["risk_free_pct"], a["risk_premium_pct"], a["expected_loss_pct"]) == ("A", 4.5, 1.0, 0.6)
    assert a["rate_pct"] == pytest.approx(6.1)
    best = market.rate_from_score(100)
    assert best["rate_pct"] == pytest.approx(4.5 + 0.5 + 0.3) and best["rating"] == "A"
    # no jump at a rating limit, and no two scores with the same rate
    assert market.rate_from_score(39.9)["rating"] == "B"
    assert market.rate_from_score(39.9)["rate_pct"] == pytest.approx(6.1, abs=0.05)
    rates = [market.rate_from_score(score)["rate_pct"] for score in range(0, 101, 5)]
    assert rates == sorted(rates, reverse=True) and len(set(rates)) == len(rates)
    assert rates[0] == pytest.approx(4.5 + 8.0 + 12.0)  # rating E at its lowest


def test_quotes_pull_the_rate_towards_their_median_and_may_go_below_ours():
    assert market.market_rate(10.0, [])["rate_pct"] == 10.0
    one = market.market_rate(10.0, [4.0])
    assert one["rate_pct"] == pytest.approx(9.0)  # ours counts like five quotes
    many = market.market_rate(10.0, [4.0] * 45)
    assert many["rate_pct"] == pytest.approx(4.6) and many["rate_pct"] < 10.0  # no floor at our rate
    wild = market.market_rate(10.0, [4.0, 4.0, 4.0, 4.0, 90.0])
    assert wild["median_quote_pct"] == 4.0 and wild["high_pct"] == 90.0  # one wild quote moves nothing


def test_a_quote_counts_by_the_money_and_confidence_behind_it():
    assert market.quote_weight(None, None) == 1  # from before positions
    assert market.quote_weight(100, 1.0) == 1 and market.quote_weight(500, 0.5) == 2.5
    assert market.weighted_median([4.0, 8.0], [1, 1]) == 6.0
    assert market.weighted_median([4.0, 8.0], [1, 3]) == 8.0
    heavy = market.market_rate(10.0, [4.0, 8.0], [5, 1])  # the heavy quote is the market's view
    assert heavy["median_quote_pct"] == 4.0 and heavy["rate_pct"] == pytest.approx((5 * 10 + 6 * 4) / 11, abs=0.01)


def test_implied_default_probability_follows_the_rate_and_is_never_negative():
    assert market.implied_default_probability(6.1, 1.0) == pytest.approx(0.01)
    assert market.implied_default_probability(5.0, 1.0) == 0.0


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.duckdb")
    db.init_db()
    with db.connect() as con:
        con.execute("INSERT INTO organisation VALUES ('NGO-1', 'Well Builders', 'ngo', '21', 'test')")
        con.execute("INSERT INTO organisation VALUES ('GOV-1', 'A Ministry', 'government', '10', 'test')")
        con.execute("INSERT INTO organisation VALUES ('DONOR', 'A Donor', 'government', '10', 'test')")
        for i, year in enumerate((2015, 2019, 2024)):
            for org in ("NGO-1", "GOV-1"):
                con.execute(
                    """INSERT INTO intervention (id, sector, source, source_id, organisation_id, country,
                                                 location_precision, start_date, budget_usd)
                       VALUES (?, 'water', 'iati', ?, ?, 'UGA', 'country', ?, 100000)""",
                    [f"{org}-{i}", f"{org}-{i}", org, date(year, 1, 1)],
                )
                con.execute(
                    "INSERT INTO intervention_org VALUES ('iati', ?, ?, 'implementing')", [f"{org}-{i}", org]
                )
                con.execute(
                    "INSERT INTO intervention_org VALUES ('iati', ?, 'DONOR', 'funding')", [f"{org}-{i}"]
                )
    from waterpoint.api.main import app

    with TestClient(app) as c:
        # quoting needs an account; the client keeps its session cookie
        assert c.post("/account/register", json={"name": "tester", "password": "long enough"}).status_code == 200
        yield c


def test_market_lists_only_ngos_and_a_quote_moves_the_market_rate(client):
    listing = client.get("/market").json()
    assert [n["id"] for n in listing["ngos"]] == ["NGO-1"]  # the ministry is not an NGO
    before = client.get("/market/NGO-1/book").json()
    assert before["features"] == {"name": "Well Builders", "activities": 3, "first_year": 2015,
                                  "last_year": 2024, "budget_usd": 300000.0, "countries": 1, "funders": 1,
                                  "measured": 0, "improved": 0}  # fmt: skip
    assert before["n_quotes"] == 0 and before["market_rate_pct"] == before["model_rate_pct"]

    after = client.post("/market/NGO-1/quotes", json={"rate_pct": 2.0}).json()
    assert after["n_quotes"] == 1 and after["market_rate_pct"] < before["model_rate_pct"]
    assert after["quotes"][0]["rate_pct"] == 2.0
    assert client.get("/market").json()["ngos"][0]["market_rate_pct"] == after["market_rate_pct"]


def test_market_rejects_impossible_quotes_and_unknown_ngos(client):
    assert client.post("/market/NGO-1/quotes", json={"rate_pct": -1}).status_code == 422
    assert client.post("/market/NGO-1/quotes", json={"rate_pct": 500}).status_code == 422
    assert client.post("/market/GOV-1/quotes", json={"rate_pct": 5}).status_code == 404
    assert client.get("/market/NOBODY/book").status_code == 404


def test_yearly_default_rate_spreads_the_term_result_over_the_years():
    assert market.yearly_default_rate(1.0, 5) == 0
    assert market.yearly_default_rate(0.81, 2) == pytest.approx(0.1)  # 0.9 x 0.9 = 0.81
    assert market.yearly_default_rate(0.0, 3) == 1


def test_repayment_check_needs_finances_and_reports_what_is_missing(client):
    loan = {"loan_amount": 100_000, "years": 4}
    empty = client.post("/market/NGO-1/repayment", json=loan).json()
    assert empty["status"] == "insufficient_financial_data" and empty["yearly_default_rate"] is None
    assert len(empty["missing_information"]) == 3

    strong = {"annual_income": 2_000_000, "operating_costs": 1_200_000, "available_cash": 500_000,
              "existing_debt_service": 0}  # fmt: skip
    safe = client.post("/market/NGO-1/repayment", json=loan | strong).json()
    assert safe["status"] == "assessed" and safe["dscr_min"] > 5 and safe["repaid_share"] > 0.95

    stretched = client.post(
        "/market/NGO-1/repayment", json={"loan_amount": 3_000_000, "years": 4} | strong
    ).json()
    assert stretched["repaid_share"] < safe["repaid_share"]
    assert stretched["yearly_default_rate"] > safe["yearly_default_rate"]
    assert stretched["rate_at_that_risk_pct"] > safe["rate_at_that_risk_pct"]
    assert stretched["max_affordable_loan"] < 3_000_000

    assert client.post("/market/NOBODY/repayment", json=loan).status_code == 404
    assert client.post("/market/NGO-1/repayment", json={"loan_amount": -5, "years": 4}).status_code == 422


def test_an_ngo_known_only_from_water_points_can_be_quoted_too(client):
    with db.connect() as con:
        con.execute("INSERT INTO organisation VALUES ('name:well ngo', 'Well NGO', 'ngo', NULL, 'wpdx')")
        for i, year in enumerate((1924, 2012, 2019)):  # 1924 is one of the registry's impossible years
            con.execute(
                """INSERT INTO intervention (id, sector, source, source_id, organisation_id, country, lat, lon,
                                             location_precision, start_date)
                   VALUES (?, 'water', 'wpdx', ?, 'name:well ngo', 'UGA', 1.0, 33.0, 'point', ?)""",
                [f"w{i}", f"w{i}", date(year, 7, 1)],
            )
    book = client.get("/market/name:well ngo/book").json()
    assert book["features"] == {"name": "Well NGO", "activities": 3, "first_year": 2012, "last_year": 2019,
                                "budget_usd": None, "countries": 1, "funders": 0, "measured": 0, "improved": 0}  # fmt: skip
    assert client.post("/market/name:well ngo/quotes", json={"rate_pct": 9}).json()["n_quotes"] == 1


def test_market_can_be_sorted(client):
    with db.connect() as con:
        con.execute("INSERT INTO organisation VALUES ('NGO-2', 'A Small One', 'ngo', '21', 'test')")
        con.execute(
            """INSERT INTO intervention (id, sector, source, source_id, organisation_id, country,
                                         location_precision, start_date)
               VALUES ('s', 'water', 'iati', 's', 'NGO-2', 'UGA', 'country', DATE '2024-01-01')"""
        )
        con.execute("INSERT INTO intervention_org VALUES ('iati', 's', 'NGO-2', 'implementing')")
    ids = lambda sort: [n["id"] for n in client.get(f"/market?sort={sort}").json()["ngos"]]
    assert ids("activity") == ids("rating") == ids("rate") == ["NGO-1", "NGO-2"]
    assert ids("name") == ["NGO-2", "NGO-1"]
    client.post("/market/NGO-2/quotes", json={"rate_pct": 30})
    assert ids("quotes") == ["NGO-2", "NGO-1"]
    assert client.get("/market?sort=luck").status_code == 422
