import unittest
from datetime import date
from unittest.mock import Mock, patch

import redeye_raster_pipeline as pipeline


class RasterPipelineTests(unittest.TestCase):
    @patch("redeye_raster_pipeline.sentinelhub.access_token")
    def test_token_tries_credential_pairs(self, token):
        token.side_effect = [PermissionError(), "good-token"]
        class Secrets:
            def get_secret_values(self, key):
                return {"SENTINEL_HUB_CLIENT_ID": ["id1", "id2"],
                        "SENTINEL_HUB_CLIENT_SECRET": ["secret"]}[key]
        self.assertEqual(pipeline._token(Secrets()), "good-token")
        self.assertEqual(token.call_count, 2)

    @patch("redeye_raster_pipeline.raster.fetch_multispectral")
    def test_latest_usable_fallback(self, fetch):
        good = {"metadata": {"valid_pixel_fraction": 0.5}}
        fetch.side_effect = [LookupError(), good]
        result = pipeline._fetch_usable("token", [0,0,1,1], date(2026, 11, 15), 3, 40, 64, 64)
        self.assertEqual(result["metadata"]["requested_date_fallback_days"], 5)
        self.assertEqual(fetch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
