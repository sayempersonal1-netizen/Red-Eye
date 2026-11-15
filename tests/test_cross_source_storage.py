import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import redeye_storage


class ExternalObservationStorageTests(unittest.TestCase):
    def test_external_observations_are_saved_and_listed(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(redeye_storage, "DB_PATH", str(Path(folder) / "redeye.db")):
                redeye_storage.init_db()
                asset_id = redeye_storage.add_asset({
                    "name": "Test facility", "sector": "Manufacturing & industry",
                    "asset_type": "Factory", "location": "Test City",
                    "latitude": 1.0, "longitude": 2.0,
                })
                rows = [{
                    "observed_at": "2026-01-01", "metric": "temperature_2m_mean",
                    "value": 27.5, "unit": "°C", "metadata": {"model": "ERA5"},
                }]
                self.assertEqual(redeye_storage.save_external_observations(
                    asset_id, "Open-Meteo", rows), 1)
                self.assertEqual(redeye_storage.save_external_observations(
                    asset_id, "Open-Meteo", rows), 1)
                saved = redeye_storage.list_external_observations(asset_id)
                self.assertEqual(len(saved), 1)
                self.assertEqual(saved[0]["value"], 27.5)
                self.assertEqual(saved[0]["metadata"]["model"], "ERA5")


if __name__ == "__main__":
    unittest.main()
