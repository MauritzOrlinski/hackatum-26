"""Matching engine for the donation order book.

Vocabulary
----------
Ask   An NGO funding tranche: "we deliver one `unit` (a library, a borehole,
      a household connection) for `unit_price`, and still need `remaining`".
      A project can post several tranches at rising prices, because the
      marginal cost of impact usually rises with scale.
Bid   A donor order. Either *direct* ("fund this project") or *category*
      ("fund the best-value projects in Water"), optionally with a limit.
      A category bid can also ask for evidence: only projects whose impact
      is measured (or at least reported by the NGO) qualify. It can be limited
      to one approach: direct help (boreholes, bed nets) or systems change
      (advocacy, policy, research).
Fill  Money moving from one bid to one ask.

Rules
-----
* Money is integer cents, so every fill is exact.
* Asks are ranked by their *impact price*: cents per impact point
  (unit price / impact score per unit). Cheapest impact first, then arrival
  order. Inside one project this is the same as ranking by unit price.
* A fill always executes at the ask's unit price. The NGO receives exactly
  the cost it stated; a donor with a generous limit simply buys more impact.
* When a new ask is listed, resting bids are filled in this order: direct
  bids for that project (the donor chose it), then unlimited bids, then the
  highest limit, then arrival order.

The engine is pure: it takes plain objects, mutates their `remaining`
fields and returns fills. Persistence lives in `service.py`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional

DIRECT = "direct"
CATEGORY = "category"

_EPS = 1e-9


@dataclass
class Ask:
    id: int
    project_id: int
    category: str
    unit_price: int        # cents per unit
    impact_price: float    # cents per impact point
    remaining: int         # cents still needed
    seq: int               # arrival order (time priority)
    evidence: int = 0      # 0 estimate, 1 reported by the NGO, 2 measured
    approach: str = "direct"  # "direct" help or "systems" change


@dataclass
class Bid:
    id: int
    kind: str              # DIRECT or CATEGORY
    remaining: int         # cents still to place
    seq: int
    project_id: Optional[int] = None
    category: Optional[str] = None
    max_unit_price: Optional[int] = None      # direct bids: cents per unit
    max_impact_price: Optional[float] = None  # category bids: cents per impact point
    min_evidence: Optional[int] = None        # category bids: least evidence accepted
    approach: Optional[str] = None            # category bids: only this approach (None = any)


@dataclass(frozen=True)
class Fill:
    bid_id: int
    ask_id: int
    project_id: int
    amount: int            # cents
    unit_price: int        # cents per unit

    @property
    def units(self) -> float:
        return self.amount / self.unit_price


def accepts(bid: Bid, ask: Ask) -> bool:
    """Can this bid trade with this ask?"""
    if bid.remaining <= 0 or ask.remaining <= 0:
        return False
    if bid.kind == DIRECT:
        if ask.project_id != bid.project_id:
            return False
        return bid.max_unit_price is None or ask.unit_price <= bid.max_unit_price
    if ask.category != bid.category:
        return False
    if bid.min_evidence is not None and ask.evidence < bid.min_evidence:
        return False
    if bid.approach is not None and ask.approach != bid.approach:
        return False
    return bid.max_impact_price is None or ask.impact_price <= bid.max_impact_price + _EPS


def ask_rank(ask: Ask):
    return (ask.impact_price, ask.unit_price, ask.seq)


def bid_rank(bid: Bid):
    limit = bid.max_unit_price if bid.kind == DIRECT else bid.max_impact_price
    return (
        0 if bid.kind == DIRECT else 1,
        0 if limit is None else 1,
        -(limit or 0),
        bid.seq,
    )


def _fill(bid: Bid, ask: Ask) -> Fill:
    amount = min(bid.remaining, ask.remaining)
    bid.remaining -= amount
    ask.remaining -= amount
    return Fill(bid.id, ask.id, ask.project_id, amount, ask.unit_price)


def match_bid(bid: Bid, asks: Iterable[Ask]) -> List[Fill]:
    """Run an incoming bid against resting asks."""
    fills: List[Fill] = []
    for ask in sorted((a for a in asks if accepts(bid, a)), key=ask_rank):
        if bid.remaining <= 0:
            break
        fills.append(_fill(bid, ask))
    return fills


def match_ask(ask: Ask, bids: Iterable[Bid]) -> List[Fill]:
    """Run a newly listed (or re-priced) ask against resting bids."""
    fills: List[Fill] = []
    for bid in sorted((b for b in bids if accepts(b, ask)), key=bid_rank):
        if ask.remaining <= 0:
            break
        fills.append(_fill(bid, ask))
    return fills
