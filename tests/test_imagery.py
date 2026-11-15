import unittest

import redeye_imagery as imagery


class ImageryTests(unittest.TestCase):
    def test_point_buffer_bbox_is_valid(self):
        bbox = imagery.point_buffer_bbox(23.8, 90.4, 5)
        self.assertEqual(len(bbox), 4)
        self.assertLess(bbox[0], 90.4)
        self.assertGreater(bbox[2], 90.4)
        self.assertLess(bbox[1], 23.8)
        self.assertGreater(bbox[3], 23.8)

    def test_scene_summary_extracts_core_metadata(self):
        item = {
            "id": "scene-x",
            "properties": {"datetime": "2026-01-01T10:00:00Z", "eo:cloud_cover": 8.2, "platform": "sentinel-2b"},
            "assets": {"thumbnail": {"href": "https://example.com/thumb.jpg"}, "red": {"href": "https://example.com/red.tif"}},
            "links": [{"rel": "self", "href": "https://example.com/item"}],
        }
        summary = imagery.scene_summary(item)
        self.assertEqual(summary["Scene ID"], "scene-x")
        self.assertEqual(summary["Cloud cover (%)"], 8.2)
        self.assertEqual(summary["Thumbnail"], "https://example.com/thumb.jpg")
        self.assertEqual(summary["Red band"], "https://example.com/red.tif")


if __name__ == "__main__":
    unittest.main()
