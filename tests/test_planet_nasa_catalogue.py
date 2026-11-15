import unittest
from datetime import date
from unittest.mock import Mock, patch

import redeye_data


class PlanetAndNasaCatalogueTests(unittest.TestCase):
    @patch("redeye_data.requests.post")
    def test_planet_quick_search_normalizes_catalogue(self, post):
        response = Mock()
        response.json.return_value = {"features": [{"id": "scene-1", "properties": {"acquired": "2026-01-01T00:00:00Z", "cloud_cover": 0.2}}]}
        response.raise_for_status.return_value = None
        post.return_value = response
        result = redeye_data.search_planet_scenes("secret", [1, 2, 3, 4], date(2026,1,1), date(2026,1,2))
        self.assertEqual(result["items"][0]["id"], "scene-1")
        self.assertEqual(post.call_args.kwargs["auth"], ("secret", ""))

    @patch("redeye_data.requests.get")
    def test_nasa_cmr_search_uses_bearer_token(self, get):
        response = Mock()
        response.json.return_value = {"feed": {"entry": [{"producer_granule_id": "HLS.1", "time_start": "2026-01-01T00:00:00Z"}]}}
        response.raise_for_status.return_value = None
        get.return_value = response
        result = redeye_data.search_nasa_cmr_granules("token", [1, 2, 3, 4], date(2026,1,1), date(2026,1,2))
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer token")

    def test_planet_requires_key(self):
        with self.assertRaises(ValueError):
            redeye_data.search_planet_scenes("", [1,2,3,4], date(2026,1,1), date(2026,1,2))

    def test_nasa_cmr_requires_token(self):
        with self.assertRaises(ValueError):
            redeye_data.search_nasa_cmr_granules("", [1,2,3,4], date(2026,1,1), date(2026,1,2))


if __name__ == "__main__":
    unittest.main()
