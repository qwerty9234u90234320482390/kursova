import unittest
from decimal import Decimal

from app import calculations as c


class CalculationsTest(unittest.TestCase):
    def test_totals_and_profit(self):
        inc = c.total(["100.10", "200.20"])
        exp = c.total([Decimal("50.05")])
        self.assertEqual(inc, Decimal("300.30"))
        self.assertEqual(c.net_profit(inc, exp), Decimal("250.25"))

    def test_profitability(self):
        self.assertAlmostEqual(c.profitability(Decimal("25"), Decimal("100")), 25.0)
        self.assertIsNone(c.profitability(Decimal("0"), Decimal("0")))
        self.assertLess(c.profitability(Decimal("-10"), Decimal("100")), 0)

    def test_forecast_mean(self):
        self.assertEqual(c.forecast_mean([12, 15, 9], 3), 12)
        self.assertEqual(c.forecast_mean([1, 12, 15, 9], 3), 12)
        self.assertIsNone(c.forecast_mean([1, 2], 3))
        with self.assertRaises(ValueError):
            c.forecast_mean([1], 0)

    def test_growth(self):
        self.assertAlmostEqual(c.growth_rate(120, 100), 120.0)
        self.assertAlmostEqual(c.growth_increase(120, 100), 20.0)
        self.assertIsNone(c.growth_rate(5, 0))
        self.assertIsNone(c.growth_rate(5, -3))

    def test_mape(self):
        self.assertAlmostEqual(c.mape([10, 10, 10, 20], 3), 50.0)
        self.assertIsNone(c.mape([1, 2], 3))

    def test_variation(self):
        self.assertAlmostEqual(c.std_dev([2, 4, 4, 4, 5, 5, 7, 9]), 2.0)
        self.assertAlmostEqual(c.variation([2, 4, 4, 4, 5, 5, 7, 9]), 40.0)
        self.assertIsNone(c.variation([1, -1]))
        self.assertIsNone(c.variation([]))

    def test_breakeven(self):
        be = c.breakeven(400, 300, 1000)
        self.assertAlmostEqual(be, 400 / 0.7)
        self.assertAlmostEqual(c.safety_margin(1000, be), (1000 - be) / 10)
        self.assertIsNone(c.breakeven(400, 1000, 1000))
        self.assertIsNone(c.breakeven(400, 0, 0))

    def test_investments(self):
        flows = [60, 60, 60]
        self.assertAlmostEqual(c.npv(0, 100, flows), 80.0)
        r = c.irr(100, flows)
        self.assertAlmostEqual(c.npv(r, 100, flows), 0.0, places=5)
        self.assertAlmostEqual(c.roi(100, flows), 80.0)
        self.assertLess(c.irr(100, [10, 10]), 0)  # збиткові потоки дають від'ємну IRR
        self.assertIsNone(c.irr(100, [-10, -10]))
        self.assertIsNone(c.roi(0, flows))


if __name__ == "__main__":
    unittest.main()
