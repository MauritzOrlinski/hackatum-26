"""HTTP routes. Each handler gets (match, query, body, user_id) and returns
JSON-able data, or a `Raw` response for files such as CSV exports.

Identity is a demo persona sent as the `X-User` header (or `?as=` for plain
links). Swap this for SSO before anyone real uses it.
"""
from __future__ import annotations

import re
from typing import Callable, List, Pattern, Tuple

from .service import Service


class Raw:
    def __init__(self, body: str, content_type: str, filename: str = None):
        self.body = body
        self.content_type = content_type
        self.filename = filename


Route = Tuple[str, Pattern, Callable]


def build_routes(s: Service) -> List[Route]:
    routes: List[Route] = []

    def add(method: str, pattern: str, fn: Callable) -> None:
        routes.append((method, re.compile("^" + pattern + "$"), fn))

    def num(m, i=1) -> int:
        return int(m.group(i))

    # who am I
    add("GET", "/api/users", lambda m, q, b, u: s.users())
    add("GET", "/api/me", lambda m, q, b, u: s.me(u))

    # market data
    add("GET", "/api/market", lambda m, q, b, u: s.market())
    add("GET", r"/api/projects/(\d+)", lambda m, q, b, u: s.project(num(m)))
    add("GET", r"/api/categories/([A-Za-z]+)/book", lambda m, q, b, u: s.category_book(m.group(1)))
    add("GET", "/api/tape", lambda m, q, b, u: s.tape(limit=q.get("limit", 40)))

    # trading
    add("GET", "/api/orders", lambda m, q, b, u: s.my_orders(u))
    add("POST", "/api/orders", lambda m, q, b, u: s.place_order(
        u, source=b.get("source", "profit_share"), kind=b.get("kind", "direct"), amount=b.get("amount"),
        project_id=b.get("project_id"), category=b.get("category"),
        max_unit_price=b.get("max_unit_price"), max_impact_price=b.get("max_impact_price"),
        min_evidence=b.get("min_evidence"), approach=b.get("approach"), anonymous=bool(b.get("anonymous"))))
    add("POST", r"/api/orders/(\d+)/cancel", lambda m, q, b, u: s.cancel_order(u, num(m)))

    # giving by cause
    add("POST", "/api/portfolio/preview", lambda m, q, b, u: s.preview_split(
        b.get("amounts"), b.get("min_evidence")))
    add("POST", "/api/portfolio/split", lambda m, q, b, u: s.split_by_cause(
        u, source=b.get("source", "profit_share"), amounts=b.get("amounts"),
        anonymous=bool(b.get("anonymous")), min_evidence=b.get("min_evidence")))
    add("GET", "/api/impact", lambda m, q, b, u: s.impact(u, scope=q.get("scope", "firm")))

    # NGOs
    add("GET", "/api/ngos/ratings", lambda m, q, b, u: s.ngo_ratings())
    add("GET", "/api/solar/sites", lambda m, q, b, u: s.solar_sites())
    add("POST", "/api/ngos/register", lambda m, q, b, u: s.register_ngo(b))
    add("GET", "/api/ngo/projects", lambda m, q, b, u: s.ngo_projects(u))
    add("POST", "/api/projects", lambda m, q, b, u: s.submit_project(u, b))
    add("POST", r"/api/projects/(\d+)/tranches", lambda m, q, b, u: s.add_tranche(u, num(m), b))

    # employee nominations
    add("GET", "/api/nominations", lambda m, q, b, u: s.nominations(u))
    add("POST", "/api/nominations", lambda m, q, b, u: s.nominate(u, b))
    add("POST", r"/api/nominations/(\d+)/vote", lambda m, q, b, u: s.vote(u, num(m)))

    # charity committee
    add("GET", "/api/admin/overview", lambda m, q, b, u: s.admin_overview(u))
    add("POST", r"/api/admin/projects/(\d+)/approve", lambda m, q, b, u: s.approve_project(u, num(m), b))
    add("POST", r"/api/admin/projects/(\d+)/reject", lambda m, q, b, u: s.reject_project(u, num(m)))
    add("POST", r"/api/admin/projects/(\d+)/impact", lambda m, q, b, u: s.update_impact(u, num(m), b))
    add("POST", r"/api/admin/projects/(\d+)/solar", lambda m, q, b, u: s.solar_check(u, num(m), b))
    add("POST", r"/api/admin/ngos/(\d+)/funders", lambda m, q, b, u: s.add_funder(u, num(m), b))
    add("POST", "/api/admin/profit-pool", lambda m, q, b, u: s.distribute_profit_pool(
        u, per_employee=b.get("per_employee"), memo=b.get("memo")))
    add("POST", "/api/admin/charity-day", lambda m, q, b, u: s.import_charity_day(
        u, text=b.get("text"), memo=b.get("memo")))
    add("POST", "/api/admin/settle", lambda m, q, b, u: s.settle(u))
    add("GET", r"/api/admin/settlements/(\d+)\.csv", lambda m, q, b, u: Raw(
        s.settlement_csv(u, num(m)), "text/csv; charset=utf-8", f"payouts-{num(m)}.csv"))
    add("POST", r"/api/admin/nominations/(\d+)/status", lambda m, q, b, u: s.set_nomination_status(
        u, num(m), b.get("status")))
    return routes
