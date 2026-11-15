import unittest
from unittest.mock import patch

import redeye_global


class GlobalDiscoveryTests(unittest.TestCase):
    def test_global_tile_grid_is_bounded_and_covers_longitudes(self):
        tiles = redeye_global._tiles()
        self.assertGreaterEqual(len(tiles), 500)
        self.assertTrue(all(-180 <= west < east <= 180 for west, south, east, north in tiles))
        self.assertTrue(all(-90 <= south < north <= 90 for west, south, east, north in tiles))
        self.assertTrue(any(west <= 0 <= east and south <= 0 <= north
                            for west, south, east, north in tiles))

    @patch("redeye_global.storage.add_asset", return_value="new-asset")
    @patch("redeye_global.storage.list_assets", return_value=[])
    @patch("redeye_global.storage.list_global_discoveries")
    def test_promotes_named_osm_facilities_to_monitoring_targets(self, discoveries, assets, add_asset):
        discoveries.return_value = [{
            "external_id": "way/123", "name": "Example Refinery",
            "latitude": 25.0, "longitude": 50.0,
            "metadata": {
                "source_url": "https://www.openstreetmap.org/way/123",
                "tags": {"industrial": "refinery", "addr:city": "Example City"},
            },
        }]
        result = redeye_global.promote_osm_discoveries(limit=1)
        self.assertEqual(result["promoted"], 1)
        self.assertEqual(result["asset_ids"], ["new-asset"])
        payload = add_asset.call_args.args[0]
        self.assertEqual(payload["sector"], "Oil & energy")
        self.assertEqual(payload["asset_type"], "Refinery")
        self.assertIn("OpenStreetMap", payload["monitoring_objective"])
        self.assertEqual(payload["location"], "Example City")

    def test_does_not_promote_unnamed_or_unqualified_discoveries(self):
        unnamed = {
            "name": "Unnamed mapped feature", "latitude": 1, "longitude": 2,
            "metadata": {"tags": {"industrial": "refinery"}},
        }
        unqualified = {
            "name": "Cargo vessel", "latitude": 1, "longitude": 2,
            "metadata": {"tags": {"ship:type": "cargo"}},
        }
        with patch("redeye_global.storage.list_global_discoveries", return_value=[unnamed, unqualified]), \
             patch("redeye_global.storage.list_assets", return_value=[]), \
             patch("redeye_global.storage.add_asset") as add_asset:
            result = redeye_global.promote_osm_discoveries(limit=5)
        self.assertEqual(result["promoted"], 0)
        add_asset.assert_not_called()

    def test_promotes_named_tagged_facility_with_unclassified_category(self):
        discovery = {
            "external_id": "way/456", "name": "Example Infrastructure Site",
            "category": "man_made=works", "latitude": 12.0, "longitude": 34.0,
            "metadata": {"tags": {"man_made": "works"}},
        }
        with patch("redeye_global.storage.list_global_discoveries", return_value=[discovery]), \
             patch("redeye_global.storage.list_assets", return_value=[]), \
             patch("redeye_global.storage.add_asset", return_value="candidate-1") as add_asset:
            result = redeye_global.promote_osm_discoveries(limit=1)
        self.assertEqual(result["asset_ids"], ["candidate-1"])
        payload = add_asset.call_args.args[0]
        self.assertEqual(payload["sector"], "Infrastructure & environment")
        self.assertEqual(payload["asset_type"], "Mapped facility candidate")

    def test_skips_existing_target_at_same_name_and_location(self):
        discovery = {
            "name": "Existing Refinery", "latitude": 25.0, "longitude": 50.0,
            "metadata": {"tags": {"industrial": "refinery"}},
        }
        existing = [{
            "name": "Existing Refinery", "latitude": 25.001, "longitude": 50.001,
        }]
        with patch("redeye_global.storage.list_global_discoveries", return_value=[discovery]), \
             patch("redeye_global.storage.list_assets", return_value=existing), \
             patch("redeye_global.storage.add_asset") as add_asset:
            result = redeye_global.promote_osm_discoveries(limit=5)
        self.assertEqual(result["promoted"], 0)
        add_asset.assert_not_called()

    @patch("redeye_global.storage.list_global_observations", return_value=[{}])
    @patch("redeye_global.storage.list_global_discoveries", return_value=[{}])
    @patch("redeye_global.storage.set_global_scan_state")
    @patch("redeye_global.storage.init_db")
    @patch("redeye_global.collect_global_ais", return_value={"provider": "AISstream", "status": "success"})
    @patch("redeye_global.collect_global_alpha", return_value={"provider": "Alpha Vantage", "status": "success"})
    @patch("redeye_global.collect_global_fred", return_value={"provider": "FRED", "status": "success"})
    @patch("redeye_global.discover_osm_tile", return_value={"provider": "OpenStreetMap", "status": "success", "promoted_asset_ids": ["target-1"]})
    def test_global_cycle_runs_without_asset_registry(
        self, osm, fred, alpha, ais, init_db, save_state, discoveries, observations
    ):
        result = redeye_global.run_global_cycle(force=True)
        self.assertEqual([item["provider"] for item in result["results"]],
                         ["OpenStreetMap", "FRED", "Alpha Vantage", "AISstream"])
        self.assertEqual(result["discovered_entities"], 1)
        self.assertEqual(result["global_observations"], 1)
        self.assertEqual(result["promoted_asset_ids"], ["target-1"])
        self.assertEqual(result["auto_promoted"], 1)
        osm.assert_called_once()
        fred.assert_called_once()
        alpha.assert_called_once()
        ais.assert_called_once()


if __name__ == "__main__":
    unittest.main()
