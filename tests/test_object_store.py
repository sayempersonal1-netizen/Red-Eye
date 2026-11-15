import tempfile
import unittest
from pathlib import Path

from redeye_object_store import ObjectStore


class ObjectStoreTests(unittest.TestCase):
    def test_local_artifact_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ObjectStore(local_root=directory)
            reference = store.put_bytes(b"satellite-data", "assets/test/scene.tif", "image/tiff")
            self.assertEqual(reference["backend"], "local")
            self.assertEqual(store.get_bytes(reference), b"satellite-data")
            self.assertTrue((Path(directory) / "assets/test/scene.tif").exists())


if __name__ == "__main__":
    unittest.main()
