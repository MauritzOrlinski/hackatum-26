import unittest

from app.engine import CATEGORY, DIRECT, Ask, Bid, match_ask, match_bid


def ask(id, project, price, remaining, impact_price=None, category="Water", seq=None, evidence=0, approach="direct"):
    return Ask(
        id=id,
        project_id=project,
        category=category,
        unit_price=price,
        impact_price=price if impact_price is None else impact_price,
        remaining=remaining,
        seq=id if seq is None else seq,
        evidence=evidence,
        approach=approach,
    )


class MatchBidTest(unittest.TestCase):
    def test_direct_bid_walks_tranches_cheapest_first(self):
        asks = [ask(1, 10, 700, 1_000), ask(2, 10, 600, 500), ask(3, 11, 100, 9_999)]
        bid = Bid(id=1, kind=DIRECT, remaining=1_200, seq=9, project_id=10)
        fills = match_bid(bid, asks)
        self.assertEqual([(f.ask_id, f.amount, f.unit_price) for f in fills], [(2, 500, 600), (1, 700, 700)])
        self.assertEqual(bid.remaining, 0)
        self.assertEqual(asks[0].remaining, 300)
        self.assertEqual(asks[1].remaining, 0)
        self.assertEqual(asks[2].remaining, 9_999, "other projects are untouched")

    def test_category_bid_routes_by_impact_price_across_projects(self):
        asks = [
            ask(1, 10, 6_200, 5_000, impact_price=1_250),
            ask(2, 11, 900, 2_000, impact_price=957),
            ask(3, 12, 50, 9_000, impact_price=400, category="Health"),
        ]
        bid = Bid(id=1, kind=CATEGORY, remaining=3_000, seq=9, category="Water")
        fills = match_bid(bid, asks)
        self.assertEqual([(f.ask_id, f.amount) for f in fills], [(2, 2_000), (1, 1_000)])

    def test_category_limit_leaves_remainder_resting(self):
        asks = [ask(1, 10, 900, 2_000, impact_price=957), ask(2, 11, 6_200, 5_000, impact_price=1_250)]
        bid = Bid(id=1, kind=CATEGORY, remaining=3_000, seq=9, category="Water", max_impact_price=1_000)
        fills = match_bid(bid, asks)
        self.assertEqual([(f.ask_id, f.amount) for f in fills], [(1, 2_000)])
        self.assertEqual(bid.remaining, 1_000)

    def test_limit_below_best_ask_does_not_trade(self):
        asks = [ask(1, 10, 900, 2_000)]
        bid = Bid(id=1, kind=DIRECT, remaining=500, seq=9, project_id=10, max_unit_price=800)
        self.assertEqual(match_bid(bid, asks), [])
        self.assertEqual(bid.remaining, 500)

    def test_time_priority_at_equal_price(self):
        asks = [ask(1, 10, 500, 300, seq=5), ask(2, 11, 500, 300, seq=2)]
        bid = Bid(id=1, kind=CATEGORY, remaining=300, seq=9, category="Water")
        fills = match_bid(bid, asks)
        self.assertEqual([f.ask_id for f in fills], [2])

    def test_category_bid_can_require_measured_impact(self):
        asks = [
            ask(1, 10, 900, 2_000, impact_price=957, evidence=1),     # cheaper, only reported
            ask(2, 11, 6_200, 5_000, impact_price=1_176, evidence=2),  # measured
        ]
        bid = Bid(id=1, kind=CATEGORY, remaining=1_000, seq=9, category="Water", min_evidence=2)
        self.assertEqual([(f.ask_id, f.amount) for f in match_bid(bid, asks)], [(2, 1_000)])

    def test_category_bid_can_be_limited_to_one_approach(self):
        asks = [ask(1, 10, 900, 2_000, impact_price=900), ask(2, 11, 4_000, 9_000, impact_price=800, approach="systems")]
        direct = Bid(id=1, kind=CATEGORY, remaining=500, seq=8, category="Water", approach="direct")
        systems = Bid(id=2, kind=CATEGORY, remaining=500, seq=9, category="Water", approach="systems")
        self.assertEqual([f.ask_id for f in match_bid(direct, asks)], [1])
        self.assertEqual([f.ask_id for f in match_bid(systems, asks)], [2])

    def test_units_follow_from_price(self):
        asks = [ask(1, 10, 250, 10_000)]
        bid = Bid(id=1, kind=DIRECT, remaining=1_000, seq=1, project_id=10)
        (fill,) = match_bid(bid, asks)
        self.assertAlmostEqual(fill.units, 4.0)


class MatchAskTest(unittest.TestCase):
    def test_new_ask_fills_direct_bids_before_category_bids(self):
        bids = [
            Bid(id=1, kind=CATEGORY, remaining=400, seq=1, category="Water"),
            Bid(id=2, kind=DIRECT, remaining=300, seq=2, project_id=10),
        ]
        new = ask(7, 10, 500, 500)
        fills = match_ask(new, bids)
        self.assertEqual([(f.bid_id, f.amount) for f in fills], [(2, 300), (1, 200)])
        self.assertEqual(new.remaining, 0)
        self.assertEqual(bids[0].remaining, 200)

    def test_higher_limit_then_fifo(self):
        bids = [
            Bid(id=1, kind=CATEGORY, remaining=100, seq=1, category="Water", max_impact_price=900),
            Bid(id=2, kind=CATEGORY, remaining=100, seq=2, category="Water", max_impact_price=1_200),
            Bid(id=3, kind=CATEGORY, remaining=100, seq=3, category="Water"),
            Bid(id=4, kind=CATEGORY, remaining=100, seq=4, category="Water", max_impact_price=1_200),
        ]
        new = ask(7, 10, 500, 1_000, impact_price=800)
        fills = match_ask(new, bids)
        self.assertEqual([f.bid_id for f in fills], [3, 2, 4, 1])

    def test_bids_outside_limit_or_category_do_not_fill(self):
        bids = [
            Bid(id=1, kind=CATEGORY, remaining=100, seq=1, category="Water", max_impact_price=700),
            Bid(id=2, kind=CATEGORY, remaining=100, seq=2, category="Health"),
            Bid(id=3, kind=DIRECT, remaining=100, seq=3, project_id=99),
            Bid(id=4, kind=CATEGORY, remaining=100, seq=4, category="Water", min_evidence=2),
        ]
        new = ask(7, 10, 500, 1_000, impact_price=800, evidence=1)
        self.assertEqual(match_ask(new, bids), [])
        self.assertEqual(new.remaining, 1_000)


if __name__ == "__main__":
    unittest.main()
