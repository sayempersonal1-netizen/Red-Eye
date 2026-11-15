import unittest
from datetime import datetime, timezone

from redeye_portfolio_intelligence import build_portfolio_brief


class PortfolioBriefTests(unittest.TestCase):
    def test_alerts_drive_explainable_review_priority(self):
        now = datetime(2026, 11, 15, tzinfo=timezone.utc)
        assets = [{"id": "a", "name": "Asset A", "sector": "Energy",
                   "asset_type": "Refinery", "location": "Test"}]
        alerts = {"a": [{"status": "OPEN", "severity": "HIGH"}]}
        brief = build_portfolio_brief(assets, {"a": []}, {"a": []}, {"a": []}, alerts, now)
        item = brief["review_queue"][0]
        self.assertEqual(item["review_priority_index"], 25)
        self.assertEqual(item["priority_basis"]["open_alert_points"], 25)
        self.assertTrue(brief["methodology"]["not_a_probability"])

    def test_cross_asset_anomalies_are_only_reported_when_repeated(self):
        now = datetime(2026, 11, 15, tzinfo=timezone.utc)
        assets = [
            {"id": "a", "name": "A", "sector": "Energy", "asset_type": "Refinery", "location": "X"},
            {"id": "b", "name": "B", "sector": "Energy", "asset_type": "Refinery", "location": "Y"},
        ]
        rows = [{"source": "S", "metric": "temperature", "unit": "C",
                 "observed_at": f"2026-11-{day:02d}", "value": value}
                for day, value in enumerate([1, 1, 1, 1, 1, 1, 1, 50], start=1)]
        brief = build_portfolio_brief(assets, {"a": rows, "b": rows},
                                      {"a": [], "b": []}, {"a": [], "b": []},
                                      {"a": [], "b": []}, now)
        self.assertEqual(brief["portfolio"]["assets"], 2)
        self.assertIsInstance(brief["review_queue"], list)
        self.assertEqual(brief["cross_asset_anomaly_clusters"][0]["asset_count"], 2)
        self.assertIn("source", brief["cross_asset_anomaly_clusters"][0])

    def test_same_metric_from_different_sources_is_not_clustered(self):
        now = datetime(2026, 11, 15, tzinfo=timezone.utc)
        assets = [
            {"id": "a", "name": "A", "sector": "Energy", "asset_type": "Site", "location": "X"},
            {"id": "b", "name": "B", "sector": "Energy", "asset_type": "Site", "location": "Y"},
        ]
        def series(source):
            return [{"source": source, "metric": "temperature", "unit": "C",
                     "observed_at": f"2026-11-{day:02d}", "value": value}
                    for day, value in enumerate([1, 1, 1, 1, 1, 1, 1, 50], start=1)]
        brief = build_portfolio_brief(
            assets, {"a": series("Provider A"), "b": series("Provider B")},
            {"a": [], "b": []}, {"a": [], "b": []}, {"a": [], "b": []}, now,
        )
        self.assertEqual(brief["cross_asset_anomaly_clusters"], [])


if __name__ == "__main__":
    unittest.main()
