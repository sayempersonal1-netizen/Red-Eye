import unittest

from redeye_oil_intelligence import analyse_price_series, build_oil_market_brief


class OilIntelligenceTests(unittest.TestCase):
    def test_price_series_calculates_observation_changes(self):
        rows = [{"observed_at": f"2026-01-{day:02d}", "value": 100 + day}
                for day in range(1, 32)]
        result = analyse_price_series(rows, "WTI")
        self.assertEqual(result["count"], 31)
        self.assertAlmostEqual(result["change_7"], ((131 / 124) - 1) * 100)
        self.assertEqual(result["momentum"], "Positive momentum")

    def test_brief_does_not_claim_physical_supply_signal(self):
        rows = [{"observed_at": f"2026-01-{day:02d}", "value": 70 + day / 10}
                for day in range(1, 32)]
        brief = build_oil_market_brief(rows, rows)
        self.assertIn("Not assessed", brief["physical_market_assessment"])
        self.assertEqual(brief["eia_observations"], 0)
        self.assertIsNotNone(brief["brent_minus_wti"])

    def test_empty_data_is_explicit(self):
        brief = build_oil_market_brief()
        self.assertIsNone(brief["wti"]["latest"])
        self.assertIn("Insufficient", brief["price_signal"])


if __name__ == "__main__":
    unittest.main()
