import unittest
import numpy as np

from affine import Affine
from rasterio.io import MemoryFile
from redeye_raster import analyze_arrays, change_geotiff_bytes, _require_qa_asset


def scene(red, green, blue, nir, swir, valid=None):
    arrays = {
        "red": np.asarray(red, dtype=np.float32),
        "green": np.asarray(green, dtype=np.float32),
        "blue": np.asarray(blue, dtype=np.float32),
        "nir": np.asarray(nir, dtype=np.float32),
        "swir": np.asarray(swir, dtype=np.float32),
    }
    shape = arrays["red"].shape
    return {"bands": arrays, "valid": np.ones(shape, bool) if valid is None else valid}


class RasterMathTests(unittest.TestCase):
    def test_identical_scenes_have_zero_index_change(self):
        values = [[0.2, 0.3], [0.4, 0.5]]
        s = scene(values, values, values, [[0.7, 0.8], [0.9, 1.0]], [[0.6, 0.7], [0.8, 0.9]])
        result = analyze_arrays(s, s)
        self.assertEqual(result["valid_pixels"], 4)
        for stats in result["indices"].values():
            self.assertAlmostEqual(stats["mean_change"], 0.0, places=6)
            self.assertEqual(stats["changed_pixels"], 0)

    def test_masks_clouds_and_counts_spectral_change(self):
        old = scene([[0.2, 0.2]], [[0.2, 0.2]], [[0.1, 0.1]], [[0.8, 0.8]], [[0.7, 0.7]])
        new = scene([[0.2, 0.4]], [[0.2, 0.4]], [[0.1, 0.2]], [[0.8, 0.3]], [[0.7, 0.2]],
                    np.array([[True, False]]))
        result = analyze_arrays(old, new, threshold=0.1)
        self.assertEqual(result["valid_pixels"], 1)
        self.assertEqual(result["valid_pixel_percent"], 50.0)

    def test_rejects_different_grids(self):
        old = scene([[0.2]], [[0.2]], [[0.1]], [[0.8]], [[0.7]])
        new = scene([[0.2, 0.2]], [[0.2, 0.2]], [[0.1, 0.1]], [[0.8, 0.8]], [[0.7, 0.7]])
        with self.assertRaises(ValueError):
            analyze_arrays(old, new)


    def test_change_geotiff_contains_three_index_bands(self):
        values = np.array([[0.2, 0.3], [0.4, 0.5]], dtype=np.float32)
        old = scene(values, values, values, values + 0.3, values + 0.2)
        new = scene(values, values, values, values + 0.4, values + 0.3)
        for item, scene_id in ((old, "old"), (new, "new")):
            item.update({
                "valid_mask": item["valid"], "scl": np.full(values.shape, 4, dtype=np.float32),
                "transform": tuple(Affine(10, 0, 500000, 0, -10, 1000000)),
                "crs": "EPSG:32631",
                "metadata": {"scene_id": scene_id, "collection": "sentinel-2-l2a"},
            })
        product = change_geotiff_bytes(old, new)
        with MemoryFile(product) as memory:
            with memory.open() as dataset:
                self.assertEqual(dataset.count, 3)
                self.assertEqual(dataset.descriptions[0], "NDVI change (current minus reference)")
                self.assertEqual(dataset.crs.to_string(), "EPSG:32631")
                self.assertEqual(dataset.read(1).shape, (2, 2))

    def test_no_common_valid_pixels_fails(self):
        old = scene([[0.2]], [[0.2]], [[0.1]], [[0.8]], [[0.7]], np.array([[False]]))
        with self.assertRaises(ValueError):
            analyze_arrays(old, old)


class RasterQualityGuardTests(unittest.TestCase):
    def test_missing_qa_asset_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "refusing an unmasked comparison"):
            _require_qa_asset({"assets": {"red": {"href": "https://example.com/red.tif"}}})

    def test_scl_asset_is_accepted(self):
        self.assertEqual(
            _require_qa_asset({"assets": {"scl": {"href": "https://example.com/scl.tif"}}}),
            ("https://example.com/scl.tif", "scl"),
        )


if __name__ == "__main__":
    unittest.main()
