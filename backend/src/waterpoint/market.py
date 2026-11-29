"""The market view: a loan rate for every NGO, first from data, then corrected by quotes.

Each NGO is treated as a borrower. The opening rate comes from what the database knows about
it (rate_from_score): a scorecard gives a rating, the rating a probability of default, and

    rate = risk-free rate + risk premium of the rating + probability of default x loss given default

Users then quote the rate at which they would lend. The market rate is a blend of our rate
and the median quote, with the quotes gaining weight as they come in (market_rate). A market
that quotes below our rate pulls it down: there is no floor.

What this is not: the scorecard uses activity records (track record, scale, funders,
countries), because we hold no accounts of these organisations. Nothing here knows an NGO's
income, debt or reserves. The numbers in ASSUMPTIONS and RATINGS are placeholders chosen to
give plausible rates, not benchmarks from data. And a quote is a statement, not money.
"""

from datetime import UTC, date, datetime
from itertools import pairwise
from math import log10

from waterpoint import contribution, impact
from waterpoint.funding import FinancialProfile, LoanTerms, as_dict, assess_repayment
from waterpoint.pipeline.iati import DATA_PUBLISHERS

# --- assumptions: change them here, nowhere else ------------------------------

ASSUMPTIONS = {
    "risk_free_pct": 4.5,  # placeholder for a US Treasury yield; not fetched
    "loss_given_default": 0.6,  # share of a loan lost when an NGO defaults; placeholder
    "model_weight": 5,  # our rate counts like this many quotes
    # a position weighs amount / this x confidence: this much money at full confidence is one quote
    "eur_per_quote": 100,
}
# rating -> (lowest score, probability of default per year, risk premium in percentage points).
# Placeholders, to be replaced by default rates of comparable lenders. The score limits are
# set so that the rated NGOs spread over the five ratings; most have a thin record and no
# measured district, and sit in D and E. Between two limits the numbers move evenly
# (rating_of), so they hold exactly only at the lowest score of each rating.
RATINGS = [
    ("A", 40, 0.01, 1.0),
    ("B", 30, 0.025, 2.0),
    ("C", 22, 0.05, 3.5),
    ("D", 15, 0.10, 5.5),
    ("E", 0, 0.20, 8.0),
]
BEST = ("", 100, 0.005, 0.5)  # what a perfect score would get: the end of the scale above rating A
MIN_ACTIVITIES = 1  # every NGO with a record can be quoted; with few records it starts at the lowest rating
FIRST_PLAUSIBLE_YEAR = 1980  # water point registries carry install years such as 1924
MAX_QUOTE_PCT = 100.0
IMPACT_PRIOR = 10  # districts at the chance rate added to every NGO's count (see improved_share)
# Share of districts improved at which the impact factor gives no points and all of them. The
# chance rate of 0.2 lies a third of the way.
IMPACT_RANGE = (0.1, 0.4)
IMPACT_POINTS = 40  # of the 100 points of the score


# --- rate estimation ----------------------------------------------------------


def _scale(value: float, low: float, high: float) -> float:
    """Where `value` lies between `low` and `high`, from 0 to 1."""
    return min(1.0, max(0.0, (value - low) / (high - low)))


def improved_share(improved: int, measured: int) -> float:
    """The share of an NGO's measured districts that improved, pulled towards the chance rate
    while it has few of them: it counts as if IMPACT_PRIOR more districts had done as chance
    would. An NGO without a measured district sits exactly at the chance rate."""
    return (improved + IMPACT_PRIOR * contribution.BASE_RATE) / (measured + IMPACT_PRIOR)


def scorecard(features: dict, today: date | None = None) -> list[dict]:
    """The factors of the score, each with what was measured and its points.

    The largest is a result, not a record:
      impact         the share of its measured places (districts, and sites with a clear result)
                     that improved (contribution.py),
                     IMPACT_POINTS of the 100. An NGO without a measured district is read
                     as the chance rate, a third of those points: neither proven nor ruled out
    The rest are proxies read from activity records, not from accounts:
      track record   years between the first and the latest activity
      scale          activities, sites and water points on record
      funders        different funders named on those activities (fewer = more dependent)
      spread         countries worked in
      still active   whether an activity started in the last three years
      budget         reported budget of the activities, where reported
    """
    year = (today or date.today()).year
    first, last = features.get("first_year"), features.get("last_year")
    years = (last - first + 1) if first and last else 0
    budget = features.get("budget_usd") or 0
    measured, improved = features.get("measured") or 0, features.get("improved") or 0
    factors = [
        ("Places improved", f"{improved} of {measured}" if measured else "none measured", IMPACT_POINTS,
         _scale(improved_share(improved, measured), *IMPACT_RANGE)),
        ("Track record", f"{years} years", 15, _scale(years, 0, 15)),
        ("Activities and sites on record", str(features["activities"]), 12, _scale(log10(features["activities"]), 0.5, 2.5)),
        ("Funders", str(features["funders"]), 12, _scale(features["funders"], 0, 8)),
        ("Countries", str(features["countries"]), 6, _scale(features["countries"], 1, 6)),
        ("Active recently", "yes" if last and last >= year - 3 else "no", 9, 1.0 if last and last >= year - 3 else 0.0),
        ("Reported budget", f"${budget:,.0f}" if budget else "none reported", 6,
         _scale(log10(budget), 5, 8) if budget > 0 else 0.0),
    ]  # fmt: skip
    return [
        {"factor": name, "value": value, "points": round(share * most, 1), "max_points": most}
        for name, value, most, share in factors
    ]


def rating_of(score: float) -> tuple[str, float, float]:
    """(rating, probability of default, risk premium) for a score from 0 to 100.

    The rating is the step the score has reached. The two numbers do not jump at a step: at
    the lowest score of a rating they are the rating's own, and from there they move evenly
    towards those of the next better one (above the best rating, towards BEST at 100). So
    every point of score lowers the rate a little, and two NGOs of one rating differ.
    """
    steps = [BEST, *RATINGS]  # best first
    for (_, above, pd_above, premium_above), (name, floor, pd, premium) in pairwise(steps):
        if score >= floor:
            share = (score - floor) / (above - floor)
            return name, pd + share * (pd_above - pd), premium + share * (premium_above - premium)
    raise ValueError(f"score {score} is below every rating")


def rate_from_score(score: float) -> dict:
    """The loan rate built up from the score, with every term."""
    rating, pd, premium = rating_of(score)
    expected_loss = 100 * pd * ASSUMPTIONS["loss_given_default"]
    return {
        "score": round(score, 1),
        "rating": rating,
        "probability_of_default": round(pd, 4),
        "risk_free_pct": ASSUMPTIONS["risk_free_pct"],
        "risk_premium_pct": round(premium, 2),
        "expected_loss_pct": round(expected_loss, 2),
        "rate_pct": round(ASSUMPTIONS["risk_free_pct"] + premium + expected_loss, 2),
    }


def model_rate(features: dict, today: date | None = None) -> dict:
    """Scorecard and rate for one NGO."""
    factors = scorecard(features, today)
    return {**rate_from_score(sum(f["points"] for f in factors)), "factors": factors}


# --- order book ---------------------------------------------------------------


def weighted_median(values: list[float], weights: list[float]) -> float:
    """The value at which half of the weight lies on either side; the mean of the two
    neighbours when the half falls exactly between them, as in an ordinary median."""
    pairs = sorted(zip(values, weights, strict=True))
    half, below = sum(weights) / 2, 0.0
    for i, (value, weight) in enumerate(pairs):
        below += weight
        if below > half:
            return value
        if below == half:
            return (value + pairs[i + 1][0]) / 2
    return pairs[-1][0]


def quote_weight(amount_eur: float | None, confidence: float | None) -> float:
    """How much a quote counts: the money behind it times how sure its account is. A quote
    from before there were positions counts as one."""
    if amount_eur is None or confidence is None:
        return 1.0
    return amount_eur / ASSUMPTIONS["eur_per_quote"] * confidence


def market_rate(model_pct: float, quotes: list[float], weights: list[float] | None = None) -> dict:
    """Our rate corrected by the quotes.

    The market's view is the median quote (one extreme quote cannot move it), each quote
    counted with its weight (see quote_weight; all equal when none are given). Our rate
    counts like `model_weight` quotes, so a few quotes shift the rate a little and many
    replace it. The implied probability of default is the one that would justify the
    market rate for the same rating premium; it cannot be below zero.
    """
    weight = ASSUMPTIONS["model_weight"]
    if not quotes:
        return {
            "rate_pct": model_pct,
            "n_quotes": 0,
            "median_quote_pct": None,
            "low_pct": None,
            "high_pct": None,
        }
    weights = weights or [1.0] * len(quotes)
    mid = weighted_median(quotes, weights)
    blended = (weight * model_pct + sum(weights) * mid) / (weight + sum(weights))
    return {
        "rate_pct": round(blended, 2),
        "n_quotes": len(quotes),
        "median_quote_pct": round(mid, 2),
        "low_pct": min(quotes),
        "high_pct": max(quotes),
    }


def implied_default_probability(rate_pct: float, risk_premium_pct: float) -> float:
    """The probability of default that makes `rate_pct` the fair rate, floored at zero."""
    spread = rate_pct - ASSUMPTIONS["risk_free_pct"] - risk_premium_pct
    return max(0.0, spread / 100 / ASSUMPTIONS["loss_given_default"])


# --- database -----------------------------------------------------------------


def _features(con) -> dict[str, dict]:
    """Organisation id -> what the scorecard needs, for every NGO with enough records.

    An NGO's records are the aid activities it implemented, its water points and registry
    sites, and its entries in the cleaned NGO activity dataset. Funders and budgets are only
    known for the aid activities, so an NGO known from water points alone scores nothing there.
    """

    def build():
        rows = con.execute(
            f"""WITH implemented AS (  -- aid activities an NGO implemented
                    SELECT io.organisation_id, io.source, io.source_id
                    FROM intervention_org io JOIN organisation o ON o.id = io.organisation_id
                    WHERE io.role = 'implementing' AND o.org_type = 'ngo'
                ),
                records AS (
                    -- aid activities: one row each, although an activity has a row per sector and place
                    SELECT m.organisation_id, 'iati:' || m.source_id AS key, min(i.start_date) AS started,
                           sum(i.budget_usd) AS budget, list(DISTINCT i.country) AS countries
                    FROM implemented m JOIN intervention i ON i.source = m.source AND i.source_id = m.source_id
                    GROUP BY ALL
                    UNION ALL  -- water points and registry sites
                    SELECT i.organisation_id, i.source || ':' || i.source_id, i.start_date, NULL, [i.country]
                    FROM intervention i JOIN organisation o ON o.id = i.organisation_id
                    WHERE i.source <> 'iati' AND o.org_type = 'ngo'
                    UNION ALL  -- the cleaned NGO activity dataset; its aid activities share the key above
                    SELECT organisation_id, CASE WHEN source = 'iati' THEN 'iati:' || activity_id ELSE map_key END,
                           min(start_date), NULL, list(DISTINCT country)
                    FROM ngo_activity WHERE org_type ILIKE '%NGO%' AND organisation_id IS NOT NULL
                    GROUP BY ALL
                ),
                per_record AS (  -- an aid activity can be in two of the three parts
                    SELECT organisation_id, key, min(started) AS started, max(budget) AS budget,
                           flatten(list(countries)) AS countries
                    FROM records GROUP BY ALL
                ),
                funders AS (
                    SELECT m.organisation_id, count(DISTINCT f.organisation_id) AS n
                    FROM implemented m JOIN intervention_org f
                      ON f.source = m.source AND f.source_id = m.source_id AND f.role = 'funding'
                    WHERE f.organisation_id <> m.organisation_id GROUP BY 1
                ),
                names AS (
                    SELECT organisation_id, any_value(org_name) AS name FROM ngo_activity GROUP BY 1
                )
                SELECT a.organisation_id, coalesce(any_value(o.name), any_value(n.name)), count(*),
                       min(year(a.started)) FILTER (WHERE year(a.started) BETWEEN {FIRST_PLAUSIBLE_YEAR} AND year(current_date)),
                       max(year(a.started)) FILTER (WHERE year(a.started) BETWEEN {FIRST_PLAUSIBLE_YEAR} AND year(current_date)),
                       sum(a.budget),
                       len(list_filter(list_distinct(flatten(list(a.countries))), lambda c: c IS NOT NULL)),
                       coalesce(any_value(f.n), 0)
                FROM per_record a
                LEFT JOIN organisation o ON o.id = a.organisation_id
                LEFT JOIN names n ON n.organisation_id = a.organisation_id
                LEFT JOIN funders f ON f.organisation_id = a.organisation_id
                GROUP BY a.organisation_id HAVING count(*) >= {MIN_ACTIVITIES}"""
        ).fetchall()
        keys = ("name", "activities", "first_year", "last_year", "budget_usd", "countries", "funders")
        districts = {
            org: {"measured": measured, "improved": improved}
            for org, measured, improved in con.execute(
                f"SELECT organisation_id, {contribution.PLACES} FROM ngo_contribution"
            ).fetchall()
        }
        return {
            r[0]: dict(zip(keys, r[1:], strict=True)) | districts.get(r[0], {"measured": 0, "improved": 0})
            for r in rows
            if r[0] not in DATA_PUBLISHERS and r[1]
        }

    return impact._cached("market-features", build)


# The quotes that count: of an account only its latest for an NGO, so that quoting again
# corrects a quote instead of adding weight. Quotes from before accounts all count.
COUNTED_QUOTES = """SELECT organisation_id, rate_pct, created_at, account_id, amount_eur, confidence FROM quote
    QUALIFY account_id IS NULL
         OR row_number() OVER (PARTITION BY organisation_id, account_id ORDER BY created_at DESC) = 1"""


Quote = tuple[float, float]  # rate in per cent, weight


def _quotes(con) -> dict[str, list[Quote]]:
    out: dict[str, list[Quote]] = {}
    for org, rate, amount, confidence in con.execute(
        f"SELECT organisation_id, rate_pct, amount_eur, confidence FROM ({COUNTED_QUOTES}) ORDER BY created_at"
    ).fetchall():
        out.setdefault(org, []).append((rate, quote_weight(amount, confidence)))
    return out


def _entry(org_id: str, features: dict, quotes: list[Quote]) -> dict:
    model = model_rate(features)
    market = market_rate(model["rate_pct"], [rate for rate, _ in quotes], [weight for _, weight in quotes])
    implied = implied_default_probability(market["rate_pct"], model["risk_premium_pct"])
    return {
        "id": org_id,
        "name": features["name"],
        "rating": model["rating"],
        "model_rate_pct": model["rate_pct"],
        "market_rate_pct": market["rate_pct"],
        "n_quotes": market["n_quotes"],
        "score": model["score"],
        "activities": features["activities"],
        "districts_measured": features.get("measured") or 0,
        "districts_improved": features.get("improved") or 0,
        "model": model,
        "market": {**market, "implied_default_probability": round(implied, 4)},
    }


def _row(org_id: str, features: dict, quotes: list[Quote]) -> dict:
    """An NGO as one line of a list: name, rating and the two rates."""
    return {k: v for k, v in _entry(org_id, features, quotes).items() if k not in ("model", "market")}


def entries(con, org_ids: list[str]) -> list[dict]:
    """The list lines of these NGOs, in the order given; ids that are not rated are left out."""
    features, quotes = _features(con), _quotes(con)
    return [_row(i, features[i], quotes.get(i, [])) for i in dict.fromkeys(org_ids) if i in features]


# The orders the market list can be in: name -> what comes first. Ties go to the lower market
# rate, then the name.
SORTS = {
    "rate": lambda r: (r["market_rate_pct"], -r["n_quotes"]),  # lowest market rate
    "rating": lambda r: -r["score"],  # best score, so the order also holds within a rating
    "activity": lambda r: -r["activities"],
    "quotes": lambda r: -r["n_quotes"],
    # most improved districts for its size: the share as the scorecard reads it
    "impact": lambda r: -improved_share(r["districts_improved"], r["districts_measured"]),
    "name": lambda r: r["name"].lower(),
}


def listing(con, q: str = "", sort: str = "rate") -> list[dict]:
    """Every rated NGO with its two rates, in one of the SORTS. The default puts the lowest
    market rate first: the borrowers that our data and the quotes together trust most."""
    quotes = _quotes(con)
    needle = q.strip().lower()
    rows = [
        _row(org_id, f, quotes.get(org_id, []))
        for org_id, f in _features(con).items()
        if needle in f["name"].lower()
    ]
    rows.sort(key=lambda r: (SORTS[sort](r), r["market_rate_pct"], r["name"].lower()))
    return rows


def book(con, org_id: str) -> dict | None:
    """One NGO's page: what we know, how our rate is built, and the quotes so far."""
    features = _features(con).get(org_id)
    if features is None:
        return None
    quotes = con.execute(
        f"""SELECT rate_pct, created_at, amount_eur, confidence FROM ({COUNTED_QUOTES})
            WHERE organisation_id = ? ORDER BY created_at DESC""",
        [org_id],
    ).fetchall()
    entry = _entry(org_id, features, [(rate, quote_weight(amount, sure)) for rate, _, amount, sure in quotes])
    return {
        **entry,
        "features": features,
        "quotes": [
            {
                "rate_pct": rate,
                "at": at.isoformat(timespec="seconds"),
                "amount_eur": amount,
                "confidence": sure,
            }
            for rate, at, amount, sure in quotes
        ],
        "assumptions": ASSUMPTIONS,
    }


def add_quote(
    con, org_id: str, rate_pct: float, account_id: str | None = None,
    amount_eur: float | None = None, confidence: float | None = None,
) -> None:  # fmt: skip
    """Record that this account would lend `amount_eur` to this NGO at `rate_pct`, and how
    sure it is (0 to 1). It replaces the account's earlier quote for the NGO."""
    if org_id not in _features(con):
        raise KeyError(org_id)
    if not 0 <= rate_pct <= MAX_QUOTE_PCT:
        raise ValueError(f"a quote is a yearly rate between 0 and {MAX_QUOTE_PCT:g} per cent")
    if account_id is not None:
        con.execute("DELETE FROM quote WHERE account_id = ? AND organisation_id = ?", [account_id, org_id])
    con.execute(
        "INSERT INTO quote (organisation_id, rate_pct, created_at, account_id, amount_eur, confidence)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [org_id, rate_pct, datetime.now(UTC).replace(tzinfo=None), account_id, amount_eur, confidence],
    )


# --- repayment check ----------------------------------------------------------


def yearly_default_rate(repaid_share: float, years: int) -> float:
    """The yearly default rate that gives `repaid_share` of loans repaid on time over
    `years`: a stress test counts a loan as failed if any year falls short, so its result
    covers the whole term, while the rate formula needs a rate per year."""
    return 1 - max(0.0, min(1.0, repaid_share)) ** (1 / years)


def repayment_check(con, org_id: str, finances: dict, loan_amount: float, years: int) -> dict | None:
    """Can this NGO carry a loan at its market rate, given the finances someone entered?

    Runs the stress test of waterpoint/funding (10,000 scenarios of income swings, late
    funding and cost shocks) and turns the share of scenarios that fail into a yearly default
    rate and the loan rate that would go with it. Nothing is stored, and the finances are
    whatever the user typed: we hold no accounts. The result is a scenario rate under stated
    assumptions, not a validated probability of default.
    """
    found = book(con, org_id)
    if found is None:
        return None
    profile = FinancialProfile(
        annual_income=finances.get("annual_income"),
        operating_costs=finances.get("operating_costs"),
        available_cash=finances.get("available_cash"),
        existing_debt_service=finances.get("existing_debt_service"),
        data_origin="unverified",
    )
    terms = LoanTerms(amount=loan_amount, annual_rate=found["market_rate_pct"] / 100, years=years)
    result = as_dict(assess_repayment(profile, terms))
    out = {
        "status": result["status"],
        "loan_rate_pct": found["market_rate_pct"],
        "missing_information": result["missing_information"],
        "cash_flow_for_debt": result["cfads"],
        "dscr_min": result["dscr_min"],
        "max_affordable_loan": result["max_affordable_loan_deterministic"],
        "repaid_share": result["scenario_repayment_rate"],
        "repaid_share_range": result["scenario_rate_range"],
        "risk_category": result["risk_category"],
        "risk_factors": result["risk_factors"],
        "scenarios": result["simulation"].get("n_sims"),
        "yearly_default_rate": None,
        "rate_at_that_risk_pct": None,
    }
    if result["scenario_repayment_rate"] is not None:
        pd = yearly_default_rate(result["scenario_repayment_rate"], years)
        model = found["model"]
        out["yearly_default_rate"] = round(pd, 4)
        out["rate_at_that_risk_pct"] = round(
            model["risk_free_pct"] + model["risk_premium_pct"] + 100 * pd * ASSUMPTIONS["loss_given_default"],
            2,
        )
    return out
