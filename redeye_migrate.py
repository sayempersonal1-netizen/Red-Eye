"""One-time SQLite -> PostgreSQL/PostGIS migration for RED EYE.

Run before switching a live deployment. Existing starter assets are matched by
(name, location), and linked records are remapped to the matching destination ID.
"""
import json
import os
import sqlite3
from pathlib import Path

import redeye_storage as storage


CHILD_TABLES = {
    "observations": ("id", "asset_id", "observed_at", "source", "observation_type",
                     "finding", "confidence", "source_reference", "created_at"),
    "scenes": ("id", "asset_id", "collection", "acquired_at", "cloud_cover", "item_url",
               "thumbnail_url", "properties_json", "discovered_at"),
    "external_observations": ("id", "asset_id", "source", "observed_at", "metric", "value",
                              "unit", "metadata_json", "ingested_at"),
    "alerts": ("id", "asset_id", "source", "metric", "detected_at", "current_value",
               "baseline_value", "robust_z_score", "severity", "status", "details_json", "created_at"),
    "raster_products": ("id", "asset_id", "product_type", "observed_at", "reference_at",
                        "backend", "object_key", "metadata_json", "created_at"),
}


def _tables(connection):
    return {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def _migrate_raster_metadata(row, asset_id, object_store):
    metadata = json.loads(row.get("metadata_json") or "{}")
    if object_store and object_store.bucket:
        for key in ("stored_result", "current_object", "reference_object", "previous_object", "change_object"):
            ref = metadata.get(key)
            if not ref or ref.get("backend") != "local":
                continue
            source_path = Path(ref.get("path", ""))
            if not source_path.is_file():
                continue
            target_key = f"migrated/{asset_id}/{source_path.name}"
            metadata[key] = object_store.put_bytes(
                source_path.read_bytes(), target_key,
                "application/json" if source_path.suffix == ".json" else "image/tiff")
        report_path = Path(row.get("object_key", ""))
        if row.get("backend") == "local" and report_path.is_file():
            report_ref = object_store.put_bytes(
                report_path.read_bytes(),
                f"migrated/{asset_id}/{report_path.name}",
                "application/json" if report_path.suffix == ".json" else "application/octet-stream",
            )
            row["backend"] = report_ref["backend"]
            row["object_key"] = report_ref.get("key") or report_ref.get("path")
    row["metadata_json"] = json.dumps(metadata, sort_keys=True, default=str)
    return row


def migrate(sqlite_path=None):
    source_path = Path(sqlite_path or os.getenv("REDEYE_SQLITE_SOURCE", "data/redeye.db"))
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite source database not found: {source_path}")
    if not storage.DATABASE_URL:
        raise RuntimeError("Set DATABASE_URL to the destination PostgreSQL database.")
    storage.init_db()
    source = sqlite3.connect(source_path)
    source.row_factory = sqlite3.Row
    available = _tables(source)
    import psycopg
    from psycopg.rows import dict_row
    target = psycopg.connect(storage.DATABASE_URL, row_factory=dict_row)
    object_store = None
    try:
        try:
            from redeye_object_store import ObjectStore
            candidate = ObjectStore()
            if candidate.bucket:
                object_store = candidate
        except Exception:
            object_store = None
        counts = {name: 0 for name in ("assets", *CHILD_TABLES)}
        asset_map = {}
        with target.transaction():
            for asset in source.execute("SELECT * FROM assets").fetchall():
                existing = target.execute(
                    "SELECT id FROM assets WHERE name=%s AND location=%s LIMIT 1",
                    (asset["name"], asset["location"])).fetchone()
                if existing:
                    target_id = existing["id"]
                    target.execute(
                        """UPDATE assets SET sector=%s,asset_type=%s,latitude=%s,longitude=%s,
                        monitoring_objective=%s WHERE id=%s""",
                        (asset["sector"], asset["asset_type"], asset["latitude"],
                         asset["longitude"], asset["monitoring_objective"], target_id))
                else:
                    target_id = asset["id"]
                    target.execute(
                        """INSERT INTO assets
                        (id,name,sector,asset_type,location,latitude,longitude,
                         monitoring_objective,created_at)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT DO NOTHING""",
                        (asset["id"], asset["name"], asset["sector"], asset["asset_type"],
                         asset["location"], asset["latitude"], asset["longitude"],
                         asset["monitoring_objective"], asset["created_at"]))
                    counts["assets"] += 1
                asset_map[asset["id"]] = target_id

            for table, columns in CHILD_TABLES.items():
                if table not in available:
                    continue
                placeholders = ",".join(["%s"] * len(columns))
                column_sql = ",".join(columns)
                for record in source.execute(f"SELECT {column_sql} FROM {table}").fetchall():
                    row = dict(record)
                    row["asset_id"] = asset_map.get(row["asset_id"], row["asset_id"])
                    if table == "raster_products":
                        row = _migrate_raster_metadata(row, row["asset_id"], object_store)
                    values = [row.get(column) for column in columns]
                    result = target.execute(
                        f"INSERT INTO {table} ({column_sql}) VALUES ({placeholders}) ON CONFLICT DO NOTHING",
                        values)
                    counts[table] += result.rowcount
        return {"source": str(source_path), "destination": "PostgreSQL/PostGIS",
                "object_store_migration": bool(object_store), "migrated": counts}
    finally:
        target.close()
        source.close()


if __name__ == "__main__":
    result = migrate()
    print(json.dumps(result, indent=2))
