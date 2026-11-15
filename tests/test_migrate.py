import json
import tempfile
import unittest
from pathlib import Path

import redeye_migrate


class MigrationHelpersTests(unittest.TestCase):
    def test_source_tables_detected(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.db"
            connection = sqlite3.connect(path)
            connection.execute("CREATE TABLE assets (id TEXT)")
            connection.commit()
            self.assertIn("assets", redeye_migrate._tables(connection))
            connection.close()

    def test_raster_metadata_local_refs_remain_when_no_s3(self):
        row = {"metadata_json": json.dumps({"stored_result": {"backend": "local", "path": "/tmp/report.json"}}),
               "backend": "local", "object_key": "/tmp/report.json"}
        migrated = redeye_migrate._migrate_raster_metadata(row, "asset", None)
        self.assertEqual(json.loads(migrated["metadata_json"])["stored_result"]["backend"], "local")
        self.assertEqual(migrated["object_key"], "/tmp/report.json")


if __name__ == "__main__":
    unittest.main()
