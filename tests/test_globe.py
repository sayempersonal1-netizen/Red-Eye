import unittest

from redeye_globe import build_globe_figure


class GlobeTests(unittest.TestCase):
    def test_every_valid_asset_is_included_across_sector_traces(self):
        assets = [
            {"id": "1", "name": "Port", "sector": "Maritime & shipping",
             "asset_type": "Seaport", "location": "A", "latitude": 1, "longitude": 2},
            {"id": "2", "name": "Mine", "sector": "Mining & raw materials",
             "asset_type": "Open-pit mine", "location": "B", "latitude": -10, "longitude": 120},
        ]
        fig = build_globe_figure(assets)
        self.assertEqual(sum(len(trace.lat) for trace in fig.data), 2)
        self.assertEqual(fig.layout.geo.projection.type, "orthographic")
        self.assertEqual(len(fig.data), 2)

    def test_invalid_coordinates_are_excluded_and_counted(self):
        assets = [
            {"name": "Bad latitude", "sector": "Test", "latitude": 91, "longitude": 0},
            {"name": "Good", "sector": "Test", "latitude": 0, "longitude": 0},
        ]
        fig = build_globe_figure(assets)
        self.assertEqual(sum(len(trace.lat) for trace in fig.data), 1)
        self.assertEqual(fig.layout.meta["skipped_invalid_coordinates"], 1)

    def test_unknown_sectors_still_render(self):
        fig = build_globe_figure([
            {"name": "Unknown", "sector": "New sector", "latitude": 0, "longitude": 0}
        ])
        self.assertEqual(len(fig.data), 1)
        self.assertEqual(fig.data[0].name, "New sector")


if __name__ == "__main__":
    unittest.main()
