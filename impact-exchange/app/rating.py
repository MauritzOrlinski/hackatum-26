"""NGO rating: how likely is the NGO still around in three years?

We price a donation like a loan, with one twist. The question is not whether the
money comes back, but whether the NGO is still there afterwards to keep the impact
going, and how much social return (SROI) each euro buys.

The main signal is co-funding. Other companies, foundations and public funders that
back the same NGO have done their own due diligence, and an NGO with several funders
survives losing one of them. A scorecard turns that into a grade, and the grade into
a 3-year probability that the NGO closes or stops working (like a bank's master scale):

    score = 40
          + 10 per independent co-funder (at most 4)
          + 30 x the share of the NGO's yearly budget those co-funders cover (at most 100%)
          - 10 if a single co-funder provides more than 60% of that money
          + 2 per year since the NGO was founded (at most 20)

The weights and the probabilities on the master scale are our assumptions. They
should be calibrated with real closure data, e.g. from charity registers.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional

# (minimum score, grade, assumed probability that the NGO is gone within 3 years)
MASTER_SCALE = [
    (110, "AAA", 0.01),
    (100, "AA", 0.02),
    (90, "A", 0.03),
    (80, "BBB", 0.05),
    (70, "BB", 0.09),
    (60, "B", 0.15),
    (float("-inf"), "CCC", 0.25),
]

# One impact point is worth this much social value. Only used to express returns as an
# SROI ratio (euros of social value per euro donated); rankings do not depend on it.
VALUE_PER_POINT_EUR = 50.0

MAX_FUNDERS = 4
DOMINANT_SHARE = 0.60
MAX_TRACK_RECORD = 20


@dataclass(frozen=True)
class Funder:
    name: str
    kind: str            # company | foundation | public
    annual_eur: float
    since: Optional[int] = None


def rate(funders: Iterable[Funder], annual_budget_eur: Optional[float], founded: Optional[int], year: int) -> dict:
    """Score, grade and 3-year risk for one NGO, with the reasons behind the score."""
    funders = [f for f in funders if f.annual_eur > 0]
    total = sum(f.annual_eur for f in funders)
    coverage = min(total / annual_budget_eur, 1.0) if annual_budget_eur else 0.0
    top_share = max(f.annual_eur for f in funders) / total if total else 0.0
    years = max(0, year - founded) if founded else 0

    factors: List[tuple] = [("Starting score", 40)]
    n = len(funders)
    factors.append((f"{n} co-funder{'' if n == 1 else 's'}" if n else "No co-funders yet", 10 * min(n, MAX_FUNDERS)))
    factors.append((f"They cover {coverage:.0%} of the yearly budget", round(30 * coverage, 1)))
    if n and top_share > DOMINANT_SHARE:
        factors.append((f"One funder gives {top_share:.0%} of that money", -10))
    factors.append((f"{years} year{'' if years == 1 else 's'} of track record" if years else "No track record yet",
                    min(2 * years, MAX_TRACK_RECORD)))

    score = round(sum(points for _, points in factors), 1)
    grade, pd = next((g, p) for floor, g, p in MASTER_SCALE if score >= floor)
    return {
        "score": score, "grade": grade, "pd": pd,
        "cofunders": n, "coverage": round(coverage, 4), "top_share": round(top_share, 4), "years": years,
        "factors": [{"label": label, "points": points} for label, points in factors],
    }


def sroi(score_per_unit: Optional[float], unit_price_eur: Optional[float]) -> Optional[float]:
    """Social value per euro donated, if the NGO delivers."""
    if not score_per_unit or not unit_price_eur:
        return None
    return score_per_unit / unit_price_eur * VALUE_PER_POINT_EUR


def expected_sroi(value: Optional[float], pd: float) -> Optional[float]:
    """SROI weighted by the chance that the NGO is still there."""
    return None if value is None else value * (1.0 - pd)


def risk_surcharge(pd: float) -> float:
    """How much more a point of impact costs once the NGO's risk is priced in (like a credit spread)."""
    return pd / (1.0 - pd)
