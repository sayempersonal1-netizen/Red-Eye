import unittest
from datetime import date
from unittest.mock import patch, Mock

import redeye_data


class CrossSourceTests(unittest.TestCase):
    @patch("redeye_data._request_json")
    def test_weather_normalizes_daily_variables(self, request):
        request.return_value = {
            "timezone": "GMT", "elevation": 5,
            "daily": {
                "time": ["2026-01-01"],
                "temperature_2m_mean": [25.0],
                "precipitation_sum": [2.5],
                "wind_speed_10m_max": [12.0],
                "et0_fao_evapotranspiration": [3.1],
            },
        }
        result = redeye_data.fetch_historical_weather(1, 2, date(2026,1,1), date(2026,1,1))
        self.assertEqual(len(result["rows"]), 4)
        self.assertEqual(result["rows"][0]["value"], 25.0)

    @patch("redeye_data.requests.post")
    def test_osm_features_keep_source_ids(self, post):
        response = Mock()
        response.json.return_value = {"elements": [{
            "type": "node", "id": 7, "lat": 1.0, "lon": 2.0,
            "tags": {"name": "Terminal", "industrial": "port"},
        }]}
        response.raise_for_status.return_value = None
        post.return_value = response
        result = redeye_data.fetch_osm_context(1, 2, 1000)
        self.assertEqual(result["features"][0]["osm_id"], 7)
        self.assertIn("openstreetmap.org/node/7", result["features"][0]["source_url"])

    @patch("redeye_data._request_json")
    def test_fred_parses_numeric_values_and_skips_missing(self, request):
        request.return_value = {"observations": [
            {"date": "2026-01-01", "value": "75.5"},
            {"date": "2026-01-02", "value": "."},
        ]}
        result = redeye_data.fetch_fred_observations("secret", "DCOILWTICO")
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(result["rows"][0]["value"], 75.5)

    def test_fred_requires_key(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_fred_observations("")

    @patch("redeye_data._request_json")
    def test_eia_normalizes_values(self, request):
        request.return_value = {"response": {"total": "1", "data": [{
            "period": "2026-01", "sales": "12.4", "price": "8.1",
            "sales-units": "million kWh", "price-units": "cents/kWh",
            "stateid": "TX", "sectorid": "IND",
        }]}}
        result = redeye_data.fetch_eia_electricity("secret", "TX", "IND")
        self.assertEqual(len(result["rows"]), 2)
        self.assertEqual(result["rows"][1]["metric"], "price")

    def test_eia_requires_key(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_eia_electricity("")


if __name__ == "__main__":
    unittest.main()
