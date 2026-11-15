import unittest
from unittest.mock import Mock, patch

import redeye_pipeline


class PipelineTests(unittest.TestCase):
    def test_provider_error_redacts_raw_and_url_encoded_keys(self):
        class SecretStore:
            SUPPORTED_KEYS = {"OPENWEATHER_API_KEY": "OpenWeather"}
            @staticmethod
            def get_secret_values(name):
                return ["private/key value"] if name == "OPENWEATHER_API_KEY" else []
        exc = RuntimeError("request failed for appid=private%2Fkey+value")
        message = redeye_pipeline._safe_error(exc, SecretStore)
        self.assertNotIn("private/key value", message)
        self.assertNotIn("private%2Fkey+value", message)
        self.assertIn("[REDACTED]", message)

    def test_sector_specific_market_benchmarks(self):
        self.assertEqual(
            redeye_pipeline._market_context_for_asset({"sector": "Mining & raw materials"}),
            {"fred": "INDPRO", "eia": False, "alpha": "COPPER"},
        )
        self.assertEqual(
            redeye_pipeline._market_context_for_asset({"sector": "Agriculture & food"}),
            {"fred": "CPIAUCSL", "eia": False, "alpha": "WHEAT"},
        )
        self.assertEqual(
            redeye_pipeline._market_context_for_asset({"sector": "Oil & energy"}),
            {"fred": "DCOILWTICO", "eia": True, "alpha": "WTI"},
        )
        self.assertEqual(
            redeye_pipeline._market_context_for_asset({"sector": "Commercial & retail"}),
            {"fred": "RSAFS", "eia": False, "alpha": None},
        )
        self.assertEqual(
            redeye_pipeline._market_context_for_asset({"sector": "Manufacturing & industry"}),
            {"fred": "INDPRO", "eia": False, "alpha": "ALUMINUM"},
        )
        self.assertEqual(
            redeye_pipeline._market_context_for_asset({"asset_type": "Seaport"}),
            {"fred": "DCOILWTICO", "eia": True, "alpha": "WTI"},
        )

    def test_key_failover_uses_second_key(self):
        def operation(key):
            if key == "bad":
                raise ValueError("unauthorized")
            return "ok"
        result, slot = redeye_pipeline._try_keys(["bad", "good"], operation)
        self.assertEqual(result, "ok")
        self.assertEqual(slot, 2)

    def test_no_keys_returns_safe_error(self):
        with self.assertRaisesRegex(RuntimeError, "No credential"):
            redeye_pipeline._try_keys([], lambda key: key)


if __name__ == "__main__":
    unittest.main()
