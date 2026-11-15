import unittest
from redeye_analytics import score_series


class StatisticalBaselineTests(unittest.TestCase):
    def test_insufficient_history_is_not_scored(self):
        result = score_series([1, 2, 3])
        self.assertFalse(result["ready"])
        self.assertIsNone(result.get("robust_z_score"))

    def test_extreme_latest_value_is_flagged(self):
        result = score_series([10, 11, 10, 9, 10, 80])
        self.assertTrue(result["is_anomaly"])
        self.assertGreater(result["robust_z_score"], 3.5)

    def test_constant_baseline_handles_equal_latest(self):
        result = score_series([5, 5, 5, 5, 5, 5])
        self.assertFalse(result["is_anomaly"])
        self.assertEqual(result["robust_z_score"], 0.0)

    def test_constant_baseline_flags_departure_without_infinite_score(self):
        result = score_series([5, 5, 5, 5, 5, 8])
        self.assertTrue(result["is_anomaly"])
        self.assertIsNone(result["robust_z_score"])


if __name__ == "__main__":
    unittest.main()
