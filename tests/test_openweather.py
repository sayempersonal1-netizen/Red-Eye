import unittest
from unittest.mock import patch

import redeye_data


class OpenWeatherTests(unittest.TestCase):
    @patch("redeye_data._request_json")
    def test_current_weather_normalizes_observations(self, request):
        request.return_value = {
            "dt": 1794700800, "name": "Dhaka",
            "sys": {"country": "BD"},
            "weather": [{"main": "Rain", "description": "light rain"}],
            "main": {"temp": 29.5, "feels_like": 34.0, "humidity": 78, "pressure": 1004},
            "wind": {"speed": 2.5, "deg": 180},
            "clouds": {"all": 85}, "visibility": 8000,
            "rain": {"1h": 1.2},
        }
        result = redeye_data.fetch_openweather_current("secret", 23.8, 90.4)
        self.assertEqual(result["source"], "OpenWeather")
        self.assertEqual(result["metadata"]["city"], "Dhaka")
        self.assertIn("temperature", [row["metric"] for row in result["rows"]])
        self.assertEqual(next(row for row in result["rows"] if row["metric"] == "temperature")["unit"], "°C")
        self.assertIn("T", result["rows"][0]["observed_at"])
        self.assertEqual(request.call_args.args[0], "https://api.openweathermap.org/data/2.5/weather")
        self.assertEqual(request.call_args.kwargs["params"]["units"], "metric")

    @patch("redeye_data._request_json")
    def test_forecast_normalizes_three_hour_intervals(self, request):
        request.return_value = {
            "city": {"name": "Dhaka"},
            "list": [{
                "dt": 1794700800, "dt_txt": "2026-11-15 12:00:00",
                "main": {"temp": 30.0, "humidity": 70, "pressure": 1005},
                "wind": {"speed": 3.0}, "clouds": {"all": 60},
                "weather": [{"main": "Clouds", "description": "broken clouds"}],
                "rain": {"3h": 0.5},
            }],
        }
        result = redeye_data.fetch_openweather_forecast("secret", 23.8, 90.4)
        self.assertEqual(result["metadata"]["returned_intervals"], 1)
        self.assertEqual(result["rows"][0]["observed_at"], "2026-11-15 12:00:00")
        self.assertIn("forecast_temperature", [row["metric"] for row in result["rows"]])
        self.assertIn("forecast_rain_3h", [row["metric"] for row in result["rows"]])
        self.assertEqual(request.call_args.args[0], "https://api.openweathermap.org/data/2.5/forecast")

    def test_requires_api_key(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_openweather_current("", 23.8, 90.4)
        with self.assertRaises(ValueError):
            redeye_data.fetch_openweather_forecast("", 23.8, 90.4)

    def test_rejects_invalid_units(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_openweather_current("secret", 23.8, 90.4, "kelvin")


if __name__ == "__main__":
    unittest.main()
