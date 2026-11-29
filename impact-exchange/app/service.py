"""Business logic for the Impact Exchange.

Every write runs in one database transaction and goes through the pure
matching engine (app/engine.py), so the order book, the wallets and the fills
always agree. Money is stored in integer cents; the API speaks euros.

Budgets
-------
Employees hold two wallets, both funded by the firm, never by their salary:
  * profit_share  - the employee's equal slice of the firm's giving pool
                    (PER_EMPLOYEE_EUR: EUR 30M a year / 3,000 employees = EUR 10,000)
  * charity_day  - PnL from the Trading-for-Charity day, credited per trader,
                    per desk or firm-wide from a CSV the committee imports
An order reserves money from one wallet. Fills spend it; cancelling releases
whatever has not been filled yet.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import uuid
from datetime import date, datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

from . import engine, rating, solar
from .db import Database

CATEGORIES = ["Education", "Water", "Energy", "Health", "Climate", "Infrastructure", "Local", "Emergency"]
SOURCES = {"profit_share": "Profit share", "charity_day": "Charity-day PnL"}
IMPACT_SOURCES = {
    "satellite": "Satellite-measured",
    "reported": "NGO-reported",
    "estimate": "Estimate",
}
# Evidence is how we handle risk. Following the Charities Aid Foundation, philanthropic
# risk is how certain it is that a donation achieves its impact: measured impact is the
# most certain, an estimate (new or untested work) the least, but it can do a lot of good.
EVIDENCE_LEVEL = {"estimate": 0, "reported": 1, "satellite": 2}
EVIDENCE_LABEL = {2: " · measured only", 1: " · measured or reported"}
# The guide's second dimension: direct help (goods and services for specific people) or
# systems change (advocacy, policy, research that can help a whole population, but is
# slower and harder to measure). Systems change is opt-in: plain "best value" orders only
# buy direct help, so the two are never compared by accident.
APPROACHES = {"direct": "Direct help", "systems": "Systems change"}
FUNDER_KINDS = {"company": "Company", "foundation": "Foundation", "public": "Public funder"}
# Profit-share allowance: the firm's yearly giving pool, split equally across all staff.
# Our figures for IMC: about EUR 30M donated last year (2% of EBIT) and about
# 3,000 employees, so every employee directs EUR 10,000.
GIVING_POOL_EUR = 30_000_000
GIVING_POOL_EBIT_SHARE = 0.02
HEADCOUNT = 3_000
PER_EMPLOYEE_EUR = GIVING_POOL_EUR // HEADCOUNT
# Solar check (solar.py): detections per image the committee can upload.
MAX_DETECTIONS = 5_000


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def to_cents(value, field: str = "Amount") -> int:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ServiceError(f"{field} must be a number.")
    if not math.isfinite(number):
        raise ServiceError(f"{field} must be a number.")
    return int(round(number * 100))


def eur(cents) -> float:
    return round((cents or 0) / 100.0, 2)


def _number(value, field, minimum=None, maximum=None, allow_none=False):
    if value is None or value == "":
        if allow_none:
            return None
        raise ServiceError(f"{field} is required.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ServiceError(f"{field} must be a number.")
    if not math.isfinite(number):
        raise ServiceError(f"{field} must be a number.")
    if minimum is not None and number < minimum:
        raise ServiceError(f"{field} must be at least {minimum:g}.")
    if maximum is not None and number > maximum:
        raise ServiceError(f"{field} must be at most {maximum:g}.")
    return number


def _text(value, field, required=True, max_len=500) -> str:
    text = "" if value is None else str(value).strip()
    if required and not text:
        raise ServiceError(f"{field} is required.")
    return text[:max_len]


def _given(data: dict, key: str, default):
    value = data.get(key)
    return default if value is None or value == "" else value


def _iso_date(value, field) -> Optional[str]:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        raise ServiceError(f"{field} must be a date like 2026-06-30.")


def _finite(x, digits=2):
    return round(x, digits) if x is not None and math.isfinite(x) else None


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def units_text(units: float, unit: str) -> str:
    """'2.33 × borehole' or '29% of a girl-year' for fractional funding."""
    if units >= 0.995:
        return f"{units:,.2f} × {unit}"
    pct = units * 100
    article = "an" if unit[:1].lower() in "aeiou" else "a"
    return f"{'<1' if pct < 1 else round(pct)}% of {article} {unit}"


def impact_price(unit_price_cents: int, score: Optional[float], pd: float = 0.0) -> float:
    """Cents per impact point, with the NGO's risk priced in: a point from an NGO that may
    be gone in three years costs more (see rating.py). Lower is better value."""
    expected = (score or 0.0) * (1.0 - pd)
    return unit_price_cents / expected if expected > 0 else math.inf


def min_evidence_level(value) -> Optional[int]:
    """'satellite' = measured projects only, 'reported' = measured or NGO-reported,
    empty = any project, including estimates."""
    if value in (None, "", "estimate", "any"):
        return None
    if value not in EVIDENCE_LEVEL:
        raise ServiceError("Evidence must be 'satellite', 'reported' or empty.")
    return EVIDENCE_LEVEL[value]


class Service:
    def __init__(self, db: Database, clock: Optional[Callable[[], datetime]] = None):
        self.db = db
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def now(self) -> str:
        return self.clock().strftime("%Y-%m-%dT%H:%M:%SZ")

    # -----------------------------------------------------------------------
    # people and wallets
    # -----------------------------------------------------------------------

    def users(self) -> List[dict]:
        return self.db.all(
            """SELECT u.id, u.handle, u.name, u.role, u.desk, u.ngo_id,
                      n.name AS ngo_name, n.status AS ngo_status
               FROM users u LEFT JOIN ngos n ON n.id = u.ngo_id
               ORDER BY CASE u.role WHEN 'employee' THEN 0 WHEN 'ngo' THEN 1 ELSE 2 END, u.name"""
        )

    def user(self, user_id) -> dict:
        if not user_id:
            raise ServiceError("Pick a persona first.", 401)
        row = self.db.one("SELECT * FROM users WHERE id = ?", (user_id,))
        if not row:
            raise ServiceError("Unknown user.", 401)
        return row

    def require(self, user_id, *roles) -> dict:
        row = self.user(user_id)
        if row["role"] not in roles:
            names = {"employee": "an employee", "ngo": "an NGO", "admin": "the charity committee"}
            raise ServiceError("Switch to %s to do this." % " or ".join(names[r] for r in roles), 403)
        return row

    def me(self, user_id) -> dict:
        row = self.user(user_id)
        out = dict(row)
        if row["role"] == "employee":
            out["balances"] = self.balances(row["id"])
        if row["ngo_id"]:
            out["ngo"] = self.db.one("SELECT * FROM ngos WHERE id = ?", (row["ngo_id"],))
        return out

    def _wallet(self, user_id, source):
        credited = self.db.value(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM credits WHERE user_id = ? AND source = ?",
            (user_id, source),
        )
        row = self.db.one(
            """SELECT COALESCE(SUM(amount_cents - cancelled_cents), 0) AS committed,
                      COALESCE(SUM(filled_cents), 0) AS donated
               FROM orders WHERE user_id = ? AND source = ?""",
            (user_id, source),
        )
        return credited, row["committed"], row["donated"]

    def balances(self, user_id) -> Dict[str, dict]:
        out = {}
        for source, label in SOURCES.items():
            credited, committed, donated = self._wallet(user_id, source)
            out[source] = {
                "label": label,
                "credited": eur(credited),
                "available": eur(credited - committed),
                "resting": eur(committed - donated),
                "donated": eur(donated),
            }
        return out

    def _available_cents(self, user_id, source) -> int:
        credited, committed, _ = self._wallet(user_id, source)
        return credited - committed

    # -----------------------------------------------------------------------
    # read models: market, project, category book, tape
    # -----------------------------------------------------------------------

    _PROJECT_SQL = """
        SELECT p.*, n.name AS ngo_name, n.status AS ngo_status, n.website AS ngo_website,
            (SELECT MIN(a.unit_price_cents) FROM asks a
               WHERE a.project_id = p.id AND a.status = 'open') AS best_price_cents,
            (SELECT COALESCE(SUM(a.remaining_cents), 0) FROM asks a
               WHERE a.project_id = p.id AND a.status = 'open') AS remaining_cents,
            (SELECT COALESCE(SUM(f.amount_cents), 0) FROM fills f WHERE f.project_id = p.id) AS funded_cents,
            (SELECT COUNT(DISTINCT o.user_id) FROM fills f JOIN orders o ON o.id = f.order_id
               WHERE f.project_id = p.id) AS donors,
            (SELECT COALESCE(SUM(o.amount_cents - o.filled_cents - o.cancelled_cents), 0) FROM orders o
               WHERE o.status = 'open' AND o.kind = 'direct' AND o.project_id = p.id) AS direct_bids_cents
        FROM projects p JOIN ngos n ON n.id = p.ngo_id
    """

    def _ratings(self) -> Dict[int, dict]:
        """Rating of every NGO from its co-funders, budget and age (see rating.py)."""
        funders: Dict[int, list] = {}
        for f in self.db.all("SELECT * FROM funders ORDER BY annual_cents DESC, id"):
            funders.setdefault(f["ngo_id"], []).append(f)
        year = self.clock().year
        out = {}
        for n in self.db.all("SELECT id, founded, annual_budget_cents FROM ngos"):
            rows = funders.get(n["id"], [])
            budget = n["annual_budget_cents"] / 100.0 if n["annual_budget_cents"] else None
            r = rating.rate([rating.Funder(f["name"], f["kind"], f["annual_cents"] / 100.0, f["since"]) for f in rows],
                            budget, n["founded"], year)
            r.update(
                funders=[{"name": f["name"], "kind": f["kind"], "kind_label": FUNDER_KINDS.get(f["kind"], f["kind"]),
                          "annual_eur": eur(f["annual_cents"]), "since": f["since"]} for f in rows],
                annual_budget_eur=budget, founded=n["founded"],
            )
            out[n["id"]] = r
        return out

    def _project_view(self, r: dict, ratings: Optional[Dict[int, dict]] = None) -> dict:
        ratings = self._ratings() if ratings is None else ratings
        risk = ratings[r["ngo_id"]]
        best = r.get("best_price_cents")
        score = r.get("impact_score_per_unit")
        funded = r.get("funded_cents") or 0
        remaining = r.get("remaining_cents") or 0
        view = {
            "id": r["id"], "symbol": r["symbol"], "title": r["title"], "description": r["description"],
            "category": r["category"], "country": r["country"], "lat": r["lat"], "lon": r["lon"],
            "unit_name": r["unit_name"], "impact_metric": r["impact_metric"],
            "impact_per_unit": r["impact_per_unit"], "score_per_unit": score,
            "proposed_score_per_unit": r.get("proposed_score_per_unit"),
            "impact_source": r["impact_source"],
            "approach": r["approach"], "approach_label": APPROACHES.get(r["approach"], r["approach"]),
            "solar_kwp": r.get("solar_kwp"),
            "impact_source_label": IMPACT_SOURCES.get(r["impact_source"], r["impact_source"]),
            "evidence_url": r.get("evidence_url"), "status": r["status"],
            "ngo_id": r["ngo_id"], "ngo_name": r["ngo_name"], "ngo_status": r.get("ngo_status"),
            "ngo_website": r.get("ngo_website"), "created_at": r["created_at"],
            "funded_eur": eur(funded), "remaining_eur": eur(remaining),
            "funded_pct": funded / (funded + remaining) if funded + remaining else 0.0,
            "donors": r.get("donors") or 0,
            "direct_bids_eur": eur(r.get("direct_bids_cents") or 0),
            "best_unit_price": eur(best) if best else None,
            "rating": risk["grade"], "pd": risk["pd"], "risk_surcharge": round(rating.risk_surcharge(risk["pd"]), 4),
            "best_impact_price": None, "list_impact_price": None, "points_per_1k": None, "natural_per_1k": None,
            "sroi": None, "expected_sroi": None,
        }
        if best and score:
            value = rating.sroi(score, best / 100.0)
            view.update(
                best_impact_price=_finite(impact_price(best, score, risk["pd"]) / 100.0),
                list_impact_price=_finite(impact_price(best, score) / 100.0),
                points_per_1k=round(score * 1000.0 / (best / 100.0), 1),
                natural_per_1k=round(r["impact_per_unit"] * 1000.0 / (best / 100.0), 1),
                sroi=round(value, 2), expected_sroi=round(rating.expected_sroi(value, risk["pd"]), 2),
            )
        return view

    def _tranches(self, project_id, score, pd=0.0) -> List[dict]:
        return [{
            "id": t["id"], "status": t["status"],
            "unit_price": eur(t["unit_price_cents"]), "quantity": t["quantity"],
            "units_left": round(t["remaining_cents"] / t["unit_price_cents"], 2),
            "remaining": eur(t["remaining_cents"]), "total": eur(t["total_cents"]),
            "impact_price": _finite(impact_price(t["unit_price_cents"], score, pd) / 100.0) if score else None,
        } for t in self.db.all(
            "SELECT * FROM asks WHERE project_id = ? ORDER BY unit_price_cents, seq, id", (project_id,)
        )]

    def _open_ask_rows(self, category=None, project_id=None) -> List[dict]:
        sql = """SELECT a.id, a.project_id, a.unit_price_cents, a.remaining_cents, a.seq,
                        p.category, p.symbol, p.impact_score_per_unit AS score, p.impact_source, p.approach,
                        p.ngo_id
                 FROM asks a JOIN projects p ON p.id = a.project_id
                 WHERE a.status = 'open' AND p.status = 'listed'"""
        args: list = []
        if category:
            sql += " AND p.category = ?"
            args.append(category)
        if project_id:
            sql += " AND a.project_id = ?"
            args.append(project_id)
        return self.db.all(sql, args)

    def _engine_asks(self, rows) -> List[engine.Ask]:
        """Asks for the matching engine, ranked by risk-adjusted price of impact."""
        pd = {ngo_id: r["pd"] for ngo_id, r in self._ratings().items()}
        return [engine.Ask(
            id=r["id"], project_id=r["project_id"], category=r["category"],
            unit_price=r["unit_price_cents"],
            impact_price=impact_price(r["unit_price_cents"], r["score"], pd[r["ngo_id"]]),
            remaining=r["remaining_cents"], seq=r["seq"],
            evidence=EVIDENCE_LEVEL.get(r["impact_source"], 0), approach=r["approach"],
        ) for r in rows]

    @staticmethod
    def _engine_bid(r) -> engine.Bid:
        return engine.Bid(
            id=r["id"], kind=r["kind"],
            remaining=r["amount_cents"] - r["filled_cents"] - r["cancelled_cents"],
            seq=r["seq"],
            project_id=r["project_id"] if r["kind"] == engine.DIRECT else None,
            category=r["category"],
            max_unit_price=r["max_unit_price_cents"],
            max_impact_price=r["max_impact_price"],
            min_evidence=r["min_evidence"], approach=r["approach"],
        )

    def _resting_bids(self, category, project_id) -> List[engine.Bid]:
        rows = self.db.all(
            """SELECT * FROM orders WHERE status = 'open' AND category = ?
               AND (kind = 'category' OR project_id = ?)""",
            (category, project_id),
        )
        return [self._engine_bid(r) for r in rows]

    def _apply(self, fills: List[engine.Fill], asks: List[engine.Ask], bids: List[engine.Bid]) -> None:
        """Persist fills and the new remaining amounts on both sides."""
        if not fills:
            return
        now = self.now()
        ask_by_id = {a.id: a for a in asks}
        bid_by_id = {b.id: b for b in bids}
        for f in fills:
            self.db.run(
                """INSERT INTO fills (order_id, ask_id, project_id, amount_cents, unit_price_cents, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (f.bid_id, f.ask_id, f.project_id, f.amount, f.unit_price, now),
            )
        for ask_id in {f.ask_id for f in fills}:
            a = ask_by_id[ask_id]
            self.db.run(
                "UPDATE asks SET remaining_cents = ?, status = CASE WHEN ? <= 0 THEN 'filled' ELSE status END WHERE id = ?",
                (a.remaining, a.remaining, a.id),
            )
        for bid_id in {f.bid_id for f in fills}:
            b = bid_by_id[bid_id]
            self.db.run(
                """UPDATE orders SET filled_cents = amount_cents - cancelled_cents - ?,
                       status = CASE WHEN ? <= 0 THEN 'filled' ELSE status END
                   WHERE id = ?""",
                (b.remaining, b.remaining, b.id),
            )

    def _match_project_asks(self, project_id) -> List[engine.Fill]:
        """Offer every open tranche of a project to the resting bids (after a
        listing, a new tranche or a re-pricing)."""
        project = self.db.one("SELECT category FROM projects WHERE id = ?", (project_id,))
        out: List[engine.Fill] = []
        for ask in sorted(self._engine_asks(self._open_ask_rows(project_id=project_id)), key=engine.ask_rank):
            bids = self._resting_bids(project["category"], project_id)
            fills = engine.match_ask(ask, bids)
            self._apply(fills, [ask], bids)
            out.extend(fills)
        return out

    def market(self) -> dict:
        ratings = self._ratings()
        projects = [self._project_view(r, ratings) for r in self.db.all(
            self._PROJECT_SQL + " WHERE p.status = 'listed' ORDER BY p.category, p.symbol"
        )]
        asks = []
        for r in self._open_ask_rows():
            ip = impact_price(r["unit_price_cents"], r["score"], ratings[r["ngo_id"]]["pd"])
            asks.append({
                "id": r["id"], "project_id": r["project_id"], "symbol": r["symbol"], "category": r["category"],
                "unit_price": eur(r["unit_price_cents"]), "remaining": eur(r["remaining_cents"]),
                "impact_price": _finite(ip / 100.0, 4), "score_per_unit": r["score"], "seq": r["seq"],
                "approach": r["approach"],
            })
        resting = {row["category"]: row["cents"] for row in self.db.all(
            """SELECT category, SUM(amount_cents - filled_cents - cancelled_cents) AS cents
               FROM orders WHERE status = 'open' GROUP BY category"""
        )}
        categories = []
        for name in CATEGORIES:
            cat_asks = [a for a in asks if a["category"] == name and a["impact_price"] is not None
                        and a["approach"] == "direct"]
            in_cat = [p for p in projects if p["category"] == name]
            categories.append({
                "name": name,
                "projects": len(in_cat),
                "best_impact_price": min((a["impact_price"] for a in cat_asks), default=None),
                "remaining_eur": round(sum(a["remaining"] for a in asks if a["category"] == name), 2),
                "funded_eur": round(sum(p["funded_eur"] for p in in_cat), 2),
                "resting_bids_eur": eur(resting.get(name, 0)),
            })
        totals = self.db.one(
            """SELECT (SELECT COALESCE(SUM(amount_cents), 0) FROM fills) AS donated,
                      (SELECT COALESCE(SUM(amount_cents - filled_cents - cancelled_cents), 0)
                         FROM orders WHERE status = 'open') AS resting,
                      (SELECT COUNT(DISTINCT o.user_id) FROM fills f JOIN orders o ON o.id = f.order_id) AS donors,
                      (SELECT COALESCE(MAX(id), 0) FROM fills) AS last_fill_id,
                      (SELECT COUNT(*) FROM projects WHERE status = 'pending') AS pending"""
        )
        return {
            "categories": categories,
            "projects": projects,
            "asks": asks,
            "totals": {
                "donated_eur": eur(totals["donated"]),
                "resting_eur": eur(totals["resting"]),
                "donors": totals["donors"],
                "listed": len(projects),
                "pending": totals["pending"],
            },
            "last_fill_id": totals["last_fill_id"],
        }

    def project(self, project_id) -> dict:
        row = self.db.one(self._PROJECT_SQL + " WHERE p.id = ?", (project_id,))
        if not row:
            raise ServiceError("Project not found.", 404)
        ratings = self._ratings()
        view = self._project_view(row, ratings)
        view["tranches"] = self._tranches(project_id, view["score_per_unit"], view["pd"])
        view["ngo_rating"] = ratings[row["ngo_id"]]
        view["measurements"] = self._measurements(project_id)
        view["bids"] = [self._bid_view(b) for b in self.db.all(
            """SELECT o.*, u.name AS user_name, u.desk FROM orders o JOIN users u ON u.id = o.user_id
               WHERE o.status = 'open' AND o.category = ? AND (o.kind = 'category' OR o.project_id = ?)
               ORDER BY o.seq""",
            (view["category"], project_id),
        )]
        view["tape"] = self.tape(limit=12, project_id=project_id)
        view["book"] = self.category_book(view["category"])
        return view

    @staticmethod
    def _bid_view(o) -> dict:
        if o["kind"] == engine.DIRECT:
            limit = eur(o["max_unit_price_cents"]) if o["max_unit_price_cents"] else None
            label = f"≤ €{limit:,.2f} per unit" if limit else "any price"
        else:
            limit = _finite(o["max_impact_price"] / 100.0) if o["max_impact_price"] else None
            label = f"≤ €{limit:,.2f} per point" if limit else "best value"
            label += EVIDENCE_LABEL.get(o.get("min_evidence"), "")
            if o.get("approach") == "systems":
                label += " · systems change"
        donor = "Anonymous" if o["anonymous"] else f"{o.get('user_name', '')} · {o.get('desk') or ''}".strip(" ·")
        return {
            "id": o["id"], "kind": o["kind"], "donor": donor,
            "remaining": eur(o["amount_cents"] - o["filled_cents"] - o["cancelled_cents"]),
            "limit": limit, "limit_label": label, "created_at": o["created_at"],
        }

    def category_book(self, category) -> dict:
        if category not in CATEGORIES:
            raise ServiceError("Unknown category.", 404)
        levels: Dict[float, dict] = {}
        ratings = self._ratings()
        for r in self._open_ask_rows(category=category):
            ip = impact_price(r["unit_price_cents"], r["score"], ratings[r["ngo_id"]]["pd"])
            if not math.isfinite(ip):
                continue
            price = round(ip / 100.0, 2)
            lvl = levels.setdefault(price, {"price": price, "amount": 0.0, "symbols": []})
            lvl["amount"] = round(lvl["amount"] + r["remaining_cents"] / 100.0, 2)
            if r["symbol"] not in lvl["symbols"]:
                lvl["symbols"].append(r["symbol"])
        bids: Dict[object, dict] = {}
        for o in self.db.all(
            "SELECT * FROM orders WHERE status = 'open' AND kind = 'category' AND category = ?", (category,)
        ):
            price = _finite(o["max_impact_price"] / 100.0) if o["max_impact_price"] else None
            lvl = bids.setdefault(price, {"price": price, "amount": 0.0, "orders": 0})
            lvl["amount"] = round(lvl["amount"] + (o["amount_cents"] - o["filled_cents"] - o["cancelled_cents"]) / 100.0, 2)
            lvl["orders"] += 1
        ask_levels = sorted(levels.values(), key=lambda l: l["price"])
        bid_levels = sorted(bids.values(), key=lambda l: -(l["price"] if l["price"] is not None else math.inf))
        return {
            "category": category,
            "asks": ask_levels,
            "bids": bid_levels,
            "best_ask": ask_levels[0]["price"] if ask_levels else None,
            "best_bid": next((l["price"] for l in bid_levels if l["price"] is not None), None),
        }

    def tape(self, limit=40, project_id=None, user_id=None) -> List[dict]:
        try:
            limit = max(1, min(500, int(limit)))
        except (TypeError, ValueError):
            raise ServiceError("limit must be a number.")
        sql = """SELECT f.id, f.amount_cents, f.unit_price_cents, f.created_at, f.order_id,
                        p.id AS project_id, p.symbol, p.unit_name, p.impact_per_unit, p.impact_metric,
                        p.impact_score_per_unit AS score, o.anonymous, o.kind, o.basket_id, o.source,
                        u.name AS user_name, u.desk
                 FROM fills f JOIN orders o ON o.id = f.order_id JOIN users u ON u.id = o.user_id
                 JOIN projects p ON p.id = f.project_id"""
        where, args = [], []
        if project_id:
            where.append("f.project_id = ?")
            args.append(project_id)
        if user_id:
            where.append("o.user_id = ?")
            args.append(user_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY f.id DESC LIMIT ?"
        args.append(limit)
        out = []
        for r in self.db.all(sql, args):
            units = r["amount_cents"] / r["unit_price_cents"]
            out.append({
                "id": r["id"], "time": r["created_at"], "order_id": r["order_id"],
                "donor": "Anonymous" if r["anonymous"] else f"{r['user_name']} · {r['desk']}",
                "project_id": r["project_id"], "symbol": r["symbol"],
                "amount": eur(r["amount_cents"]), "unit_price": eur(r["unit_price_cents"]),
                "units": round(units, 3), "unit_name": r["unit_name"],
                "points": round(units * (r["score"] or 0), 1),
                "natural": round(units * r["impact_per_unit"], 1), "impact_metric": r["impact_metric"],
                "kind": r["kind"], "basket": bool(r["basket_id"]),
                "source": SOURCES.get(r["source"], r["source"]),
            })
        return out

    # -----------------------------------------------------------------------
    # orders
    # -----------------------------------------------------------------------

    def place_order(self, user_id, source="profit_share", kind="direct", amount=None, project_id=None,
                    symbol=None, category=None, max_unit_price=None, max_impact_price=None,
                    min_evidence=None, approach=None, anonymous=False, basket_id=None) -> dict:
        with self.db.tx():
            user = self.require(user_id, "employee")
            if source not in SOURCES:
                raise ServiceError("Unknown budget source.")
            if kind not in (engine.DIRECT, engine.CATEGORY):
                raise ServiceError("Order kind must be 'direct' or 'category'.")
            amount_cents = to_cents(amount)
            if amount_cents < 100:
                raise ServiceError("The minimum order is €1.")
            project = None
            if kind == engine.DIRECT:
                if symbol and not project_id:
                    project_id = self.db.value("SELECT id FROM projects WHERE symbol = ?", (symbol,))
                project = self.db.one("SELECT * FROM projects WHERE id = ?", (project_id,)) if project_id else None
                if not project or project["status"] != "listed":
                    raise ServiceError("That project is not listed.")
                category = project["category"]
            else:
                project_id = None
                if category not in CATEGORIES:
                    raise ServiceError("Unknown category.")
            max_unit_cents = None
            max_impact = None
            if kind == engine.DIRECT and max_unit_price not in (None, ""):
                max_unit_cents = to_cents(max_unit_price, "Max price")
                if max_unit_cents <= 0:
                    raise ServiceError("Max price must be positive.")
            if kind == engine.CATEGORY and max_impact_price not in (None, ""):
                max_impact = _number(max_impact_price, "Max price per point", minimum=0.01) * 100.0
            evidence = min_evidence_level(min_evidence) if kind == engine.CATEGORY else None
            if kind == engine.CATEGORY:
                approach = approach or "direct"
                if approach not in APPROACHES:
                    raise ServiceError("Approach must be 'direct' or 'systems'.")
            else:
                approach = None
            available = self._available_cents(user["id"], source)
            if amount_cents > available:
                raise ServiceError(f"Not enough {SOURCES[source].lower()} left: €{available / 100:,.2f} available.")
            seq = self.db.next_seq()
            order_id = self.db.run(
                """INSERT INTO orders (user_id, source, kind, project_id, category, max_unit_price_cents,
                       max_impact_price, min_evidence, approach, amount_cents, basket_id, anonymous, seq,
                       created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (user["id"], source, kind, project_id, category, max_unit_cents, max_impact, evidence, approach,
                 amount_cents, basket_id, 1 if anonymous else 0, seq, self.now()),
            )
            bid = engine.Bid(
                id=order_id, kind=kind, remaining=amount_cents, seq=seq, project_id=project_id,
                category=category, max_unit_price=max_unit_cents, max_impact_price=max_impact,
                min_evidence=evidence, approach=approach,
            )
            asks = self._engine_asks(self._open_ask_rows(category=category, project_id=project_id))
            fills = engine.match_bid(bid, asks)
            self._apply(fills, asks, [bid])
            return self._order_result(order_id, fills, bid.remaining, kind, category, max_impact, evidence,
                                      approach)

    def _order_result(self, order_id, fills, resting_cents, kind, category, max_impact, evidence=None,
                      approach=None) -> dict:
        per_project: Dict[int, dict] = {}
        for f in fills:
            p = per_project.setdefault(f.project_id, {"amount": 0, "units": 0.0})
            p["amount"] += f.amount
            p["units"] += f.units
        lines = []
        for pid, agg in per_project.items():
            proj = self.db.one(
                "SELECT symbol, unit_name, impact_per_unit, impact_metric, impact_score_per_unit FROM projects WHERE id = ?",
                (pid,),
            )
            lines.append({
                "project_id": pid, "symbol": proj["symbol"], "amount": eur(agg["amount"]),
                "units": round(agg["units"], 3), "unit_name": proj["unit_name"],
                "natural": round(agg["units"] * proj["impact_per_unit"], 1), "impact_metric": proj["impact_metric"],
                "points": round(agg["units"] * (proj["impact_score_per_unit"] or 0), 1),
            })
        filled = sum(f.amount for f in fills)
        parts = ", ".join(f"{units_text(l['units'], l['unit_name'])} at {l['symbol']}" for l in lines)
        if filled and resting_cents:
            message = f"Filled €{filled / 100:,.2f} ({parts}). €{resting_cents / 100:,.2f} rests in the book."
        elif filled:
            message = f"Filled €{filled / 100:,.2f}: {parts}."
        elif kind == engine.CATEGORY:
            needs = []
            if max_impact:
                needs.append(f"at ≤ €{max_impact / 100:,.2f} per point")
            if evidence == 2:
                needs.append("with measured impact")
            elif evidence == 1:
                needs.append("with measured or reported impact")
            what = f"a project {' and '.join(needs)} is available" if needs else "a project is listed"
            book = f"{category} book" + (" (systems change)" if approach == "systems" else "")
            message = f"€{resting_cents / 100:,.2f} waits in the {book} until {what}."
        else:
            message = f"€{resting_cents / 100:,.2f} rests in the book until the NGO adds a tranche."
        return {
            "order_id": order_id, "filled_eur": eur(filled), "resting_eur": eur(resting_cents),
            "fills": lines, "message": message,
        }

    def cancel_order(self, user_id, order_id) -> dict:
        with self.db.tx():
            self.require(user_id, "employee")
            o = self.db.one("SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id))
            if not o:
                raise ServiceError("Order not found.", 404)
            if o["status"] != "open":
                raise ServiceError("Only open orders can be cancelled.")
            remaining = o["amount_cents"] - o["filled_cents"] - o["cancelled_cents"]
            self.db.run(
                "UPDATE orders SET cancelled_cents = cancelled_cents + ?, status = 'cancelled' WHERE id = ?",
                (remaining, order_id),
            )
            return {
                "order_id": order_id, "released_eur": eur(remaining),
                "message": f"Order cancelled. €{remaining / 100:,.2f} is back in your wallet.",
            }

    def _holdings(self, user_id=None) -> List[dict]:
        sql = """SELECT p.id AS project_id, p.symbol, p.title, p.unit_name, p.impact_metric, p.impact_per_unit,
                        p.impact_score_per_unit AS score, p.impact_source, p.approach, p.category, p.country,
                        p.ngo_id, n.name AS ngo_name,
                        SUM(f.amount_cents) AS cents,
                        SUM(CAST(f.amount_cents AS REAL) / f.unit_price_cents) AS units,
                        COUNT(DISTINCT o.user_id) AS donors
                 FROM fills f JOIN orders o ON o.id = f.order_id
                 JOIN projects p ON p.id = f.project_id JOIN ngos n ON n.id = p.ngo_id"""
        args: tuple = ()
        if user_id:
            sql += " WHERE o.user_id = ?"
            args = (user_id,)
        sql += " GROUP BY p.id ORDER BY cents DESC"
        return self.db.all(sql, args)

    @staticmethod
    def _holding_view(h) -> dict:
        return {
            "project_id": h["project_id"], "symbol": h["symbol"], "title": h["title"],
            "ngo_name": h["ngo_name"], "category": h["category"], "country": h["country"],
            "amount": eur(h["cents"]), "units": round(h["units"], 3), "unit_name": h["unit_name"],
            "natural": round(h["units"] * h["impact_per_unit"], 1), "impact_metric": h["impact_metric"],
            "points": round(h["units"] * (h["score"] or 0), 1),
            "impact_source": h["impact_source"], "approach": h["approach"], "donors": h["donors"],
        }

    def my_orders(self, user_id) -> dict:
        self.require(user_id, "employee")
        orders = []
        for o in self.db.all(
            """SELECT o.*, p.symbol FROM orders o LEFT JOIN projects p ON p.id = o.project_id
               WHERE o.user_id = ? ORDER BY o.id DESC""",
            (user_id,),
        ):
            view = self._bid_view(o)
            view.update(
                target=o["symbol"] if o["kind"] == engine.DIRECT else
                f"Best value · {o['category']}" + (" · systems change" if o["approach"] == "systems" else ""),
                category=o["category"], source=SOURCES.get(o["source"], o["source"]),
                status=o["status"], amount=eur(o["amount_cents"]), filled=eur(o["filled_cents"]),
                cancelled=eur(o["cancelled_cents"]), split_id=o["basket_id"], anonymous=bool(o["anonymous"]),
            )
            orders.append(view)
        return {
            "orders": orders,
            "fills": self.tape(limit=200, user_id=user_id),
            "holdings": [self._holding_view(h) for h in self._holdings(user_id=user_id)],
            "balances": self.balances(user_id),
        }

    # -----------------------------------------------------------------------
    # giving by cause: split a budget across causes, see what it bought
    # -----------------------------------------------------------------------

    @staticmethod
    def _cause_amounts(amounts) -> Dict[Tuple[str, str], int]:
        """Amounts from the client, in cents per (cause, approach).

        Keys are a cause ("Water", meaning direct help) or "cause|approach"
        ("Water|systems"). Blanks and zeros are skipped.
        """
        if amounts in (None, ""):
            return {}
        if not isinstance(amounts, dict):
            raise ServiceError("Give an amount per cause.")
        out: Dict[Tuple[str, str], int] = {}
        for key, value in amounts.items():
            cause, _, approach = str(key).partition("|")
            approach = approach or "direct"
            if cause not in CATEGORIES:
                raise ServiceError(f"Unknown cause: {cause}.")
            if approach not in APPROACHES:
                raise ServiceError(f"Unknown approach: {approach}.")
            if value in (None, ""):
                continue
            cents = to_cents(value, f"Amount for {cause}")
            if cents < 0:
                raise ServiceError(f"The amount for {cause} cannot be negative.")
            if cents:
                out[(cause, approach)] = out.get((cause, approach), 0) + cents
        return out

    def preview_split(self, amounts=None, min_evidence=None) -> dict:
        """Where a split would go right now, one row per cause and approach. Places nothing.
        Systems-change rows only appear where such projects are listed (or money is put on them)."""
        wanted = self._cause_amounts(amounts)
        level = min_evidence_level(min_evidence)
        ratings = self._ratings()
        info = {r["id"]: r for r in self.db.all(
            """SELECT p.id, p.symbol, p.title, p.unit_name, p.impact_metric, p.impact_per_unit,
                      p.impact_score_per_unit AS score, p.impact_source, p.ngo_id, n.name AS ngo_name
               FROM projects p JOIN ngos n ON n.id = p.ngo_id WHERE p.status = 'listed'"""
        )}
        rows = []
        for cause in CATEGORIES:
            in_cause = self._engine_asks(self._open_ask_rows(category=cause))
            for approach in APPROACHES:
                listed = [a for a in in_cause if a.approach == approach]
                cents = wanted.get((cause, approach), 0)
                if approach != "direct" and not listed and not cents:
                    continue
                asks = [a for a in listed if level is None or a.evidence >= level]
                priced = [a.impact_price for a in asks if math.isfinite(a.impact_price)]
                bid = engine.Bid(id=0, kind=engine.CATEGORY, remaining=cents, seq=0, category=cause,
                                 min_evidence=level, approach=approach)
                open_cents = sum(a.remaining for a in asks)
                fills = engine.match_bid(bid, asks) if cents else []
                per: Dict[int, dict] = {}
                for f in fills:
                    agg = per.setdefault(f.project_id, {"cents": 0, "units": 0.0})
                    agg["cents"] += f.amount
                    agg["units"] += f.units
                lines = []
                for pid, agg in per.items():
                    p = info[pid]
                    lines.append({
                        "project_id": pid, "symbol": p["symbol"], "title": p["title"], "ngo_name": p["ngo_name"],
                        "amount": eur(agg["cents"]), "units": round(agg["units"], 3), "unit_name": p["unit_name"],
                        "natural": round(agg["units"] * p["impact_per_unit"], 1), "impact_metric": p["impact_metric"],
                        "points": round(agg["units"] * (p["score"] or 0), 1), "impact_source": p["impact_source"],
                        "rating": ratings[p["ngo_id"]]["grade"],
                    })
                rows.append({
                    "key": f"{cause}|{approach}", "category": cause, "approach": approach,
                    "projects": len({a.project_id for a in asks}),
                    "projects_listed": len({a.project_id for a in listed}),
                    "open_eur": eur(open_cents),
                    "best_impact_price": _finite(min(priced) / 100.0) if priced else None,
                    "amount": eur(cents), "filled": eur(cents - bid.remaining), "waiting": eur(bid.remaining),
                    "lines": lines,
                })
        return {"causes": rows, "total": eur(sum(wanted.values()))}

    def split_by_cause(self, user_id, source="profit_share", amounts=None, anonymous=False,
                       min_evidence=None) -> dict:
        """One 'best value' order per cause and approach. Each buys the cheapest impact
        among projects with enough evidence; whatever cannot be placed yet waits in the
        book (an emergency reserve waits for the next appeal)."""
        with self.db.tx():
            self.require(user_id, "employee")
            if source not in SOURCES:
                raise ServiceError("Unknown budget source.")
            min_evidence_level(min_evidence)  # reject a bad value before placing anything
            wanted = self._cause_amounts(amounts)
            if not wanted:
                raise ServiceError("Put an amount on at least one cause.")
            if min(wanted.values()) < 100:
                raise ServiceError("Give at least €1 to each cause you pick.")
            total = sum(wanted.values())
            available = self._available_cents(user_id, source)
            if total > available:
                raise ServiceError(f"Not enough {SOURCES[source].lower()} left: €{available / 100:,.2f} available.")
            split_id = uuid.uuid4().hex[:8]
            results = []
            for cause in CATEGORIES:
                for approach in APPROACHES:
                    if (cause, approach) not in wanted:
                        continue
                    result = self.place_order(user_id, source=source, kind=engine.CATEGORY, category=cause,
                                              amount=wanted[(cause, approach)] / 100.0, min_evidence=min_evidence,
                                              approach=approach, anonymous=anonymous, basket_id=split_id)
                    result.update(category=cause, approach=approach, key=f"{cause}|{approach}")
                    results.append(result)
            filled = round(sum(r["filled_eur"] for r in results), 2)
            waiting = round(sum(r["resting_eur"] for r in results), 2)
            parts = len(results)
            message = f"€{total / 100:,.2f} split into {parts} part{'' if parts == 1 else 's'}: €{filled:,.2f} funded now"
            message += f", €{waiting:,.2f} waits in the book for a matching project." if waiting > 0 else "."
            return {"split_id": split_id, "orders": results, "filled_eur": filled,
                    "resting_eur": waiting, "message": message}

    def _cash(self, user_id=None) -> dict:
        where = " WHERE user_id = ?" if user_id else ""
        args = (user_id,) if user_id else ()
        credited = self.db.value("SELECT COALESCE(SUM(amount_cents), 0) FROM credits" + where, args)
        row = self.db.one(
            """SELECT COALESCE(SUM(amount_cents - cancelled_cents), 0) AS committed,
                      COALESCE(SUM(filled_cents), 0) AS donated FROM orders""" + where,
            args,
        )
        return {
            "credited": eur(credited),
            "donated": eur(row["donated"]),
            "resting": eur(row["committed"] - row["donated"]),
            "unallocated": eur(credited - row["committed"]),
        }

    def impact(self, user_id=None, scope="firm") -> dict:
        """What the donations bought, by cause, for one employee or the whole firm."""
        if scope == "mine":
            self.require(user_id, "employee")
            holdings = self._holdings(user_id=user_id)
        else:
            scope, user_id = "firm", None
            holdings = self._holdings()
        total = sum(h["cents"] for h in holdings)
        out = {
            "scope": scope, "empty": not holdings, "total_eur": eur(total), "cash": self._cash(user_id),
            "employees": self.db.value("SELECT COUNT(*) FROM users WHERE role = 'employee'"),
            "donors": self.db.value(
                "SELECT COUNT(DISTINCT o.user_id) FROM fills f JOIN orders o ON o.id = f.order_id"),
            "projects": len(holdings), "causes": [], "countries": [], "evidence": [], "approaches": [],
            "grades": [], "measured_share": 0.0, "sroi": None, "expected_sroi": None,
        }
        if not holdings:
            return out
        ratings = self._ratings()
        for h in holdings:
            h["grade"] = ratings[h["ngo_id"]]["grade"]
            h["pd"] = ratings[h["ngo_id"]]["pd"]
        value = sum(h["units"] * (h["score"] or 0) * rating.VALUE_PER_POINT_EUR for h in holdings)
        expected = sum(h["units"] * (h["score"] or 0) * rating.VALUE_PER_POINT_EUR * (1 - h["pd"]) for h in holdings)

        def shares(key, label=lambda k: k):
            totals: Dict[str, int] = {}
            for h in holdings:
                totals[h[key]] = totals.get(h[key], 0) + h["cents"]
            return sorted(({"key": label(k), "amount": eur(v), "share": v / total} for k, v in totals.items()),
                          key=lambda r: -r["amount"])

        causes = []
        for row in shares("category"):
            causes.append(dict(row, projects=[dict(self._holding_view(h), rating=h["grade"])
                                              for h in holdings if h["category"] == row["key"]]))
        out.update(
            causes=causes,
            countries=shares("country"),
            evidence=shares("impact_source", lambda k: IMPACT_SOURCES.get(k, k)),
            approaches=shares("approach", lambda k: APPROACHES.get(k, k)),
            grades=sorted(shares("grade"), key=lambda r: [g for _, g, _ in rating.MASTER_SCALE].index(r["key"])),
            sroi=round(value / (total / 100.0), 2),
            expected_sroi=round(expected / (total / 100.0), 2),
            measured_share=sum(h["cents"] for h in holdings if h["impact_source"] == "satellite") / total,
        )
        return out

    # -----------------------------------------------------------------------
    # NGOs: registration, projects, tranches
    # -----------------------------------------------------------------------

    def _unique_handle(self, base: str) -> str:
        handle, i = base, 2
        while self.db.value("SELECT 1 FROM users WHERE handle = ?", (handle,)):
            handle = f"{base}-{i}"
            i += 1
        return handle

    def _make_symbol(self, ngo_name: str, unit_name: str) -> str:
        words = re.findall(r"[A-Za-z0-9]+", ngo_name)
        prefix = "".join(w[0] for w in words[:3]).upper() or "NGO"
        unit = re.sub(r"[^A-Za-z]", "", unit_name).upper()[:4] or "PRJ"
        base = f"{prefix}.{unit}"
        symbol, i = base, 2
        while self.db.value("SELECT 1 FROM projects WHERE symbol = ?", (symbol,)):
            symbol = f"{base}{i}"
            i += 1
        return symbol

    def _benchmark_mu(self, category) -> float:
        """Median impact points per euro of listed projects in the category."""
        rows = self.db.all(
            """SELECT p.category, p.impact_score_per_unit AS score, MIN(a.unit_price_cents) AS price
               FROM projects p JOIN asks a ON a.project_id = p.id
               WHERE p.status = 'listed' AND p.impact_score_per_unit > 0 GROUP BY p.id"""
        )
        same = [r["score"] / (r["price"] / 100.0) for r in rows if r["category"] == category]
        return _median(same) or _median([r["score"] / (r["price"] / 100.0) for r in rows]) or 0.08

    def register_ngo(self, data: dict) -> dict:
        name = _text(data.get("name"), "Organisation name", max_len=120)
        country = _text(data.get("country"), "Country", max_len=80)
        website = _text(data.get("website"), "Website", required=False, max_len=200)
        description = _text(data.get("description"), "Description", required=False, max_len=1000)
        founded = _number(data.get("founded"), "Founded", 1800, self.clock().year, allow_none=True)
        budget = data.get("annual_budget")
        budget_cents = to_cents(budget, "Yearly budget") if budget not in (None, "") else None
        if budget_cents is not None and budget_cents < 0:
            raise ServiceError("The yearly budget cannot be negative.")
        with self.db.tx():
            if self.db.value("SELECT 1 FROM ngos WHERE lower(name) = lower(?)", (name,)):
                raise ServiceError("An NGO with this name is already registered.")
            ngo_id = self.db.run(
                """INSERT INTO ngos (name, country, website, description, founded, annual_budget_cents, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (name, country, website, description, int(founded) if founded else None, budget_cents, self.now()),
            )
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "ngo"
            user_id = self.db.run(
                "INSERT INTO users (handle, name, role, ngo_id) VALUES (?, ?, 'ngo', ?)",
                (self._unique_handle("ngo." + slug), name, ngo_id),
            )
            return {
                "user_id": user_id, "ngo_id": ngo_id,
                "message": f"{name} is registered. Submit a project; the charity committee reviews it before listing.",
            }

    def submit_project(self, user_id, data: dict) -> dict:
        user = self.require(user_id, "ngo")
        title = _text(data.get("title"), "Title", max_len=120)
        category = data.get("category")
        if category not in CATEGORIES:
            raise ServiceError("Pick a category.")
        country = _text(data.get("country"), "Country", max_len=80)
        unit_name = _text(data.get("unit_name"), "Unit", max_len=40)
        metric = _text(data.get("impact_metric"), "Impact metric", max_len=80)
        per_unit = _number(data.get("impact_per_unit"), "Impact per unit", minimum=0.0001)
        approach = data.get("approach") or "direct"
        if approach not in APPROACHES:
            raise ServiceError("Pick an approach: direct help or systems change.")
        price_cents = to_cents(data.get("unit_price"), "Price per unit")
        if price_cents <= 0:
            raise ServiceError("Price per unit must be positive.")
        quantity = _number(data.get("quantity"), "Quantity", minimum=0.01, maximum=1e7)
        lat = _number(data.get("lat"), "Latitude", -90, 90, allow_none=True)
        lon = _number(data.get("lon"), "Longitude", -180, 180, allow_none=True)
        description = _text(data.get("description"), "Description", required=False, max_len=2000)
        evidence = _text(data.get("evidence_url"), "Evidence link", required=False, max_len=300)
        solar_kwp = _number(data.get("solar_kwp"), "Solar capacity (kWp)", minimum=0.1, maximum=1e6, allow_none=True)
        if solar_kwp and (lat is None or lon is None):
            raise ServiceError("Add the site's coordinates, so the committee can check the panels from satellite images.")
        total = int(round(price_cents * quantity))
        if total < 100:
            raise ServiceError("The funding need must be at least €1.")
        with self.db.tx():
            ngo = self.db.one("SELECT * FROM ngos WHERE id = ?", (user["ngo_id"],))
            symbol = self._make_symbol(ngo["name"], unit_name)
            proposed = round(self._benchmark_mu(category) * price_cents / 100.0, 4)
            project_id = self.db.run(
                """INSERT INTO projects (ngo_id, symbol, title, description, category, country, lat, lon,
                       unit_name, impact_metric, impact_per_unit, proposed_score_per_unit,
                       impact_source, approach, solar_kwp, evidence_url, status, submitted_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'reported', ?, ?, ?, 'pending', ?, ?)""",
                (ngo["id"], symbol, title, description, category, country, lat, lon, unit_name, metric,
                 per_unit, proposed, approach, solar_kwp, evidence, user["id"], self.now()),
            )
            self.db.run(
                """INSERT INTO asks (project_id, unit_price_cents, quantity, total_cents, remaining_cents, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
                (project_id, price_cents, quantity, total, total, self.now()),
            )
            return {
                "project_id": project_id, "symbol": symbol,
                "message": f"{symbol} submitted. It is listed as soon as the charity committee approves it.",
            }

    def ngo_projects(self, user_id) -> List[dict]:
        user = self.require(user_id, "ngo")
        out = []
        ratings = self._ratings()
        for r in self.db.all(self._PROJECT_SQL + " WHERE p.ngo_id = ? ORDER BY p.id DESC", (user["ngo_id"],)):
            view = self._project_view(r, ratings)
            view["tranches"] = self._tranches(r["id"], view["score_per_unit"], view["pd"])
            out.append(view)
        return out

    def add_tranche(self, user_id, project_id, data: dict) -> dict:
        with self.db.tx():
            user = self.require(user_id, "ngo")
            project = self.db.one("SELECT * FROM projects WHERE id = ? AND ngo_id = ?", (project_id, user["ngo_id"]))
            if not project:
                raise ServiceError("Project not found.", 404)
            if project["status"] == "rejected":
                raise ServiceError("This project was not approved.")
            price_cents = to_cents(data.get("unit_price"), "Price per unit")
            if price_cents <= 0:
                raise ServiceError("Price per unit must be positive.")
            quantity = _number(data.get("quantity"), "Quantity", minimum=0.01, maximum=1e7)
            total = int(round(price_cents * quantity))
            listed = project["status"] == "listed"
            ask_id = self.db.run(
                """INSERT INTO asks (project_id, unit_price_cents, quantity, total_cents, remaining_cents,
                       status, seq, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (project_id, price_cents, quantity, total, total, "open" if listed else "pending",
                 self.db.next_seq() if listed else 0, self.now()),
            )
            fills = self._match_project_asks(project_id) if listed else []
            filled = sum(f.amount for f in fills)
            message = f"New tranche: {quantity:g} × {project['unit_name']} at €{price_cents / 100:,.2f}."
            if filled:
                message += f" Resting donor bids filled €{filled / 100:,.2f} immediately."
            return {"ask_id": ask_id, "fills": len(fills), "filled_eur": eur(filled), "message": message}

    # -----------------------------------------------------------------------
    # employee nominations
    # -----------------------------------------------------------------------

    def nominations(self, user_id=None) -> List[dict]:
        rows = self.db.all(
            """SELECT n.*, u.name AS nominator,
                      (SELECT COUNT(*) FROM nomination_votes v WHERE v.nomination_id = n.id) AS votes,
                      EXISTS (SELECT 1 FROM nomination_votes v
                              WHERE v.nomination_id = n.id AND v.user_id = ?) AS voted
               FROM nominations n JOIN users u ON u.id = n.user_id
               ORDER BY votes DESC, n.id DESC""",
            (user_id or 0,),
        )
        return [dict(r, voted=bool(r["voted"])) for r in rows]

    def nominate(self, user_id, data: dict) -> dict:
        with self.db.tx():
            self.require(user_id, "employee")
            name = _text(data.get("ngo_name"), "NGO name", max_len=120)
            website = _text(data.get("website"), "Website", required=False, max_len=200)
            category = data.get("category") or None
            if category and category not in CATEGORIES:
                raise ServiceError("Unknown category.")
            reason = _text(data.get("reason"), "Why this NGO", max_len=600)
            nomination_id = self.db.run(
                """INSERT INTO nominations (user_id, ngo_name, website, category, reason, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (user_id, name, website, category, reason, self.now()),
            )
            self.db.run("INSERT INTO nomination_votes (nomination_id, user_id) VALUES (?, ?)", (nomination_id, user_id))
            return {"id": nomination_id, "message": f"{name} is on the nomination board. Colleagues can +1 it."}

    def vote(self, user_id, nomination_id) -> dict:
        with self.db.tx():
            self.require(user_id, "employee")
            if not self.db.value("SELECT 1 FROM nominations WHERE id = ?", (nomination_id,)):
                raise ServiceError("Nomination not found.", 404)
            self.db.run(
                "INSERT OR IGNORE INTO nomination_votes (nomination_id, user_id) VALUES (?, ?)",
                (nomination_id, user_id),
            )
            votes = self.db.value("SELECT COUNT(*) FROM nomination_votes WHERE nomination_id = ?", (nomination_id,))
            return {"votes": votes}

    def set_nomination_status(self, user_id, nomination_id, status) -> dict:
        with self.db.tx():
            self.require(user_id, "admin")
            if status not in ("open", "invited", "declined"):
                raise ServiceError("Status must be open, invited or declined.")
            if not self.db.value("SELECT 1 FROM nominations WHERE id = ?", (nomination_id,)):
                raise ServiceError("Nomination not found.", 404)
            self.db.run("UPDATE nominations SET status = ? WHERE id = ?", (status, nomination_id))
            return {"message": f"Nomination marked as {status}."}

    # -----------------------------------------------------------------------
    # charity committee
    # -----------------------------------------------------------------------

    def admin_overview(self, user_id) -> dict:
        self.require(user_id, "admin")
        ratings = self._ratings()
        pending = []
        for r in self.db.all(self._PROJECT_SQL + " WHERE p.status = 'pending' ORDER BY p.id"):
            view = self._project_view(r, ratings)
            view["tranches"] = self._tranches(r["id"], None)
            view["benchmark_per_1k"] = round(self._benchmark_mu(r["category"]) * 1000, 1)
            view["resting_bids_eur"] = eur(self.db.value(
                """SELECT COALESCE(SUM(amount_cents - filled_cents - cancelled_cents), 0)
                   FROM orders WHERE status = 'open' AND kind = 'category' AND category = ?""",
                (r["category"],),
            ))
            pending.append(view)
        listed = [self._project_view(r, ratings) for r in self.db.all(
            self._PROJECT_SQL + " WHERE p.status = 'listed' ORDER BY p.symbol"
        )]
        return {
            "pending": pending,
            "listed": listed,
            "ratings": self.ngo_ratings(ratings),
            "funder_kinds": FUNDER_KINDS,
            "nominations": self.nominations(user_id),
            "settlements": self.settlements(user_id),
            "employees": self.db.value("SELECT COUNT(*) FROM users WHERE role = 'employee'"),
            "desks": [r["desk"] for r in self.db.all(
                "SELECT DISTINCT desk FROM users WHERE role = 'employee' AND desk IS NOT NULL ORDER BY desk"
            )],
            "unsettled_eur": eur(self.db.value(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM fills WHERE settlement_id IS NULL"
            )),
            "cash": self._cash(),
            "impact_sources": IMPACT_SOURCES,
            "solar_sites": self.solar_sites(),
            "allowance": {
                "giving_pool_eur": GIVING_POOL_EUR,
                "ebit_share": GIVING_POOL_EBIT_SHARE,
                "headcount": HEADCOUNT,
                "per_employee_eur": PER_EMPLOYEE_EUR,
            },
        }

    def ngo_ratings(self, ratings: Optional[Dict[int, dict]] = None) -> List[dict]:
        """Every NGO with its grade, 3-year risk, co-funders and the reasons for the score."""
        ratings = self._ratings() if ratings is None else ratings
        return [dict(ratings[n["id"]], ngo_id=n["id"], name=n["name"], country=n["country"], status=n["status"])
                for n in self.db.all("SELECT id, name, country, status FROM ngos ORDER BY name")]

    def add_funder(self, user_id, ngo_id, data: dict) -> dict:
        """Record another institution that funds an NGO (from its annual report, IATI or 360Giving).
        The NGO's grade and prices change, so its open tranches are offered to the book again."""
        with self.db.tx():
            self.require(user_id, "admin")
            ngo = self.db.one("SELECT * FROM ngos WHERE id = ?", (ngo_id,))
            if not ngo:
                raise ServiceError("NGO not found.", 404)
            name = _text(data.get("name"), "Funder", max_len=120)
            kind = data.get("kind") or "company"
            if kind not in FUNDER_KINDS:
                raise ServiceError("Funder type must be company, foundation or public.")
            annual = to_cents(data.get("annual_eur"), "Yearly amount")
            if annual <= 0:
                raise ServiceError("The yearly amount must be positive.")
            since = _number(data.get("since"), "Since", 1900, self.clock().year, allow_none=True)
            before = self._ratings()[ngo_id]
            self.db.run(
                "INSERT INTO funders (ngo_id, name, kind, annual_cents, since, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (ngo_id, name, kind, annual, int(since) if since else None, self.now()),
            )
            after = self._ratings()[ngo_id]
            fills: List[engine.Fill] = []
            for p in self.db.all("SELECT id FROM projects WHERE ngo_id = ? AND status = 'listed'", (ngo_id,)):
                fills.extend(self._match_project_asks(p["id"]))
            filled = sum(f.amount for f in fills)
            message = (f"{ngo['name']}: {before['grade']} → {after['grade']}, risk of being gone within 3 years "
                       f"{before['pd']:.0%} → {after['pd']:.0%}.")
            if filled:
                message += f" Waiting bids filled €{filled / 100:,.2f}."
            return {"before": before["grade"], "after": after["grade"], "fills": len(fills),
                    "filled_eur": eur(filled), "message": message}

    def approve_project(self, user_id, project_id, data: dict) -> dict:
        with self.db.tx():
            self.require(user_id, "admin")
            p = self.db.one("SELECT * FROM projects WHERE id = ?", (project_id,))
            if not p:
                raise ServiceError("Project not found.", 404)
            if p["status"] != "pending":
                raise ServiceError("Only pending projects can be approved.")
            score = _number(_given(data, "score_per_unit", p["proposed_score_per_unit"]),
                            "Impact score per unit", minimum=1e-6)
            source = _given(data, "impact_source", p["impact_source"])
            if source not in IMPACT_SOURCES:
                raise ServiceError("Unknown impact source.")
            self.db.run(
                "UPDATE projects SET status = 'listed', impact_score_per_unit = ?, impact_source = ? WHERE id = ?",
                (score, source, project_id),
            )
            self.db.run("UPDATE ngos SET status = 'approved' WHERE id = ? AND status = 'pending'", (p["ngo_id"],))
            for ask in self.db.all(
                "SELECT id FROM asks WHERE project_id = ? AND status = 'pending' ORDER BY unit_price_cents, id",
                (project_id,),
            ):
                self.db.run("UPDATE asks SET status = 'open', seq = ? WHERE id = ?", (self.db.next_seq(), ask["id"]))
            fills = self._match_project_asks(project_id)
            filled = sum(f.amount for f in fills)
            message = f"{p['symbol']} is listed."
            if fills:
                message += f" {len(fills)} resting donor bid(s) filled €{filled / 100:,.2f} immediately."
            return {"symbol": p["symbol"], "fills": len(fills), "filled_eur": eur(filled), "message": message}

    def reject_project(self, user_id, project_id) -> dict:
        with self.db.tx():
            self.require(user_id, "admin")
            p = self.db.one("SELECT * FROM projects WHERE id = ?", (project_id,))
            if not p:
                raise ServiceError("Project not found.", 404)
            if p["status"] != "pending":
                raise ServiceError("Only pending projects can be rejected.")
            self.db.run("UPDATE projects SET status = 'rejected' WHERE id = ?", (project_id,))
            self.db.run("UPDATE asks SET status = 'cancelled' WHERE project_id = ?", (project_id,))
            return {"message": f"{p['symbol']} was rejected."}

    def update_impact(self, user_id, project_id, data: dict) -> dict:
        """Record a new impact measurement (e.g. from the satellite pipeline).

        Re-pricing can make resting category bids marketable, so the project's
        open tranches are offered to the book again.
        """
        with self.db.tx():
            user = self.require(user_id, "admin")
            p = self.db.one("SELECT * FROM projects WHERE id = ?", (project_id,))
            if not p:
                raise ServiceError("Project not found.", 404)
            if p["status"] == "rejected":
                raise ServiceError("This project was rejected.")
            source = _given(data, "impact_source", p["impact_source"])
            if source not in IMPACT_SOURCES:
                raise ServiceError("Unknown impact source.")
            old_score = p["impact_score_per_unit"] or p["proposed_score_per_unit"]
            score = _number(_given(data, "score_per_unit", old_score), "Impact score per unit", minimum=1e-6)
            column = "impact_score_per_unit" if p["status"] == "listed" else "proposed_score_per_unit"
            self.db.run(
                f"UPDATE projects SET {column} = ?, impact_source = ? WHERE id = ?",
                (score, source, project_id),
            )
            fills = self._match_project_asks(project_id) if p["status"] == "listed" else []
            filled = sum(f.amount for f in fills)
            summary = f"{IMPACT_SOURCES[source]}, {score:g} points per {p['unit_name']}"
            if old_score and abs(score - old_score) > 1e-9:
                summary += f" (was {old_score:g})"
            self.db.run(
                """INSERT INTO measurements (project_id, method, impact_source, score_before, score_after, summary,
                       created_by, created_at) VALUES (?, 'score', ?, ?, ?, ?, ?, ?)""",
                (project_id, source, old_score, score, summary, user["id"], self.now()),
            )
            message = f"{p['symbol']}: {summary[0].lower() + summary[1:]}."
            if filled:
                message += f" The new price filled €{filled / 100:,.2f} of resting bids."
            return {"message": message, "fills": len(fills), "filled_eur": eur(filled)}

    # -----------------------------------------------------------------------
    # solar check: are the reported panels there? (see solar.py)
    # -----------------------------------------------------------------------

    def solar_sites(self) -> List[dict]:
        """Solar projects to check, with where to look. solar/detect.py reads this list."""
        latest = {}
        for m in self.db.all("SELECT project_id, summary, created_at FROM measurements WHERE method = 'solar' ORDER BY id"):
            latest[m["project_id"]] = m
        rows = self.db.all(
            """SELECT p.id, p.symbol, p.title, p.status, p.lat, p.lon, p.solar_kwp, p.impact_source,
                      n.name AS ngo_name
               FROM projects p JOIN ngos n ON n.id = p.ngo_id
               WHERE p.solar_kwp IS NOT NULL AND p.status != 'rejected' ORDER BY p.symbol"""
        )
        return [dict(r, radius_m=solar.RADIUS_M, max_gsd_m=solar.MAX_GSD_M,
                     last_check=latest.get(r["id"], {}).get("created_at"),
                     last_result=latest.get(r["id"], {}).get("summary")) for r in rows]

    @staticmethod
    def _solar_image(img, key) -> dict:
        if not isinstance(img, dict):
            raise ServiceError(f"The {key} image is missing.")
        gsd = _number(img.get("gsd_m"), f"Resolution of the {key} image (gsd_m)", minimum=0.01)
        if gsd > solar.MAX_GSD_M:
            raise ServiceError(
                f"The {key} image has {gsd:g} m per pixel. Solar panels need {solar.MAX_GSD_M:g} m or finer: "
                "at 10 m (Sentinel-2) a whole solar home system is smaller than one pixel.")
        rows = img.get("detections")
        if not isinstance(rows, list):
            raise ServiceError(f"The {key} image needs a list of detections (it can be empty).")
        if len(rows) > MAX_DETECTIONS:
            raise ServiceError(f"The {key} image has {len(rows):,} detections, more than {MAX_DETECTIONS:,}. "
                               "Crop the image to the project site.")
        detections = []
        for i, d in enumerate(rows, 1):
            if not isinstance(d, dict):
                raise ServiceError(f"Detection {i} in the {key} image must be an object.")
            where = f"Detection {i} in the {key} image:"
            detections.append(solar.Detection(
                lat=_number(d.get("lat"), f"{where} lat", -90, 90),
                lon=_number(d.get("lon"), f"{where} lon", -180, 180),
                width_m=_number(d.get("width_m"), f"{where} width_m", 0.1, 1000),
                height_m=_number(d.get("height_m"), f"{where} height_m", 0.1, 1000),
                confidence=_number(_given(d, "confidence", 1.0), f"{where} confidence", 0, 1),
            ))
        return {"date": _iso_date(img.get("date"), f"Date of the {key} image"),
                "source": _text(img.get("source"), "Image source", required=False, max_len=120) or None,
                "gsd_m": gsd, "detections": detections}

    def _planned_score(self, project_id, current: float) -> float:
        """The score if the project delivers in full. A solar check scales the stored score, so the
        next check starts from the score before the last one, unless the committee changed it since."""
        last = self.db.one(
            "SELECT method, score_after, details FROM measurements WHERE project_id = ? ORDER BY id DESC LIMIT 1",
            (project_id,),
        )
        if last and last["method"] == "solar" and abs((last["score_after"] or 0) - current) < 1e-9:
            return json.loads(last["details"])["planned_score"]
        return current

    def solar_check(self, user_id, project_id, data: dict) -> dict:
        """Check a solar project with the detector's output (solar/detect.py).

        The project becomes satellite-measured. Its score is scaled by the share of the
        reported capacity that was found (all of it from 90%), and waiting bids that now
        accept the project fill straight away.
        """
        with self.db.tx():
            user = self.require(user_id, "admin")
            p = self.db.one("SELECT * FROM projects WHERE id = ?", (project_id,))
            if not p:
                raise ServiceError("Project not found.", 404)
            if p["status"] == "rejected":
                raise ServiceError("This project was rejected.")
            if not p["solar_kwp"]:
                raise ServiceError(f"{p['symbol']} reports no solar capacity, so there is nothing to check.")
            if p["lat"] is None or p["lon"] is None:
                raise ServiceError(f"{p['symbol']} has no coordinates, so there is no site to look at.")
            named = data.get("symbol")
            if named and named != p["symbol"]:
                raise ServiceError(f"These detections are for {named}, not {p['symbol']}.")
            images = {key: self._solar_image(data.get(key), key) for key in ("before", "after")}
            if images["before"]["date"] and images["after"]["date"] and images["before"]["date"] >= images["after"]["date"]:
                raise ServiceError("The before image must be older than the after image.")
            radius = _number(_given(data, "radius_m", solar.RADIUS_M), "Radius", 10, 5000)
            min_conf = _number(_given(data, "min_confidence", solar.MIN_CONFIDENCE), "Minimum confidence", 0, 1)
            result = solar.check(images["before"].pop("detections"), images["after"].pop("detections"),
                                 p["lat"], p["lon"], p["solar_kwp"], radius, min_conf)
            for key in ("before", "after"):
                result[key].update(images[key])

            column = "impact_score_per_unit" if p["status"] == "listed" else "proposed_score_per_unit"
            current = p[column]
            if current is None:
                raise ServiceError(f"Score {p['symbol']} before checking it.")
            planned = self._planned_score(project_id, current)
            score = round(planned * result["credit"], 4)
            self.db.run(f"UPDATE projects SET {column} = ?, impact_source = 'satellite' WHERE id = ?",
                        (score, project_id))
            fills = self._match_project_asks(project_id) if p["status"] == "listed" else []
            filled = sum(f.amount for f in fills)

            new = result["new"]
            found = (f"{new['arrays']} new solar array{'' if new['arrays'] == 1 else 's'}, "
                     f"{new['panel_m2']:,.0f} m² of panels ≈ {new['kwp']:g} kWp of the "
                     f"{p['solar_kwp']:g} kWp reported ({result['share_pct']}%)")
            summary = f"{found}: {result['verdict_label'].lower()}"
            details = dict(result, planned_score=planned,
                           model=_text(data.get("model"), "Model", required=False, max_len=120) or None)
            self.db.run(
                """INSERT INTO measurements (project_id, method, impact_source, score_before, score_after, summary,
                       details, created_by, created_at) VALUES (?, 'solar', 'satellite', ?, ?, ?, ?, ?, ?)""",
                (project_id, current, score, summary, json.dumps(details), user["id"], self.now()),
            )
            message = (f"{p['symbol']}: {found}. {result['verdict_label']}: now satellite-measured, "
                       f"{score:g} points per {p['unit_name']}")
            if abs(score - current) > 1e-9:
                message += f" (was {current:g})"
            message += "."
            if filled:
                message += f" Waiting bids filled €{filled / 100:,.2f}."
            return {"message": message, "fills": len(fills), "filled_eur": eur(filled), "check": details}

    def _measurements(self, project_id) -> List[dict]:
        """A project's measurements, newest first."""
        return [{
            "id": m["id"], "method": m["method"], "created_at": m["created_at"], "summary": m["summary"],
            "impact_source": m["impact_source"],
            "impact_source_label": IMPACT_SOURCES.get(m["impact_source"], m["impact_source"]),
            "score_before": m["score_before"], "score_after": m["score_after"],
            "solar": json.loads(m["details"]) if m["method"] == "solar" and m["details"] else None,
        } for m in self.db.all("SELECT * FROM measurements WHERE project_id = ? ORDER BY id DESC", (project_id,))]

    def distribute_profit_pool(self, user_id, per_employee=None, memo=None) -> dict:
        """Credit every employee the same profit-share allowance.

        Defaults to PER_EMPLOYEE_EUR: the firm's giving pool divided by its headcount.
        """
        with self.db.tx():
            self.require(user_id, "admin")
            per = to_cents(PER_EMPLOYEE_EUR if per_employee in (None, "") else per_employee, "Amount per employee")
            if per <= 0:
                raise ServiceError("The amount per employee must be positive.")
            employees = self.db.all("SELECT id FROM users WHERE role = 'employee' ORDER BY id")
            if not employees:
                raise ServiceError("There are no employees yet.")
            memo = _text(memo, "Memo", required=False, max_len=120) or "Profit share"
            now = self.now()
            for e in employees:
                self.db.run(
                    "INSERT INTO credits (user_id, source, amount_cents, memo, created_at) VALUES (?, 'profit_share', ?, ?, ?)",
                    (e["id"], per, memo, now),
                )
            total = per * len(employees)
            return {
                "employees": len(employees), "per_employee_eur": eur(per), "total_eur": eur(total),
                "message": f"Credited €{per / 100:,.2f} to each of {len(employees)} employees (€{total / 100:,.2f} in total).",
            }

    def import_charity_day(self, user_id, text=None, memo=None) -> dict:
        """Credit charity-day PnL. One line per entry, `identifier,pnl_eur`:
        a user handle or name, `desk:<desk>` (split equally inside the desk) or
        `all` (split across everyone). Losses are not deducted."""
        with self.db.tx():
            self.require(user_id, "admin")
            employees = self.db.all("SELECT id, handle, name, desk FROM users WHERE role = 'employee' ORDER BY id")
            by_handle = {e["handle"].lower(): e for e in employees}
            by_name = {e["name"].lower(): e for e in employees}
            credits: Dict[int, int] = {}
            skipped, unknown, accepted = [], [], 0
            for raw in (text or "").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [p.strip() for p in re.split(r"[,;\t]", line)]
                if len(parts) != 2 or not parts[0]:
                    unknown.append(line)
                    continue
                ident, value = parts
                try:
                    cents = to_cents(value.replace("€", "").replace(" ", "").replace("_", ""))
                except ServiceError:
                    if ident.lower() not in ("handle", "name", "desk", "identifier", "who"):
                        unknown.append(line)
                    continue
                if cents <= 0:
                    skipped.append(line)
                    continue
                key = ident.lower()
                if key in ("all", "firm", "everyone"):
                    members = employees
                elif key.startswith("desk:"):
                    desk = key.split(":", 1)[1].strip()
                    members = [e for e in employees if (e["desk"] or "").lower() == desk]
                else:
                    match = by_handle.get(key) or by_name.get(key)
                    members = [match] if match else []
                if not members:
                    unknown.append(line)
                    continue
                share, extra = divmod(cents, len(members))
                for i, m in enumerate(members):
                    credits[m["id"]] = credits.get(m["id"], 0) + share + (1 if i < extra else 0)
                accepted += 1
            if not credits:
                raise ServiceError("No valid lines. Use `handle,pnl`, `desk:<desk>,pnl` or `all,pnl` (plain numbers).")
            memo = _text(memo, "Memo", required=False, max_len=120) or "Trading for Charity day"
            now = self.now()
            for uid, cents in credits.items():
                self.db.run(
                    "INSERT INTO credits (user_id, source, amount_cents, memo, created_at) VALUES (?, 'charity_day', ?, ?, ?)",
                    (uid, cents, memo, now),
                )
            names = {e["id"]: e for e in employees}
            total = sum(credits.values())
            return {
                "total_eur": eur(total),
                "employees": len(credits),
                "lines": accepted,
                "skipped": skipped,
                "unknown": unknown,
                "credited": sorted(({"name": names[uid]["name"], "desk": names[uid]["desk"], "amount": eur(c)}
                                    for uid, c in credits.items()), key=lambda r: -r["amount"]),
                "message": f"Credited €{total / 100:,.2f} of charity-day PnL to {len(credits)} employees.",
            }

    def settle(self, user_id) -> dict:
        with self.db.tx():
            self.require(user_id, "admin")
            total = self.db.value("SELECT COALESCE(SUM(amount_cents), 0) FROM fills WHERE settlement_id IS NULL")
            if not total:
                raise ServiceError("There is nothing to settle yet.")
            settlement_id = self.db.run(
                "INSERT INTO settlements (total_cents, created_by, created_at) VALUES (?, ?, ?)",
                (total, user_id, self.now()),
            )
            self.db.run("UPDATE fills SET settlement_id = ? WHERE settlement_id IS NULL", (settlement_id,))
            payouts = self._payouts(settlement_id)
            ngos = len({p["ngo_name"] for p in payouts})
            return {
                "settlement_id": settlement_id, "total_eur": eur(total), "payouts": payouts,
                "message": f"Settlement #{settlement_id}: €{total / 100:,.2f} to {ngos} NGOs.",
            }

    def _payouts(self, settlement_id) -> List[dict]:
        rows = self.db.all(
            """SELECT n.name AS ngo_name, n.website, p.symbol, p.title, p.unit_name,
                      SUM(f.amount_cents) AS cents,
                      SUM(CAST(f.amount_cents AS REAL) / f.unit_price_cents) AS units,
                      COUNT(*) AS fills
               FROM fills f JOIN projects p ON p.id = f.project_id JOIN ngos n ON n.id = p.ngo_id
               WHERE f.settlement_id = ? GROUP BY p.id ORDER BY n.name, p.symbol""",
            (settlement_id,),
        )
        return [{
            "ngo_name": r["ngo_name"], "website": r["website"], "symbol": r["symbol"], "title": r["title"],
            "amount": eur(r["cents"]), "units": round(r["units"], 3), "unit_name": r["unit_name"],
            "fills": r["fills"],
        } for r in rows]

    def settlements(self, user_id) -> List[dict]:
        self.require(user_id, "admin")
        return [{
            "id": r["id"], "created_at": r["created_at"], "total_eur": eur(r["total_cents"]), "ngos": r["ngos"],
        } for r in self.db.all(
            """SELECT s.*, (SELECT COUNT(DISTINCT p.ngo_id) FROM fills f JOIN projects p ON p.id = f.project_id
                            WHERE f.settlement_id = s.id) AS ngos
               FROM settlements s ORDER BY s.id DESC"""
        )]

    def settlement_csv(self, user_id, settlement_id) -> str:
        self.require(user_id, "admin")
        if not self.db.value("SELECT 1 FROM settlements WHERE id = ?", (settlement_id,)):
            raise ServiceError("Settlement not found.", 404)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["ngo", "website", "project", "title", "amount_eur", "units", "unit", "fills"])
        for p in self._payouts(settlement_id):
            writer.writerow([p["ngo_name"], p["website"], p["symbol"], p["title"], f"{p['amount']:.2f}",
                             p["units"], p["unit_name"], p["fills"]])
        return buf.getvalue()
