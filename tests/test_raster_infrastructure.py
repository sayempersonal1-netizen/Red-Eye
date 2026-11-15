import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from datetime import date
from io import BytesIO

import numpy as np
from PIL import Image
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds

import redeye_raster as raster
from redeye_object_store import ObjectStore


class RasterTests(unittest.TestCase):
    def make_geotiff(self):
        data = np.zeros((6, 32, 32), dtype=np.float32)
        data[0] = 0.2
        data[1] = 0.3
        data[2] = 0.1
        data[3] = 0.6
        data[4] = 0.25
        data[5] = 4
        data[5, :4, :] = 9
        buffer = BytesIO()
        with rasterio.open(buffer, "w", driver="GTiff", width=32, height=32,
                           count=6, dtype="float32", crs="EPSG:4326",
                           transform=from_bounds(90, 23, 91, 24, 32, 32)) as ds:
            ds.write(data)
        return buffer.getvalue()

    @patch("redeye_raster.requests.post")
    def test_fetch_masks_cloud_and_returns_reflectance(self, post):
        response = Mock(status_code=200, content=self.make_geotiff())
        post.return_value = response
        scene = raster.fetch_multispectral("token", [90, 23, 91, 24],
                                           date(2026, 11, 1), width=32, height=32)
        self.assertEqual(scene["bands"]["red"].shape, (32, 32))
        self.assertEqual(int(scene["valid_mask"].sum()), 28 * 32)
        self.assertEqual(scene["metadata"]["masked_pixel_count"], 128)
        self.assertIn("SCL", raster.EVALSCRIPT)

    def test_public_stac_cog_reprojection_scaling_and_scl_mask(self):
        with tempfile.TemporaryDirectory() as folder:
            assets = {}
            for name, raw_value in (("red", 2000), ("green", 3000), ("blue", 1000),
                                    ("nir", 6000), ("swir16", 2500)):
                path = Path(folder) / f"{name}.tif"
                with rasterio.open(path, "w", driver="GTiff", width=32, height=32,
                    count=1, dtype="uint16", crs="EPSG:4326",
                    transform=from_bounds(90, 23, 91, 24, 32, 32)) as dataset:
                    dataset.write(np.full((32, 32), raw_value, dtype=np.uint16), 1)
                assets[name] = {"href": str(path), "raster:bands": [{"scale": 0.0001, "offset": 0}]}
            qa_path = Path(folder) / "scl.tif"
            qa = np.full((32, 32), 4, dtype=np.uint8)
            qa[:4, :] = 9
            with rasterio.open(qa_path, "w", driver="GTiff", width=32, height=32,
                count=1, dtype="uint8", crs="EPSG:4326",
                transform=from_bounds(90, 23, 91, 24, 32, 32)) as dataset:
                dataset.write(qa, 1)
            assets["scl"] = {"href": str(qa_path)}
            item = {"id": "public-scene-1", "collection": "sentinel-2-l2a",
                    "properties": {"datetime": "2026-11-01T10:00:00Z", "eo:cloud_cover": 5},
                    "assets": assets}
            scene = raster.fetch_stac_scene(item, [90, 23, 91, 24], width=32, height=32)
            self.assertEqual(scene["crs"], "EPSG:3857")
            self.assertAlmostEqual(float(np.nanmedian(scene["bands"]["red"])), 0.2, places=3)
            self.assertEqual(scene["metadata"]["valid_pixel_count"], 28 * 32)
            self.assertTrue(scene["metadata"]["qa_mask_available"])

    def test_analyze_and_compare_indices(self):
        def make_scene(nir):
            bands = {"red": np.full((32, 32), 0.2), "green": np.full((32, 32), 0.3),
                     "blue": np.full((32, 32), 0.1), "nir": np.full((32, 32), nir),
                     "swir": np.full((32, 32), 0.25)}
            return {"bands": bands, "valid_mask": np.ones((32, 32), dtype=bool)}
        result = raster.compare_multispectral(make_scene(0.6), make_scene(0.3))
        self.assertIn("NDVI", result["comparisons"])
        self.assertEqual(result["comparisons"]["NDVI"]["changed_pixels"], 1024)

    def test_geotiff_export_preserves_geospatial_grid(self):
        scene = {
            "bands": {name: np.ones((8, 8), dtype=np.float32)
                      for name in ("red", "green", "blue", "nir", "swir")},
            "scl": np.full((8, 8), 4, dtype=np.float32),
            "transform": tuple(from_bounds(90, 23, 91, 24, 8, 8)),
            "crs": "EPSG:4326",
        }
        content = raster.geotiff_bytes(scene)
        with MemoryFile(content) as memory:
            with memory.open() as dataset:
                self.assertEqual(dataset.count, 6)
                self.assertEqual(dataset.crs.to_string(), "EPSG:4326")
                self.assertEqual(dataset.width, 8)
                self.assertEqual(dataset.descriptions[3], "B08 near infrared reflectance")

    def test_no_common_valid_pixels_is_not_reported_as_zero_change(self):
        def make_scene(valid):
            bands = {name: np.full((4, 4), value, dtype=np.float32)
                     for name, value in (("red", .2), ("green", .3), ("blue", .1),
                                         ("nir", .6), ("swir", .25))}
            return {"bands": bands, "valid_mask": np.full((4, 4), valid, dtype=bool)}
        with self.assertRaisesRegex(ValueError, "No common valid pixels"):
            raster.compare_multispectral(make_scene(False), make_scene(True))

    def test_object_store_local_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            store = ObjectStore(local_root=folder)
            ref = store.put_bytes(b"raster-bytes", "asset/a.tif", "image/tiff")
            self.assertEqual(store.get_bytes(ref), b"raster-bytes")


if __name__ == "__main__":
    unittest.main()
