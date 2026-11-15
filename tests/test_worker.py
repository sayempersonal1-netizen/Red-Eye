import unittest
from datetime import date, timedelta
from unittest.mock import patch

import redeye_worker


class WorkerTests(unittest.TestCase):
    def test_startup_job_returns_none_after_failure(self):
        with patch("redeye_worker.LOG.exception") as log_exception:
            result = redeye_worker._run_startup_job(
                "test job", lambda: (_ for _ in ()).throw(RuntimeError("temporary failure"))
            )
        self.assertIsNone(result)
        log_exception.assert_called_once()

    def test_startup_job_returns_successful_result(self):
        result = redeye_worker._run_startup_job("test job", lambda: {"ok": True})
        self.assertEqual(result, {"ok": True})

    @patch("redeye_secrets.get_secret_values", return_value=[])
    @patch("redeye_storage.init_db")
    @patch("redeye_storage.list_assets")
    @patch("redeye_storage.save_scenes")
    @patch("redeye_imagery.search_catalogue")
    @patch("redeye_raster_pipeline.collect_stac_pair")
    @patch("redeye_object_store.ObjectStore")
    @patch("redeye_worker.screen_all_assets", return_value=0)
    def test_raster_cycle_uses_public_stac_when_oauth_is_absent(
        self, screen_assets, object_store, collect, search, save_scenes, list_assets, init_db, no_secrets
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
        with patch("redeye_storage.update_worker_status"):
            result = redeye_worker.run_raster_cycle()
        self.assertEqual(result["provider"], "Earth Search public STAC")
        self.assertEqual(result["assets_processed"], 1)
        self.assertEqual(result["results"][0]["raster_product_id"], "product-1")
        collect.assert_called_once()



    @patch("redeye_worker.screen_asset_intelligence")
    def test_screen_all_assets_aggregates_alert_counts(self, screen):
        screen.side_effect = [2, 0, 1]
        assets = [{"name": "A"}, {"name": "B"}, {"name": "C"}]
        self.assertEqual(redeye_worker.screen_all_assets(assets), 3)
        self.assertEqual(screen.call_count, 3)

    @patch("redeye_worker.screen_asset_intelligence", side_effect=RuntimeError("bad record"))
    def test_screening_failure_does_not_stop_other_assets(self, screen):
        assets = [{"name": "A"}, {"name": "B"}]
        self.assertEqual(redeye_worker.screen_all_assets(assets), 0)
        self.assertEqual(screen.call_count, 2)


    @patch("redeye_secrets.get_secret_values", return_value=[])
    @patch("redeye_storage.init_db")
    @patch("redeye_storage.list_assets")
    @patch("redeye_storage.save_scenes")
    @patch("redeye_imagery.search_catalogue")
    @patch("redeye_raster_pipeline.collect_stac_pair")
    @patch("redeye_object_store.ObjectStore")
    @patch("redeye_worker.screen_all_assets", return_value=0)
    def test_raster_cycle_falls_back_to_landsat_when_sentinel_has_no_pair(
        self, screen_assets, object_store, collect, search, save_scenes, list_assets, init_db, no_secrets
    ):
        today = date.today()
        asset = {"id": "asset-2", "name": "Fallback site", "latitude": 1.0, "longitude": 2.0}
        items = [
            {"id": "old", "collection": "landsat-c2-l2",
             "properties": {"datetime": (today - timedelta(days=30)).isoformat() + "T10:00:00Z"}},
            {"id": "new", "collection": "landsat-c2-l2",
             "properties": {"datetime": today.isoformat() + "T10:00:00Z"}},
        ]
        list_assets.return_value = [asset]
        search.side_effect = [{"items": []}, {"items": items}]
        collect.return_value = {"asset": "Fallback site", "raster_product_id": "landsat-product"}
        with patch("redeye_storage.update_worker_status"):
            result = redeye_worker.run_raster_cycle()
        self.assertEqual(search.call_count, 2)
        self.assertEqual(search.call_args_list[0].kwargs["collection"], "sentinel-2-l2a")
        self.assertEqual(search.call_args_list[1].kwargs["collection"], "landsat-c2-l2")
        self.assertEqual(result["results"][0]["raster_product_id"], "landsat-product")

if __name__ == "__main__":
    unittest.main()
