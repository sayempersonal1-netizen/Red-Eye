import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import redeye_storage as storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp.name) / "test.db")
        self.patch = patch.object(storage, "DB_PATH", self.db_path)
        self.patch.start()
        storage.init_db()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_asset_and_observation_round_trip(self):
        asset_id = storage.add_asset({
            "name": "Test refinery", "sector": "Oil & energy",
            "asset_type": "Refinery", "location": "Test City",
            "latitude": 1.25, "longitude": 2.5,
            "monitoring_objective": "Track visible expansion",
        })
        assets = storage.list_assets()
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0]["id"], asset_id)

        storage.add_observation({
            "asset_id": asset_id, "observed_at": "2026-01-01",
            "source": "Test", "observation_type": "Baseline",
            "finding": "Test evidence", "confidence": "Medium",
            "source_reference": "https://example.com",
        })
        records = storage.list_observations(asset_id)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["asset_name"], "Test refinery")

    def test_global_observations_persist_without_registered_asset(self):
        rows = [
            {"observed_at": "2026-11-14", "metric": "WTI", "value": 71.5,
             "unit": "USD/barrel", "metadata": {"series": "WTI"}},
        ]
        self.assertEqual(storage.save_global_observations("Alpha Vantage", rows, "Global"), 1)
        self.assertEqual(storage.save_global_observations("Alpha Vantage", rows, "Global"), 1)
        saved = storage.list_global_observations(source="Alpha Vantage")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["region"], "Global")
        self.assertEqual(saved[0]["metadata"]["series"], "WTI")

    def test_global_discoveries_persist_without_registered_asset(self):
        features = [{
            "external_id": "node/123", "name": "Test Port",
            "category": "industrial=port", "latitude": 1.5, "longitude": 2.5,
            "observed_at": "2026-11-15T00:00:00Z", "region": "Test tile",
            "metadata": {"source_url": "https://www.openstreetmap.org/node/123"},
        }]
        self.assertEqual(storage.save_global_discoveries("OpenStreetMap", features), 1)
        self.assertEqual(storage.save_global_discoveries("OpenStreetMap", features), 1)
        saved = storage.list_global_discoveries(source="OpenStreetMap")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["name"], "Test Port")
        self.assertEqual(saved[0]["metadata"]["source_url"], "https://www.openstreetmap.org/node/123")

    def test_global_scan_state_round_trip(self):
        self.assertEqual(storage.get_global_scan_state("cursor", "0"), "0")
        storage.set_global_scan_state("cursor", 42)
        self.assertEqual(storage.get_global_scan_state("cursor"), "42")


    def test_raster_product_round_trip(self):
        asset_id = storage.add_asset({
            "name": "Raster test site", "sector": "Agriculture & food",
            "asset_type": "Farmland", "location": "Test field",
            "latitude": 10, "longitude": 20,
        })
        reference = {"backend": "local", "path": "data/objects/report.json"}
        metadata = {"valid_pixels": 100, "stored_result": reference}
        product = storage.save_raster_product(
            asset_id, "sentinel2_multispectral_change",
            "2026-11-15", "2026-10-16", reference, metadata,
        )
        self.assertEqual(product["backend"], "local")
        history = storage.list_raster_products(asset_id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["metadata"]["valid_pixels"], 100)

    def test_asset_delete_cascades(self):
        asset_id = storage.add_asset({
            "name": "Test port", "sector": "Maritime & shipping",
            "asset_type": "Seaport", "location": "Test Coast",
            "latitude": 0, "longitude": 0,
        })
        storage.add_observation({
            "asset_id": asset_id, "observed_at": "2026-01-01",
            "source": "Test", "observation_type": "Baseline",
            "finding": "Test evidence", "confidence": "Low",
        })
        storage.delete_asset(asset_id)
        self.assertEqual(storage.list_assets(), [])
        self.assertEqual(storage.list_observations(), [])

    def test_scene_catalogue_is_linked_to_asset(self):
        asset_id = storage.add_asset({
            "name": "Test terminal", "sector": "Oil & energy",
            "asset_type": "Oil storage terminal", "location": "Test Bay",
            "latitude": 10, "longitude": 20,
        })
        item = {
            "id": "scene-001",
            "collection": "sentinel-2-l2a",
            "properties": {"datetime": "2026-01-02T10:00:00Z", "eo:cloud_cover": 12.5},
            "assets": {"thumbnail": {"href": "https://example.com/thumb.jpg"}},
            "links": [{"rel": "self", "href": "https://example.com/item/scene-001"}],
        }
        saved = storage.save_scenes(asset_id, [item])
        self.assertEqual(saved, ["scene-001"])
        scenes = storage.list_scenes(asset_id)
        self.assertEqual(len(scenes), 1)
        self.assertEqual(scenes[0]["cloud_cover"], 12.5)
        self.assertEqual(scenes[0]["item_url"], "https://example.com/item/scene-001")



class WorkerStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp.name) / "worker.db")
        self.patch = patch.object(storage, "DB_PATH", self.db_path)
        self.patch.start()
        storage.init_db()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_worker_heartbeat_and_cycle_timestamps_round_trip(self):
        storage.update_worker_status("running", detail="Scheduler started")
        first = storage.get_worker_status()
        self.assertEqual(first["status"], "running")
        self.assertTrue(first["heartbeat_at"])
        self.assertEqual(first["detail"], "Scheduler started")

        storage.update_worker_status(
            "running",
            last_collection_at="2026-11-15T12:00:00+00:00",
            last_raster_at="2026-11-15T12:30:00+00:00",
            detail="Monitoring cycle complete",
        )
        latest = storage.get_worker_status()
        self.assertEqual(latest["last_collection_at"], "2026-11-15T12:00:00+00:00")
        self.assertEqual(latest["last_raster_at"], "2026-11-15T12:30:00+00:00")
        self.assertEqual(latest["detail"], "Monitoring cycle complete")

    def test_worker_status_is_empty_until_worker_starts(self):
        self.assertIsNone(storage.get_worker_status())


if __name__ == "__main__":
    unittest.main()

class AlertStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp.name) / "alerts.db")
        self.patch = patch.object(storage, "DB_PATH", self.db_path)
        self.patch.start()
        storage.init_db()
        self.asset_id = storage.add_asset({
            "name": "Alert test site", "sector": "Manufacturing",
            "asset_type": "Factory", "location": "Test",
            "latitude": 1, "longitude": 2,
        })

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_alerts_are_deduplicated_and_reviewable(self):
        anomaly = {
            "source": "test", "metric": "yard_count",
            "latest_timestamp": "2026-11-01T00:00:00Z",
            "latest_value": 100, "baseline_median": 10,
            "robust_z_score": 6.0,
        }
        self.assertEqual(storage.save_anomaly_alerts(self.asset_id, [anomaly]), 1)
        self.assertEqual(storage.save_anomaly_alerts(self.asset_id, [anomaly]), 0)
        alerts = storage.list_alerts(self.asset_id, status="OPEN")
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["severity"], "HIGH")
        self.assertTrue(storage.update_alert_status(alerts[0]["id"], "REVIEWED"))
        self.assertEqual(storage.list_alerts(self.asset_id, status="OPEN"), [])
        self.assertEqual(storage.list_alerts(self.asset_id, status="REVIEWED")[0]["metric"], "yard_count")

    def test_rejects_invalid_alert_status(self):
        with self.assertRaises(ValueError):
            storage.update_alert_status("unknown", "INVALID")

class PostgresCompatibilityTests(unittest.TestCase):
    def test_script_splitter_preserves_dollar_quoted_function_body(self):
        script = """CREATE TABLE demo (id TEXT);
        CREATE FUNCTION demo_fn() RETURNS trigger AS $$ BEGIN
            NEW.id := 'a;b';
            RETURN NEW;
        END; $$ LANGUAGE plpgsql;
        CREATE INDEX demo_idx ON demo(id);"""
        statements = storage._PostgresConnection._split_script(script)
        self.assertEqual(len(statements), 3)
        self.assertIn("NEW.id := 'a;b';", statements[1])

    def test_postgres_sql_adapter_translates_placeholders_and_collation(self):
        query = storage._PostgresConnection._sql(
            "SELECT * FROM assets WHERE id=? ORDER BY name COLLATE NOCASE"
        )
        self.assertEqual(query, "SELECT * FROM assets WHERE id=%s ORDER BY name")
