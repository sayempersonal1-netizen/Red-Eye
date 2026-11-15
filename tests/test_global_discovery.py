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

    @patch("redeye_global.storage.list_global_observations", return_value=[{}])
    @patch("redeye_global.storage.list_global_discoveries", return_value=[{}])
    @patch("redeye_global.storage.set_global_scan_state")
    @patch("redeye_global.storage.init_db")
    @patch("redeye_global.collect_global_ais", return_value={"provider": "AISstream", "status": "success"})
    @patch("redeye_global.collect_global_alpha", return_value={"provider": "Alpha Vantage", "status": "success"})
    @patch("redeye_global.collect_global_fred", return_value={"provider": "FRED", "status": "success"})
    @patch("redeye_global.discover_osm_tile", return_value={"provider": "OpenStreetMap", "status": "success"})
    def test_global_cycle_runs_without_asset_registry(
        self, osm, fred, alpha, ais, init_db, save_state, discoveries, observations
    ):
        result = redeye_global.run_global_cycle(force=True)
        self.assertEqual([item["provider"] for item in result["results"]],
                         ["OpenStreetMap", "FRED", "Alpha Vantage", "AISstream"])
        self.assertEqual(result["discovered_entities"], 1)
        self.assertEqual(result["global_observations"], 1)
        osm.assert_called_once()
        fred.assert_called_once()
        alpha.assert_called_once()
        ais.assert_called_once()


if __name__ == "__main__":
    unittest.main()
