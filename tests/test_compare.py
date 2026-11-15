import unittest

import numpy as np

from redeye_compare import compare_images


class ImageComparisonTests(unittest.TestCase):
    def test_identical_images_have_no_changed_pixels(self):
        image = np.zeros((64, 64, 3), dtype=np.uint8)
        result = compare_images(image, image, threshold=20, align=False)
        self.assertEqual(result["changed_pixels"], 0)
        self.assertEqual(result["changed_percent"], 0.0)

    def test_added_block_is_measured(self):
        old = np.zeros((64, 64, 3), dtype=np.uint8)
        new = old.copy()
        new[16:32, 16:32] = 255
        result = compare_images(old, new, threshold=20, align=False)
        self.assertEqual(result["changed_pixels"], 256)
        self.assertAlmostEqual(result["changed_percent"], 6.25)

    def test_different_sizes_are_resized(self):
        old = np.zeros((64, 64, 3), dtype=np.uint8)
        new = np.zeros((32, 32, 3), dtype=np.uint8)
        result = compare_images(old, new, align=False)
        self.assertEqual(result["total_pixels"], 4096)


if __name__ == "__main__":
    unittest.main()
