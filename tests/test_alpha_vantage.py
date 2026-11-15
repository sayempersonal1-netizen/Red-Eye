import unittest
from unittest.mock import patch

import redeye_data


class AlphaVantageCommodityTests(unittest.TestCase):
    @patch("redeye_data._request_json")
    def test_parses_commodity_history(self, request):
        request.return_value = {
            "name": "Crude Oil (WTI)", "interval": "Monthly",
            "unit": "dollars per barrel",
            "data": [{"date": "2026-01-01", "value": "72.5"},
                     {"date": "2026-02-01", "value": "."}],
        }
        result = redeye_data.fetch_alpha_vantage_commodity("secret", "WTI")
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(result["rows"][0]["value"], 72.5)
        self.assertEqual(result["rows"][0]["unit"], "dollars per barrel")

    def test_requires_key(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_alpha_vantage_commodity("")

    def test_rejects_unknown_function(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_alpha_vantage_commodity("secret", "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
