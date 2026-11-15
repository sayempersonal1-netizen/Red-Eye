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


if __name__ == "__main__":
    unittest.main()
