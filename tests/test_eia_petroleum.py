import unittest
from unittest.mock import patch

import redeye_data


class EiaPetroleumTests(unittest.TestCase):
    @patch("redeye_data._request_json")
    def test_parses_wti_series(self, request):
        request.return_value = {"response": {"data": [
            {"period": "2026-01-01", "value": "74.2", "units": "dollars per barrel"}
        ]}}
        result = redeye_data.fetch_eia_series("secret", "PET.RWTC.D")
        self.assertEqual(result["rows"][0]["value"], 74.2)
        self.assertEqual(result["rows"][0]["unit"], "dollars per barrel")

    def test_rejects_unknown_series(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_eia_series("secret", "NOT-A-SERIES")


if __name__ == "__main__":
    unittest.main()
