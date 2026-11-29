import json
import math
import os
import unittest

from app import solar
from app.db import Database
from app.seed import seed
from app.service import CATEGORIES, Service, ServiceError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fresh():
    db = Database(":memory:")
    db.init_schema()
    return db, Service(db)


class Fixture(unittest.TestCase):
    """Two employees, one admin, one NGO with one listed water project.

    The NGO has no co-funders, budget or track record on file, so it is rated CCC:
    a 25% risk of being gone within three years, priced into every point of impact.
    """

    def setUp(self):
        self.db, self.s = fresh()
        db, s = self.db, self.s
        self.ngo_id = db.run("INSERT INTO ngos (name, country, status, created_at) VALUES ('Wells Org', 'Uganda', 'approved', 'x')")
        self.admin = db.run("INSERT INTO users (handle, name, role) VALUES ('admin', 'Admin', 'admin')")
        self.anna = db.run("INSERT INTO users (handle, name, role, desk) VALUES ('anna', 'Anna', 'employee', 'Options')")
        self.ben = db.run("INSERT INTO users (handle, name, role, desk) VALUES ('ben', 'Ben', 'employee', 'Tech')")
        self.ngo_user = db.run("INSERT INTO users (handle, name, role, ngo_id) VALUES ('ngo', 'Wells Org', 'ngo', ?)", (self.ngo_id,))
        self.project = db.run(
            """INSERT INTO projects (ngo_id, symbol, title, category, country, unit_name, impact_metric,
                   impact_per_unit, impact_score_per_unit, impact_source, status, created_at)
               VALUES (?, 'WO.WELL', 'Wells', 'Water', 'Uganda', 'well', 'people', 300, 500, 'satellite', 'listed', 'x')""",
            (self.ngo_id,),
        )
        # 2 wells at EUR 5,000 and 3 more at EUR 6,000
        for price, qty in ((500_000, 2), (600_000, 3)):
            db.run(
                """INSERT INTO asks (project_id, unit_price_cents, quantity, total_cents, remaining_cents, status, seq, created_at)
                   VALUES (?, ?, ?, ?, ?, 'open', ?, 'x')""",
                (self.project, price, qty, price * qty, price * qty, db.next_seq()),
            )
        s.distribute_profit_pool(self.admin, per_employee=15_000)


class OrderTest(Fixture):
    def test_order_spends_wallet_and_walks_tranches(self):
        result = self.s.place_order(self.anna, kind="direct", project_id=self.project, amount=12_000)
        self.assertEqual(result["filled_eur"], 12_000)
        self.assertEqual(result["fills"][0]["units"], 2.333)  # 2 wells at 5k + 1/3 of a 6k well
        bal = self.s.balances(self.anna)["profit_share"]
        self.assertEqual((bal["available"], bal["donated"], bal["resting"]), (3_000, 12_000, 0))

    def test_cannot_overspend(self):
        with self.assertRaises(ServiceError):
            self.s.place_order(self.anna, kind="direct", project_id=self.project, amount=15_000.01)

    def test_resting_order_can_be_cancelled(self):
        result = self.s.place_order(self.anna, kind="category", category="Water", amount=1_000, max_impact_price=5)
        self.assertEqual(result["resting_eur"], 1_000)  # 5,000 / (500 pts x 0.75) = EUR 13.33 per point > limit
        self.assertEqual(self.s.balances(self.anna)["profit_share"]["resting"], 1_000)
        self.s.cancel_order(self.anna, result["order_id"])
        bal = self.s.balances(self.anna)["profit_share"]
        self.assertEqual((bal["available"], bal["resting"]), (15_000, 0))

    def test_roles_are_enforced(self):
        with self.assertRaises(ServiceError):
            self.s.place_order(self.ngo_user, kind="direct", project_id=self.project, amount=10)
        with self.assertRaises(ServiceError):
            self.s.settle(self.anna)


class ListingTest(Fixture):
    def test_new_listing_fills_resting_bids_that_accept_its_price(self):
        cheap = self.s.place_order(self.anna, kind="category", category="Health", amount=400, max_impact_price=9)
        picky = self.s.place_order(self.ben, kind="category", category="Health", amount=400, max_impact_price=7)
        sub = self.s.submit_project(self.ngo_user, dict(
            title="Bed nets", category="Health", country="Uganda", unit_name="net",
            impact_metric="people protected", impact_per_unit=1.8, unit_price=4.5, quantity=1000))
        result = self.s.approve_project(self.admin, sub["project_id"], {"score_per_unit": 0.72})
        self.assertEqual(result["filled_eur"], 400)  # EUR 6.25/pt list, 8.33 after the CCC risk: fills the EUR 9 bid only
        statuses = {o["id"]: o["status"] for o in self.db.all("SELECT id, status FROM orders")}
        self.assertEqual(statuses[cheap["order_id"]], "filled")
        self.assertEqual(statuses[picky["order_id"]], "open")

    def test_new_tranche_fills_direct_bid_waiting_on_sold_out_project(self):
        self.s.place_order(self.anna, kind="direct", project_id=self.project, amount=15_000)
        waiting = self.s.place_order(self.ben, kind="direct", project_id=self.project, amount=15_000)
        # total need is 2 x 5,000 + 3 x 6,000 = 28,000; Anna took 15,000
        self.assertEqual((waiting["filled_eur"], waiting["resting_eur"]), (13_000, 2_000))
        result = self.s.add_tranche(self.ngo_user, self.project, {"unit_price": 7_000, "quantity": 5})
        self.assertEqual(result["filled_eur"], 2_000)
        self.assertEqual(self.s.balances(self.ben)["profit_share"]["resting"], 0)

    def test_better_measurement_reprices_and_fills(self):
        order = self.s.place_order(self.anna, kind="category", category="Water", amount=1_000, max_impact_price=12)
        self.assertEqual(order["resting_eur"], 1_000)  # EUR 13.33/pt after risk today
        result = self.s.update_impact(self.admin, self.project, {"score_per_unit": 600})  # EUR 11.11/pt
        self.assertEqual(result["filled_eur"], 1_000)


class BudgetTest(Fixture):
    def test_profit_share_defaults_to_the_firm_allowance(self):
        result = self.s.distribute_profit_pool(self.admin)  # EUR 30M pool / 3,000 employees
        self.assertEqual((result["employees"], result["per_employee_eur"], result["total_eur"]), (2, 10_000, 20_000))
        self.assertEqual(self.s.balances(self.anna)["profit_share"]["credited"], 25_000)  # 15,000 + 10,000
        with self.assertRaises(ServiceError):
            self.s.distribute_profit_pool(self.admin, per_employee=0)

    def test_charity_day_import(self):
        result = self.s.import_charity_day(self.admin, "\n".join([
            "handle,pnl",
            "desk:Options,10000",
            "all,1000.01",
            "ben,-500",
            "nobody,10",
        ]))
        self.assertEqual(result["total_eur"], 11_000.01)
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["unknown"], ["nobody,10"])
        self.assertEqual(self.s.balances(self.anna)["charity_day"]["available"], 10_500.01)
        self.assertEqual(self.s.balances(self.ben)["charity_day"]["available"], 500)

    def test_settlement_pays_each_ngo_once(self):
        self.s.place_order(self.anna, kind="direct", project_id=self.project, amount=2_500)
        result = self.s.settle(self.admin)
        self.assertEqual(result["total_eur"], 2_500)
        self.assertIn("WO.WELL", self.s.settlement_csv(self.admin, result["settlement_id"]))
        with self.assertRaises(ServiceError):
            self.s.settle(self.admin)


class SeedInvariantsTest(unittest.TestCase):
    def setUp(self):
        self.db, self.s = fresh()
        seed(self.s)

    def test_money_is_conserved(self):
        db = self.db
        fills = db.value("SELECT SUM(amount_cents) FROM fills")
        self.assertEqual(fills, db.value("SELECT SUM(filled_cents) FROM orders"))
        self.assertEqual(fills, db.value("SELECT SUM(total_cents - remaining_cents) FROM asks"))
        for row in db.all("SELECT id FROM users WHERE role = 'employee'"):
            for wallet in self.s.balances(row["id"]).values():
                self.assertGreaterEqual(wallet["available"], 0)

    def test_every_employee_starts_with_the_allowance(self):
        for row in self.db.all("SELECT id FROM users WHERE role = 'employee'"):
            self.assertEqual(self.s.balances(row["id"])["profit_share"]["credited"], 10_000)

    def test_every_view_renders(self):
        admin = self.db.value("SELECT id FROM users WHERE role = 'admin'")
        anna = self.db.value("SELECT id FROM users WHERE handle = 'anna'")
        market = self.s.market()
        self.assertGreater(len(market["projects"]), 5)
        for p in market["projects"]:
            self.s.project(p["id"])
        self.assertFalse(self.s.impact()["empty"])
        self.assertFalse(self.s.impact(anna, scope="mine")["empty"])
        self.assertTrue(self.s.admin_overview(admin)["pending"])
        rows = self.s.preview_split()["causes"]
        self.assertEqual([c["category"] for c in rows if c["approach"] == "direct"], CATEGORIES)

    def test_units_text(self):
        from app.service import units_text
        self.assertEqual(units_text(2.333, "borehole"), "2.33 × borehole")
        self.assertEqual(units_text(0.29, "girl-year"), "29% of a girl-year")
        self.assertEqual(units_text(0.001, "hectare"), "<1% of a hectare")


class CauseSplitTest(unittest.TestCase):
    """Splitting a budget across causes, on the demo data."""

    def setUp(self):
        self.db, self.s = fresh()
        seed(self.s)
        self.anna = self.db.value("SELECT id FROM users WHERE handle = 'anna'")

    def _book(self):
        return (self.db.value("SELECT COUNT(*) FROM fills"), self.db.value("SELECT COUNT(*) FROM orders"),
                self.db.value("SELECT SUM(remaining_cents) FROM asks"))

    def test_preview_places_nothing_and_predicts_the_split(self):
        amounts = {"Water": 1_500, "Health": 500}
        before = self._book()
        preview = {c["key"]: c for c in self.s.preview_split(amounts)["causes"]}
        self.assertEqual(self._book(), before)
        result = self.s.split_by_cause(self.anna, "profit_share", amounts)
        for order in result["orders"]:
            expected = preview[order["key"]]
            self.assertEqual(order["filled_eur"], expected["filled"])
            self.assertEqual([f["symbol"] for f in order["fills"]], [l["symbol"] for l in expected["lines"]])

    def test_each_cause_buys_its_best_value_first(self):
        result = self.s.split_by_cause(self.anna, "profit_share", {"Water": 500, "Education": 500})
        bought = {o["category"]: [f["symbol"] for f in o["fills"]] for o in result["orders"]}
        self.assertEqual(bought["Water"], ["CW.FIX"])      # repairs €9.28/pt beat new boreholes at €12.00/pt
        self.assertEqual(bought["Education"], ["GL.SCH"])  # scholarships €13.47/pt beat libraries at €15.70/pt
        self.assertEqual(self.db.value("SELECT COUNT(DISTINCT basket_id) FROM orders WHERE user_id = ?", (self.anna,)), 1)
        self.assertEqual(self.s.balances(self.anna)["profit_share"]["available"], 7_800)  # 8,800 - 1,000

    def test_split_checks_wallet_and_causes(self):
        for amounts in ({"Water": 9_000}, {"Space": 100}, {"Water": 0}, {"Water": 0.5}):
            with self.assertRaises(ServiceError):
                self.s.split_by_cause(self.anna, "profit_share", amounts)

    def test_impact_groups_by_cause_in_real_units(self):
        mine = self.s.impact(self.anna, scope="mine")
        self.assertEqual([c["key"] for c in mine["causes"]], ["Water"])
        water = mine["causes"][0]
        self.assertEqual((water["amount"], water["share"]), (1_200, 1.0))
        # 700/900 repairs x 250 people, 500/6,200 boreholes x 300 people
        self.assertEqual({p["symbol"]: p["natural"] for p in water["projects"]}, {"CW.FIX": 194.4, "CW.BH": 24.2})
        firm = self.s.impact()
        self.assertAlmostEqual(sum(c["share"] for c in firm["causes"]), 1.0)
        self.assertEqual(firm["total_eur"], self.s.market()["totals"]["donated_eur"])


class EvidenceTest(unittest.TestCase):
    """Risk as certainty of impact: measured, reported or estimated; plus the emergency reserve."""

    def setUp(self):
        self.db, self.s = fresh()
        seed(self.s)
        self.admin = self.db.value("SELECT id FROM users WHERE role = 'admin'")
        self.anna = self.db.value("SELECT id FROM users WHERE handle = 'anna'")

    def _project(self, symbol):
        return self.db.value("SELECT id FROM projects WHERE symbol = ?", (symbol,))

    def test_measured_only_skips_cheaper_unmeasured_projects(self):
        preview = {c["key"]: c for c in self.s.preview_split({"Water": 500}, "satellite")["causes"]}
        self.assertEqual([l["symbol"] for l in preview["Water|direct"]["lines"]], ["CW.BH"])
        self.assertEqual(preview["Water|direct"]["projects"], 1)  # CW.FIX is only NGO-reported
        result = self.s.split_by_cause(self.anna, "profit_share", {"Water": 500}, min_evidence="satellite")
        self.assertEqual([f["symbol"] for f in result["orders"][0]["fills"]], ["CW.BH"])
        with self.assertRaises(ServiceError):
            self.s.split_by_cause(self.anna, "profit_share", {"Water": 500}, min_evidence="rumour")

    def test_a_measurement_releases_money_that_waits_for_evidence(self):
        # Kofi only funds climate projects with measured impact; GB.LAND is an estimate so far.
        self.assertIn("measured only", self.s.project(self._project("GB.LAND"))["bids"][0]["limit_label"])
        result = self.s.update_impact(self.admin, self._project("GB.LAND"), {"impact_source": "satellite"})
        self.assertEqual(result["filled_eur"], 400)

    def test_emergency_reserves_fill_when_an_appeal_is_approved(self):
        waiting = self.db.value(
            "SELECT SUM(amount_cents - filled_cents) FROM orders WHERE status = 'open' AND category = 'Emergency'")
        self.assertEqual(waiting, 120_000)  # four employees keep EUR 1,200 for emergencies
        result = self.s.approve_project(self.admin, self._project("RL.FLOOD"), {})
        self.assertEqual((result["fills"], result["filled_eur"]), (4, 1_200))


class ApproachTest(unittest.TestCase):
    """Direct help versus systems change; systems change is always chosen explicitly."""

    def setUp(self):
        self.db, self.s = fresh()
        seed(self.s)
        self.anna = self.db.value("SELECT id FROM users WHERE handle = 'anna'")

    def test_best_value_means_direct_help_unless_systems_change_is_chosen(self):
        result = self.s.split_by_cause(self.anna, "profit_share", {"Water": 500, "Water|systems": 500})
        bought = {o["key"]: [f["symbol"] for f in o["fills"]] for o in result["orders"]}
        self.assertEqual(bought, {"Water|direct": ["CW.FIX"], "Water|systems": ["CW.POL"]})
        with self.assertRaises(ServiceError):
            self.s.split_by_cause(self.anna, "profit_share", {"Water|lobbying": 100})

    def test_systems_rows_only_where_such_projects_are_listed(self):
        rows = self.s.preview_split()["causes"]
        self.assertEqual({c["category"] for c in rows if c["approach"] == "systems"}, {"Water", "Education"})

    def test_impact_shows_the_mix_of_approaches(self):
        mix = {r["key"]: r["amount"] for r in self.s.impact()["approaches"]}
        self.assertEqual(mix["Systems change"], 1_000)  # Chen 600 on water policy, Lena 400 on the girls' campaign



class CoFundingTest(unittest.TestCase):
    """NGO rating from co-funding, priced into the book like credit risk."""

    def setUp(self):
        self.db, self.s = fresh()
        seed(self.s)
        self.admin = self.db.value("SELECT id FROM users WHERE role = 'admin'")
        self.anna = self.db.value("SELECT id FROM users WHERE handle = 'anna'")
        self.feeder_roads = self.db.value("SELECT id FROM ngos WHERE name = 'Feeder Roads Initiative'")

    def test_a_fragile_ngo_drops_in_the_ranking(self):
        p = {x["symbol"]: x for x in self.s.market()["projects"]}
        # Feeder Roads looks cheaper than GreenBelt on paper, but has one co-funder (CCC vs B).
        self.assertLess(p["FR.ROAD"]["list_impact_price"], p["GB.LAND"]["list_impact_price"])
        self.assertGreater(p["FR.ROAD"]["best_impact_price"], p["GB.LAND"]["best_impact_price"])
        self.assertEqual((p["FR.ROAD"]["sroi"], p["FR.ROAD"]["expected_sroi"]), (5.0, 3.75))

    def test_a_new_co_funder_lifts_the_rating_and_releases_waiting_money(self):
        result = self.s.add_funder(self.admin, self.feeder_roads,
                                   {"name": "Northwind Logistics", "kind": "company", "annual_eur": 150_000, "since": 2026})
        self.assertEqual((result["before"], result["after"]), ("CCC", "BB"))
        self.assertEqual(result["filled_eur"], 500)  # Isha's Infrastructure bid at <= EUR 12 per point

    def test_only_the_committee_records_funders(self):
        with self.assertRaises(ServiceError):
            self.s.add_funder(self.anna, self.feeder_roads, {"name": "Me", "annual_eur": 1})
        with self.assertRaises(ServiceError):
            self.s.add_funder(self.admin, self.feeder_roads, {"name": "Nobody", "annual_eur": 0})

    def test_firm_impact_reports_expected_sroi(self):
        firm = self.s.impact()
        self.assertLess(firm["expected_sroi"], firm["sroi"])
        self.assertAlmostEqual(sum(g["share"] for g in firm["grades"]), 1.0)


SITE = (-1.37, 38.01)


def solar_rows(n, east=100.0):
    """n mini-grid rows of 7.5 m x 2 m (2.25 kWp each), 4 m apart, as solar/detect.py writes them."""
    lat0, lon0 = SITE
    return [{"lat": lat0 + (60 + 4 * i) / solar.M_PER_DEG_LAT,
             "lon": lon0 + east / (solar.M_PER_DEG_LON * math.cos(math.radians(lat0))),
             "width_m": 7.5, "height_m": 2.0, "confidence": 0.9} for i in range(n)]


def solar_file(after_rows, before_rows=0, gsd=0.31, **extra):
    return dict({"symbol": "WO.SUN",
                 "before": {"date": "2024-03-01", "gsd_m": gsd, "detections": solar_rows(before_rows)},
                 "after": {"date": "2026-06-01", "gsd_m": gsd, "detections": solar_rows(after_rows)}}, **extra)


class SolarCheckTest(Fixture):
    """Wells Org also reports a 50 kWp mini-grid. The committee checks it in satellite images."""

    def setUp(self):
        super().setUp()
        self.sun = self.db.run(
            """INSERT INTO projects (ngo_id, symbol, title, category, country, lat, lon, unit_name, impact_metric,
                   impact_per_unit, impact_score_per_unit, impact_source, solar_kwp, status, created_at)
               VALUES (?, 'WO.SUN', 'Mini-grid', 'Energy', 'Uganda', ?, ?, 'connection', 'people', 5, 20,
                       'reported', 50, 'listed', 'x')""",
            (self.ngo_id, *SITE),
        )
        # EUR 200 per connection: 200 / (20 pts x 0.75) = EUR 13.33 per point for this CCC NGO
        self.db.run(
            """INSERT INTO asks (project_id, unit_price_cents, quantity, total_cents, remaining_cents, status, seq, created_at)
               VALUES (?, 20000, 100, 2000000, 2000000, 'open', ?, 'x')""",
            (self.sun, self.db.next_seq()),
        )

    def score(self):
        return self.db.one("SELECT impact_score_per_unit AS score, impact_source FROM projects WHERE id = ?", (self.sun,))

    def test_panels_found_release_money_that_waits_for_measured_impact(self):
        waiting = self.s.place_order(self.ben, kind="category", category="Energy", amount=500, min_evidence="satellite")
        self.assertEqual(waiting["resting_eur"], 500)
        result = self.s.solar_check(self.admin, self.sun, solar_file(20))  # 45 of 50 kWp
        self.assertEqual((result["check"]["verdict"], result["filled_eur"]), ("verified", 500))
        self.assertIn("Verified: now satellite-measured", result["message"])
        self.assertEqual(self.score(), {"score": 20, "impact_source": "satellite"})
        latest = self.s.project(self.sun)["measurements"][0]
        self.assertEqual((latest["method"], latest["solar"]["new"]["arrays"]), ("solar", 20))

    def test_missing_panels_make_the_impact_dearer(self):
        result = self.s.solar_check(self.admin, self.sun, solar_file(10))  # 22.5 of 50 kWp
        self.assertEqual(result["check"]["verdict"], "partial")
        self.assertEqual(self.score()["score"], 10)  # 45% found: half the score
        self.assertIn("(was 20)", result["message"])
        # EUR 15 per point bought this project before the check (13.33); now it costs 26.67.
        order = self.s.place_order(self.ben, kind="category", category="Energy", amount=300, max_impact_price=15)
        self.assertEqual(order["resting_eur"], 300)

    def test_a_new_check_starts_from_the_full_score(self):
        self.s.solar_check(self.admin, self.sun, solar_file(10))
        self.s.solar_check(self.admin, self.sun, solar_file(21))
        self.assertEqual(self.score()["score"], 20)

    def test_panels_that_were_already_there_do_not_count(self):
        result = self.s.solar_check(self.admin, self.sun, solar_file(20, before_rows=20))
        self.assertEqual((result["check"]["new"]["arrays"], result["check"]["verdict"]), (0, "missing"))

    def test_bad_input_is_refused(self):
        cases = [
            (self.admin, self.sun, solar_file(20, gsd=10)),                 # Sentinel-2 cannot see panels
            (self.admin, self.sun, solar_file(20, symbol="XX.SUN")),        # another project's file
            (self.admin, self.project, solar_file(20, symbol="WO.WELL")),   # not a solar site
            (self.anna, self.sun, solar_file(20)),                          # committee only
            (self.admin, self.sun, {"symbol": "WO.SUN", "before": {"gsd_m": 0.3, "detections": []}}),
        ]
        later = solar_file(20)
        later["before"]["date"] = "2027-01-01"
        cases.append((self.admin, self.sun, later))
        for user, project, data in cases:
            with self.assertRaises(ServiceError):
                self.s.solar_check(user, project, data)
        self.assertEqual(self.score()["impact_source"], "reported")

    def test_ngos_report_capacity_with_coordinates(self):
        form = {"title": "Clinic solar", "category": "Energy", "country": "Uganda", "unit_name": "clinic",
                "impact_metric": "patients", "impact_per_unit": 300, "unit_price": 9000, "quantity": 4,
                "solar_kwp": 24}
        with self.assertRaises(ServiceError):
            self.s.submit_project(self.ngo_user, form)
        result = self.s.submit_project(self.ngo_user, dict(form, lat=2.3, lon=32.9))
        self.assertIn(result["symbol"], [x["symbol"] for x in self.s.solar_sites()])

    def test_manual_measurements_are_logged(self):
        self.s.update_impact(self.admin, self.project, {"score_per_unit": 550})
        latest = self.s.project(self.project)["measurements"][0]
        self.assertEqual((latest["method"], latest["score_before"], latest["score_after"]), ("score", 500, 550))


class SolarDemoTest(unittest.TestCase):
    def test_the_sample_file_verifies_sunbridge_and_fills_kofis_bid(self):
        db, s = fresh()
        seed(s)
        admin = db.value("SELECT id FROM users WHERE role = 'admin'")
        grid = db.value("SELECT id FROM projects WHERE symbol = 'SB.GRID'")
        with open(os.path.join(ROOT, "solar", "samples", "SB.GRID.json"), encoding="utf-8") as fh:
            result = s.solar_check(admin, grid, json.load(fh))
        self.assertEqual((result["check"]["verdict"], result["check"]["new"]["arrays"]), ("verified", 25))
        self.assertEqual(result["filled_eur"], 500)  # Kofi funds measured Energy projects only


if __name__ == "__main__":
    unittest.main()
