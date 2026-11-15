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

    def test_zero_mad_nonconstant_baseline_uses_iqr_fallback(self):
        result = score_series([0, 0, 0, 1, 2, 20])
        self.assertTrue(result["ready"])
        self.assertEqual(result["scale_method"], "IQR fallback")
        self.assertTrue(result["is_anomaly"])

    def test_non_finite_and_boolean_values_are_excluded(self):
        result = score_series([1, 2, 3, 4, 5, float("nan"), float("inf"), True, 50])
        self.assertEqual(result["sample_count"], 6)
        self.assertEqual(result["latest_value"], 50)

    def test_zero_baseline_returns_undefined_percent_change(self):
        result = score_series([0, 0, 0, 0, 0, 4])
        self.assertIsNone(result["percent_from_baseline"])
        self.assertTrue(result["is_anomaly"])

    def test_invalid_threshold_is_rejected(self):
        with self.assertRaises(ValueError):
            score_series([1, 2, 3, 4, 5, 6], z_threshold=0)

    def test_invalid_minimum_baseline_is_rejected(self):
        with self.assertRaises(ValueError):
            score_series([1, 2, 3, 4, 5, 6], minimum_baseline=1)


if __name__ == "__main__":
    unittest.main()
