import unittest
from datetime import datetime, timezone, timedelta

from redeye_intelligence import assess_data_quality, build_asset_report, report_to_markdown


class IntelligenceReportTests(unittest.TestCase):
    def setUp(self):
        self.asset = {"id": "a1", "name": "Test refinery", "sector": "Oil & energy",
                      "asset_type": "Refinery", "location": "Test", "latitude": 1.0,
                      "longitude": 2.0, "monitoring_objective": "Track visible site changes"}
        self.now = datetime(2026, 11, 15, tzinfo=timezone.utc)

    def test_quality_detects_future_timestamp(self):
        future = (self.now + timedelta(days=1)).isoformat()
        result = assess_data_quality(self.asset, [{"observed_at": future, "value": 1}], [], [], self.now)
        timestamp = next(item for item in result["checks"] if item["check"] == "Timestamp integrity")
        self.assertFalse(timestamp["passed"])

    def test_report_scores_series_and_keeps_provenance(self):
        records = [{"source": "test", "metric": "count", "unit": "items",
                    "observed_at": f"2026-11-{day:02d}T00:00:00+00:00", "value": value}
                   for day, value in enumerate([10, 10, 11, 10, 10, 50], start=1)]
        report = build_asset_report(self.asset, records, [], [], self.now)
        self.assertEqual(report["counts"]["external_measurements"], 6)
        self.assertEqual(len(report["anomalies"]), 1)
        self.assertEqual(report["anomalies"][0]["source"], "test")

    def test_markdown_contains_limitations(self):
        report = build_asset_report(self.asset, [], [], [], self.now)
        text = report_to_markdown(report)
        self.assertIn("Interpretation and limitations", text)
        self.assertIn("not proof", text)

    def test_forecast_timestamps_do_not_count_as_future_observations(self):
        from datetime import timedelta
        future = (self.now + timedelta(days=2)).isoformat()
        records = [{"source": "OpenWeather Forecast", "metric": "forecast_temperature",
                    "unit": "°C", "observed_at": future, "value": 30,
                    "metadata": {"source_product": "5_day_3_hour_forecast"}}]
        result = assess_data_quality(self.asset, records, [], [], self.now)
        timestamp = next(item for item in result["checks"] if item["check"] == "Timestamp integrity")
        self.assertTrue(timestamp["passed"])
        self.assertEqual(result["latest_observation_age_days"], None)

    def test_invalid_coordinates_flagged(self):
        asset = dict(self.asset, latitude=200)
        result = assess_data_quality(asset, [], [], [], self.now)
        self.assertFalse(result["checks"][0]["passed"])


if __name__ == "__main__":
    unittest.main()
