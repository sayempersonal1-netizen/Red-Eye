"""Small SQLite persistence layer for RED EYE's asset and evidence registry."""
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

DB_PATH = os.getenv("REDEYE_DB_PATH", str(Path("data") / "redeye.db"))


@contextmanager
def connect():
    path = Path(DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS assets (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            sector TEXT NOT NULL,
            asset_type TEXT NOT NULL,
            location TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            monitoring_objective TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS observations (
            id TEXT PRIMARY KEY,
            asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            observed_at TEXT NOT NULL,
            source TEXT NOT NULL,
            observation_type TEXT NOT NULL,
            finding TEXT NOT NULL,
            confidence TEXT NOT NULL,
            source_reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS scenes (
            id TEXT PRIMARY KEY,
            asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            collection TEXT NOT NULL,
            acquired_at TEXT NOT NULL,
            cloud_cover REAL,
            item_url TEXT NOT NULL,
            thumbnail_url TEXT NOT NULL DEFAULT '',
            properties_json TEXT NOT NULL DEFAULT '{}',
            discovered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(asset_id, collection, id)
        );
        CREATE INDEX IF NOT EXISTS idx_observations_asset_date ON observations(asset_id, observed_at);
        CREATE INDEX IF NOT EXISTS idx_scenes_asset_date ON scenes(asset_id, acquired_at);
        """)


def list_assets():
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT * FROM assets ORDER BY name COLLATE NOCASE")]


def add_asset(data):
    asset_id = str(uuid4())
    with connect() as db:
        db.execute(
            """INSERT INTO assets
            (id,name,sector,asset_type,location,latitude,longitude,monitoring_objective)
            VALUES (?,?,?,?,?,?,?,?)""",
            (asset_id, data["name"], data["sector"], data["asset_type"], data["location"],
             float(data["latitude"]), float(data["longitude"]), data.get("monitoring_objective", "")),
        )
    return asset_id


def delete_asset(asset_id):
    with connect() as db:
        db.execute("DELETE FROM assets WHERE id = ?", (asset_id,))


def add_observation(data):
    observation_id = str(uuid4())
    with connect() as db:
        db.execute(
            """INSERT INTO observations
            (id,asset_id,observed_at,source,observation_type,finding,confidence,source_reference)
            VALUES (?,?,?,?,?,?,?,?)""",
            (observation_id, data["asset_id"], data["observed_at"], data["source"],
             data["observation_type"], data["finding"], data["confidence"],
             data.get("source_reference", "")),
        )
    return observation_id


def list_observations(asset_id=None):
    query = """SELECT o.*, a.name AS asset_name FROM observations o
               JOIN assets a ON a.id=o.asset_id"""
    params = ()
    if asset_id:
        query += " WHERE o.asset_id=?"
        params = (asset_id,)
    query += " ORDER BY o.observed_at DESC, o.created_at DESC"
    with connect() as db:
        return [dict(row) for row in db.execute(query, params)]


def save_scenes(asset_id, items):
    rows = []
    with connect() as db:
        for item in items:
            props = item.get("properties") or {}
            assets = item.get("assets") or {}
            thumb = (assets.get("thumbnail") or {}).get("href", "")
            if not thumb:
                thumb = (assets.get("rendered_preview") or {}).get("href", "")
            item_url = next((link.get("href", "") for link in item.get("links", []) if link.get("rel") == "self"), "")
            if not item_url:
                item_url = f"https://earth-search.aws.element84.com/v1/collections/{item.get('collection','sentinel-2-l2a')}/items/{item.get('id','')}"
            acquired = props.get("datetime") or props.get("start_datetime") or ""
            cloud = props.get("eo:cloud_cover")
            try:
                cloud = float(cloud) if cloud is not None else None
            except (TypeError, ValueError):
                cloud = None
            db.execute(
                """INSERT INTO scenes
                (id,asset_id,collection,acquired_at,cloud_cover,item_url,thumbnail_url,properties_json)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(asset_id,collection,id) DO UPDATE SET
                acquired_at=excluded.acquired_at, cloud_cover=excluded.cloud_cover,
                item_url=excluded.item_url, thumbnail_url=excluded.thumbnail_url,
                properties_json=excluded.properties_json""",
                (str(item.get("id", "")), asset_id, str(item.get("collection", "")),
                 str(acquired), cloud, str(item_url), str(thumb), json.dumps(props, default=str)),
            )
            rows.append(str(item.get("id", "")))
    return rows


def list_scenes(asset_id=None, limit=500):
    query = """SELECT s.*, a.name AS asset_name FROM scenes s
               JOIN assets a ON a.id=s.asset_id"""
    params = ()
    if asset_id:
        query += " WHERE s.asset_id=?"
        params = (asset_id,)
    query += " ORDER BY s.acquired_at DESC LIMIT ?"
    params = params + (int(limit),)
    with connect() as db:
        return [dict(row) for row in db.execute(query, params)]
