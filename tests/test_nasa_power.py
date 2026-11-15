import unittest
from datetime import date
from unittest.mock import patch

import redeye_data


class NasaPowerTests(unittest.TestCase):
    @patch("redeye_data._request_json")
    def test_daily_point_normalizes_provider_parameters(self, request_json):
        request_json.return_value = {
            "properties": {
                "parameter": {
                    "T2M": {"20261101": 29.5, "20261102": -999},
                    "RH2M": {"20261101": 78},
                },
                "parameter_units": {"T2M": "C", "RH2M": "%"},
            }
        }
        result = redeye_data.fetch_nasa_power_daily(
            23.7, 90.4, date(2026, 11, 1), date(2026, 11, 2)
        )
        self.assertEqual(result["source"], "NASA POWER Daily")
        self.assertEqual(len(result["rows"]), 2)
        self.assertEqual(result["rows"][0]["metric"], "air_temperature_mean")
        self.assertEqual(result["rows"][0]["value"], 29.5)
        self.assertEqual(result["rows"][0]["unit"], "C")
        self.assertEqual(result["rows"][1]["metric"], "relative_humidity")
        self.assertEqual(result["rows"][0]["observed_at"], "2026-11-01")
        request_json.assert_called_once()
        args, kwargs = request_json.call_args
        self.assertEqual(args[0], "https://power.larc.nasa.gov/api/temporal/daily/point")
        self.assertEqual(kwargs["params"]["time-standard"], "UTC")
        self.assertEqual(kwargs["params"]["latitude"], 23.7)
        self.assertEqual(kwargs["params"]["longitude"], 90.4)

    def test_rejects_reversed_date_range(self):
        with self.assertRaisesRegex(ValueError, "on or before"):
            redeye_data.fetch_nasa_power_daily(
                23.7, 90.4, date(2026, 11, 2), date(2026, 11, 1)
            )


if __name__ == "__main__":
    unittest.main()
