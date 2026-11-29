import unittest

from app.rating import Funder, expected_sroi, rate, risk_surcharge, sroi


class RatingTest(unittest.TestCase):
    def test_no_backing_is_the_riskiest_grade(self):
        r = rate([], annual_budget_eur=1_000_000, founded=2020, year=2026)
        self.assertEqual((r["grade"], r["pd"]), ("CCC", 0.25))  # 40 + 12 for six years = 52

    def test_broad_co_funding_and_track_record_rate_well(self):
        funders = [Funder("A", "company", 200_000), Funder("B", "foundation", 350_000),
                   Funder("C", "company", 120_000), Funder("D", "public", 80_000)]
        r = rate(funders, annual_budget_eur=2_500_000, founded=2009, year=2026)
        self.assertEqual(r["score"], 109)  # 40 + 40 + 9 + 20
        self.assertEqual(r["grade"], "AA")

    def test_one_dominant_funder_costs_points(self):
        spread = rate([Funder("A", "company", 100_000), Funder("B", "company", 100_000)], 1_000_000, 2016, 2026)
        lopsided = rate([Funder("A", "company", 180_000), Funder("B", "company", 20_000)], 1_000_000, 2016, 2026)
        self.assertEqual(spread["score"] - lopsided["score"], 10)

    def test_a_second_funder_can_lift_a_young_ngo(self):
        one = rate([Funder("Open Roads Fund", "foundation", 100_000)], 1_000_000, 2020, 2026)
        two = rate([Funder("Open Roads Fund", "foundation", 100_000),
                    Funder("Northwind Logistics", "company", 150_000)], 1_000_000, 2020, 2026)
        self.assertEqual((one["grade"], two["grade"]), ("CCC", "BB"))

    def test_missing_budget_or_founding_year_counts_as_zero(self):
        r = rate([Funder("A", "company", 50_000)], annual_budget_eur=None, founded=None, year=2026)
        self.assertEqual((r["coverage"], r["years"]), (0.0, 0))

    def test_returns(self):
        self.assertAlmostEqual(sroi(99, 900), 5.5)  # 99 points for EUR 900 at EUR 50 per point
        self.assertAlmostEqual(expected_sroi(5.5, 0.02), 5.39)
        self.assertAlmostEqual(risk_surcharge(0.25), 1 / 3)


if __name__ == "__main__":
    unittest.main()
