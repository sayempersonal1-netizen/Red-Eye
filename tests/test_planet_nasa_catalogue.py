import unittest
from datetime import date
from unittest.mock import Mock, patch

import redeye_data


class PlanetAndNasaCatalogueTests(unittest.TestCase):
    @patch("redeye_data.requests.get")
    def test_planet_asset_lookup_reports_download_readiness(self, get):
        response = Mock()
        response.json.return_value = {
            "ortho_analytic_4b": {
                "status": "active", "location": "https://download.example.test/scene.tif",
                "_links": {"activate": "https://api.planet.com/activate"},
            },
            "ortho_visual": {"status": "inactive", "_links": {}},
        }
        response.raise_for_status.return_value = None
        get.return_value = response
        result = redeye_data.get_planet_item_assets("secret", "scene-123")
        self.assertEqual(len(result["assets"]), 2)
        analytic = next(x for x in result["assets"] if x["asset_type"] == "ortho_analytic_4b")
        self.assertTrue(analytic["download_ready"])
        self.assertTrue(analytic["has_activation_link"])
        self.assertEqual(get.call_args.kwargs["auth"], ("secret", ""))

    @patch("redeye_data.requests.get")
    def test_planet_thumbnail_fetches_authenticated_image(self, get):
        response = Mock()
        response.content = b"fake-png-bytes"
        response.headers = {"Content-Type": "image/png"}
        response.raise_for_status.return_value = None
        get.return_value = response
        image = redeye_data.fetch_planet_thumbnail(
            "planet-secret", "https://tiles.planet.com/data/v1/item/thumb", 512
        )
        self.assertEqual(image, b"fake-png-bytes")
        self.assertEqual(get.call_args.kwargs["params"]["api_key"], "planet-secret")
        self.assertEqual(get.call_args.kwargs["params"]["width"], 512)

    def test_planet_thumbnail_requires_https_url(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_planet_thumbnail("secret", "http://not-secure.test/thumb")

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
