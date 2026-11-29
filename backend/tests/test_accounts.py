"""Accounts: signing in, the portfolio that quoting builds, trackers and the impact score."""

from fastapi.testclient import TestClient
from test_market import client  # noqa: F401  (the market with one NGO, signed in as "tester")

from waterpoint import accounts


def test_a_password_is_stored_as_a_hash_that_only_it_matches():
    stored = accounts.hash_password("correct horse")
    assert "correct horse" not in stored
    assert accounts.password_matches("correct horse", stored)
    assert not accounts.password_matches("wrong horse", stored)


def test_impact_score_is_the_improved_share_weighted_by_money_and_ignores_unmeasured_ngos():
    holdings = [
        {"amount_eur": 300, "impact": {"measured": 10, "improved": 5}},
        {"amount_eur": 100, "impact": {"measured": 4, "improved": 0}},
        {"amount_eur": 600, "impact": {"measured": 0, "improved": 0}},
    ]
    score = accounts.impact_score(holdings)
    assert score["score"] == 38  # (300 x 50 % + 100 x 0 %) / 400
    assert (score["improved"], score["measured"], score["measured_ngos"], score["ngos"]) == (5, 14, 2, 3)
    assert score["base_score"] == 20
    assert accounts.impact_score(holdings[2:])["score"] is None


def test_quoting_needs_an_account_and_puts_the_ngo_in_the_portfolio(client):  # noqa: F811
    anonymous = TestClient(client.app)
    assert anonymous.get("/account").json() == {"account": None}
    assert anonymous.post("/market/NGO-1/quotes", json={"rate_pct": 5}).status_code == 401

    assert client.get("/account").json()["portfolio"] == []
    client.post("/market/NGO-1/quotes", json={"rate_pct": 5})
    # a second quote corrects the first: one holding, one quote in the book
    book = client.post("/market/NGO-1/quotes", json={"rate_pct": 3}).json()
    assert book["n_quotes"] == 1 and book["quotes"][0]["rate_pct"] == 3
    mine = client.get("/account").json()
    assert [(h["id"], h["my_rate_pct"]) for h in mine["portfolio"]] == [("NGO-1", 3)]
    assert mine["mean_my_rate_pct"] == 3 and mine["impact"]["ngos"] == 1

    after = client.delete("/account/portfolio/NGO-1").json()
    assert after["portfolio"] == []
    assert client.get("/market/NGO-1/book").json()["n_quotes"] == 0


def test_trackers_remember_the_rate_they_started_at(client):  # noqa: F811
    start = client.get("/market/NGO-1/book").json()["market_rate_pct"]
    assert client.put("/account/trackers/GOV-1").status_code == 404  # not in the market
    tracked = client.put("/account/trackers/NGO-1").json()["trackers"]
    assert [(t["id"], t["rate_at_start_pct"]) for t in tracked] == [("NGO-1", start)]
    client.post("/market/NGO-1/quotes", json={"rate_pct": 1})
    tracker = client.get("/account").json()["trackers"][0]
    assert tracker["market_rate_pct"] < tracker["rate_at_start_pct"] == start
    assert client.delete("/account/trackers/NGO-1").json()["trackers"] == []


def test_sign_in_rules(client):  # noqa: F811
    other = TestClient(client.app)
    register = lambda name, password: other.post(
        "/account/register", json={"name": name, "password": password}
    )
    assert register("Tester", "long enough").status_code == 422  # taken, whatever the case
    assert register("ab", "long enough").status_code == 422
    assert register("someone", "short").status_code == 422
    assert other.post("/account/login", json={"name": "tester", "password": "wrong one"}).status_code == 401
    assert other.post("/account/login", json={"name": "TESTER", "password": "long enough"}).status_code == 200
    assert other.get("/account").json()["account"] == {"name": "tester"}
    other.post("/account/logout")
    assert other.get("/account").json() == {"account": None}
    assert client.get("/account").json()["account"] == {"name": "tester"}  # the other session is untouched


def test_positions_share_one_budget_and_cancelling_takes_the_quote_out(client):  # noqa: F811
    buy = lambda **position: client.post("/market/NGO-1/quotes", json=position)
    assert buy(rate_pct=5, amount_eur=1001, confidence=1).status_code == 422  # over the budget
    assert buy(rate_pct=5, amount_eur=100, confidence=0).status_code == 422
    light = buy(rate_pct=2, amount_eur=100, confidence=0.5).json()["market_rate_pct"]
    # the same quote with more money behind it pulls harder, and replaces the first
    heavy = buy(rate_pct=2, amount_eur=1000, confidence=1).json()
    assert heavy["market_rate_pct"] < light and heavy["n_quotes"] == 1
    mine = client.get("/account").json()
    assert (mine["invested_eur"], mine["budget_eur"]) == (1000, 1000)
    assert mine["portfolio"][0]["amount_eur"] == 1000 and mine["portfolio"][0]["confidence"] == 1

    assert client.delete("/account/portfolio/NGO-1").json()["invested_eur"] == 0
    book = client.get("/market/NGO-1/book").json()
    assert book["n_quotes"] == 0 and book["market_rate_pct"] == book["model_rate_pct"]


def test_deleting_an_account_erases_it_and_takes_its_quotes_out_of_the_market(client):  # noqa: F811
    client.post("/market/NGO-1/quotes", json={"rate_pct": 3})
    client.put("/account/trackers/NGO-1")
    assert client.delete("/account").json() == {"account": None}
    assert client.get("/account").json() == {"account": None}
    assert client.get("/market/NGO-1/book").json()["n_quotes"] == 0
    assert (
        client.post("/account/login", json={"name": "tester", "password": "long enough"}).status_code == 401
    )
    assert TestClient(client.app).delete("/account").status_code == 401  # nobody signed in
