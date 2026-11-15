import unittest

import numpy as np

from redeye_vision import ndvi, ndwi, ndbi, compare_index_layers, summarize_index


class SpectralIndexTests(unittest.TestCase):
    def test_ndvi_and_water_builtup_indices(self):
        nir = np.array([[0.8, 0.2]], dtype=np.float32)
        red = np.array([[0.2, 0.4]], dtype=np.float32)
        green = np.array([[0.2, 0.7]], dtype=np.float32)
        swir = np.array([[0.3, 0.6]], dtype=np.float32)
        self.assertAlmostEqual(float(ndvi(nir, red)[0, 0]), 0.6 / 1.0, places=5)
        self.assertAlmostEqual(float(ndwi(green, nir)[0, 1]), 0.5 / 0.9, places=5)
        self.assertAlmostEqual(float(ndbi(swir, nir)[0, 1]), 0.4 / 0.8, places=5)

    def test_zero_denominator_and_mask_become_nan(self):
        values = ndvi(np.array([[0.0, 0.8]]), np.array([[0.0, 0.2]]),
                      valid_mask=np.array([[True, False]]))
        self.assertTrue(np.isnan(values[0, 0]))
        self.assertTrue(np.isnan(values[0, 1]))

    def test_compare_index_layers_counts_directions(self):
        previous = np.array([[0.1, 0.1], [0.1, 0.1]])
        current = np.array([[0.5, -0.3], [0.12, 0.1]])
        result = compare_index_layers(previous, current, threshold=0.2)
        self.assertEqual(result["changed_pixels"], 2)
        self.assertEqual(result["positive_change_pixels"], 1)
        self.assertEqual(result["negative_change_pixels"], 1)
        self.assertEqual(result["changed_percent_of_valid_pixels"], 50.0)

    def test_shape_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            compare_index_layers(np.zeros((2, 2)), np.zeros((3, 3)))

    def test_summary_ignores_nan(self):
        result = summarize_index(np.array([[0.2, np.nan], [0.6, 0.4]]))
        self.assertEqual(result["valid_pixels"], 3)
        self.assertAlmostEqual(result["median"], 0.4)


if __name__ == "__main__":
    unittest.main()
