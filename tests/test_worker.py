import unittest
from datetime import date, timedelta
from unittest.mock import patch

import redeye_worker


class WorkerTests(unittest.TestCase):
    @patch("redeye_secrets.get_secret_values", return_value=[])
    @patch("redeye_storage.init_db")
    @patch("redeye_storage.list_assets")
    @patch("redeye_storage.save_scenes")
    @patch("redeye_imagery.search_catalogue")
    @patch("redeye_raster_pipeline.collect_stac_pair")
    @patch("redeye_object_store.ObjectStore")
    def test_raster_cycle_uses_public_stac_when_oauth_is_absent(
        self, object_store, collect, search, save_scenes, list_assets, init_db, no_secrets
    ):
        today = date.today()
        asset = {"id": "asset-1", "name": "Test site", "latitude": 1.0, "longitude": 2.0}
        items = [
            {"id": "old", "collection": "sentinel-2-l2a",
             "properties": {"datetime": (today - timedelta(days=30)).isoformat() + "T10:00:00Z"}},
            {"id": "new", "collection": "sentinel-2-l2a",
             "properties": {"datetime": today.isoformat() + "T10:00:00Z"}},
        ]
        list_assets.return_value = [asset]
        search.return_value = {"items": items}
        collect.return_value = {"asset": "Test site", "raster_product_id": "product-1"}
        result = redeye_worker.run_raster_cycle()
        self.assertEqual(result["provider"], "Earth Search public STAC")
        self.assertEqual(result["assets_processed"], 1)
        self.assertEqual(result["results"][0]["raster_product_id"], "product-1")
        collect.assert_called_once()


if __name__ == "__main__":
    unittest.main()
