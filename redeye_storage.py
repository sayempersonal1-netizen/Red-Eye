"""SQLite/PostgreSQL persistence for RED EYE assets, evidence and raster products."""
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

DB_PATH = os.getenv("REDEYE_DB_PATH", str(Path("data") / "redeye.db"))
DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("REDEYE_DATABASE_URL")


def _database_url():
    if DATABASE_URL:
        return DATABASE_URL
    try:
        import streamlit as st
        return st.secrets.get("DATABASE_URL") or st.secrets.get("REDEYE_DATABASE_URL")
    except Exception:
        return None


class _PostgresConnection:
    """Small SQLite-compatible SQL facade for the existing parameterized storage methods."""
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def _sql(query):
        statement = query.replace("?", "%s")
        statement = statement.replace(" COLLATE NOCASE", "")
        ignore = statement.lstrip().upper().startswith("INSERT OR IGNORE INTO")
        if ignore:
            statement = statement.replace("INSERT OR IGNORE INTO", "INSERT INTO", 1)
            if "ON CONFLICT" not in statement.upper():
                statement = statement.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        return statement

    def execute(self, query, params=()):
        return self.connection.execute(self._sql(query), params)

    @staticmethod
    def _split_script(script):
        """Split SQL statements without breaking quoted strings or dollar-quoted PL/pgSQL."""
        statements, buffer = [], []
        single = double = False
        dollar_tag = None
        index = 0
        while index < len(script):
            if dollar_tag:
                if script.startswith(dollar_tag, index):
                    buffer.append(dollar_tag)
                    index += len(dollar_tag)
                    dollar_tag = None
                    continue
            elif not single and not double and script[index] == "$":
                end = script.find("$", index + 1)
                if end != -1:
                    tag = script[index:end + 1]
                    if tag == "$$" or (tag[1:-1].replace("_", "a").isalnum()):
                        dollar_tag = tag
                        buffer.append(tag)
                        index = end + 1
                        continue
            char = script[index]
            if not dollar_tag:
                if char == "'" and not double:
                    if single and index + 1 < len(script) and script[index + 1] == "'":
                        buffer.extend([char, script[index + 1]])
                        index += 2
                        continue
                    single = not single
                elif char == '"' and not single:
                    double = not double
                elif char == ";" and not single and not double:
                    statement = "".join(buffer).strip()
                    if statement:
                        statements.append(statement)
                    buffer = []
                    index += 1
                    continue
            buffer.append(char)
            index += 1
        tail = "".join(buffer).strip()
        if tail:
            statements.append(tail)
        return statements

    def executescript(self, script):
        for statement in self._split_script(script):
            self.connection.execute(statement)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


@contextmanager
def connect():
    database_url = _database_url()
    if database_url:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("DATABASE_URL requires psycopg[binary]. Install project requirements.") from exc
        connection = psycopg.connect(database_url, row_factory=dict_row, connect_timeout=15)
        adapter = _PostgresConnection(connection)
        try:
            yield adapter
            adapter.commit()
        except Exception:
            adapter.rollback()
            raise
        finally:
            adapter.close()
        return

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
        CREATE TABLE IF NOT EXISTS external_observations (
            id TEXT PRIMARY KEY,
            asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            metric TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            ingested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(asset_id, source, observed_at, metric, metadata_json)
        );
        CREATE INDEX IF NOT EXISTS idx_external_asset_source_date
            ON external_observations(asset_id, source, observed_at);
        CREATE TABLE IF NOT EXISTS alerts (
            id TEXT PRIMARY KEY,
            asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            metric TEXT NOT NULL,
            detected_at TEXT NOT NULL,
            current_value REAL NOT NULL,
            baseline_value REAL NOT NULL,
            robust_z_score REAL,
            severity TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(asset_id, source, metric, detected_at)
        );
        CREATE INDEX IF NOT EXISTS idx_alerts_asset_status
            ON alerts(asset_id, status, created_at);
        CREATE TABLE IF NOT EXISTS raster_products (
            id TEXT PRIMARY KEY,
            asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
            product_type TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            reference_at TEXT NOT NULL DEFAULT '',
            backend TEXT NOT NULL,
            object_key TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(asset_id, product_type, observed_at, reference_at)
        );
        CREATE INDEX IF NOT EXISTS idx_raster_products_asset_date
            ON raster_products(asset_id, observed_at);
        CREATE TABLE IF NOT EXISTS worker_status (
            id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            heartbeat_at TEXT NOT NULL,
            last_collection_at TEXT NOT NULL DEFAULT '',
            last_raster_at TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS global_observations (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            metric TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL DEFAULT '',
            region TEXT NOT NULL DEFAULT 'Global',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            ingested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source, observed_at, metric, region, metadata_json)
        );
        CREATE INDEX IF NOT EXISTS idx_global_observations_source_date
            ON global_observations(source, observed_at);
        CREATE TABLE IF NOT EXISTS global_discoveries (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            external_id TEXT NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '',
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            observed_at TEXT NOT NULL,
            region TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            ingested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source, external_id)
        );
        CREATE INDEX IF NOT EXISTS idx_global_discoveries_geo
            ON global_discoveries(latitude, longitude);
        CREATE INDEX IF NOT EXISTS idx_global_discoveries_source
            ON global_discoveries(source, observed_at);
        CREATE TABLE IF NOT EXISTS global_scan_state (
            state_key TEXT PRIMARY KEY,
            state_value TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)
        if _database_url():
            db.execute("CREATE EXTENSION IF NOT EXISTS postgis")
            db.execute("ALTER TABLE assets ADD COLUMN IF NOT EXISTS geom geometry(Point,4326)")
            db.execute("""UPDATE assets SET geom=ST_SetSRID(ST_MakePoint(longitude,latitude),4326)
                          WHERE geom IS NULL""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_assets_geom ON assets USING GIST(geom)")
            db.execute("""CREATE OR REPLACE FUNCTION redeye_sync_asset_geom() RETURNS trigger AS $$
                          BEGIN
                            NEW.geom := ST_SetSRID(ST_MakePoint(NEW.longitude,NEW.latitude),4326);
                            RETURN NEW;
                          END; $$ LANGUAGE plpgsql""")
            db.execute("DROP TRIGGER IF EXISTS trg_redeye_sync_asset_geom ON assets")
            db.execute("""CREATE TRIGGER trg_redeye_sync_asset_geom BEFORE INSERT OR UPDATE OF latitude,longitude
                          ON assets FOR EACH ROW EXECUTE FUNCTION redeye_sync_asset_geom()""")


def update_worker_status(status="running", last_collection_at=None, last_raster_at=None, detail=""):
    """Persist a lightweight heartbeat so the UI can distinguish a live worker from code that is merely present."""
    from datetime import datetime, timezone
    heartbeat = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute(
            """INSERT INTO worker_status (id,status,heartbeat_at,last_collection_at,last_raster_at,detail)
               VALUES ('main',?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 status=excluded.status,
                 heartbeat_at=excluded.heartbeat_at,
                 last_collection_at=CASE WHEN excluded.last_collection_at='' THEN worker_status.last_collection_at ELSE excluded.last_collection_at END,
                 last_raster_at=CASE WHEN excluded.last_raster_at='' THEN worker_status.last_raster_at ELSE excluded.last_raster_at END,
                 detail=excluded.detail""",
            (str(status), heartbeat, str(last_collection_at or ""), str(last_raster_at or ""), str(detail or "")),
        )


def get_worker_status():
    with connect() as db:
        row = db.execute("SELECT * FROM worker_status WHERE id='main'").fetchone()
        return dict(row) if row else None


def list_assets():
    with connect() as db:
        return [dict(row) for row in db.execute("""SELECT id,name,sector,asset_type,location,latitude,longitude,monitoring_objective,created_at FROM assets ORDER BY name COLLATE NOCASE""")]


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

def save_external_observations(asset_id, source, rows):
    """Idempotently persist normalized provider observations for one asset."""
    saved = 0
    with connect() as db:
        for row in rows:
            try:
                value = float(row["value"])
            except (KeyError, TypeError, ValueError):
                continue
            if not row.get("observed_at") or not row.get("metric"):
                continue
            metadata = json.dumps(row.get("metadata") or {}, sort_keys=True, default=str)
            db.execute(
                """INSERT INTO external_observations
                (id,asset_id,source,observed_at,metric,value,unit,metadata_json)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(asset_id,source,observed_at,metric,metadata_json)
                DO UPDATE SET value=excluded.value, unit=excluded.unit""",
                (str(uuid4()), asset_id, source, str(row["observed_at"]),
                 str(row["metric"]), value, str(row.get("unit") or ""), metadata),
            )
            saved += 1
    return saved


def list_external_observations(asset_id=None, source=None, limit=1000):
    query = """SELECT e.*, a.name AS asset_name FROM external_observations e
               JOIN assets a ON a.id=e.asset_id"""
    clauses, params = [], []
    if asset_id:
        clauses.append("e.asset_id=?")
        params.append(asset_id)
    if source:
        clauses.append("e.source=?")
        params.append(source)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY e.observed_at DESC, e.ingested_at DESC LIMIT ?"
    params.append(int(limit))
    with connect() as db:
        rows = [dict(row) for row in db.execute(query, params)]
    for row in rows:
        row["metadata"] = json.loads(row.pop("metadata_json") or "{}")
    return rows



def save_global_observations(source, rows, region="Global"):
    """Persist provider observations without requiring a registered asset."""
    saved = 0
    with connect() as db:
        for row in rows or []:
            try:
                value = float(row["value"])
            except (KeyError, TypeError, ValueError):
                continue
            if not row.get("observed_at") or not row.get("metric"):
                continue
            metadata = json.dumps(row.get("metadata") or {}, sort_keys=True, default=str)
            db.execute(
                """INSERT INTO global_observations
                (id,source,observed_at,metric,value,unit,region,metadata_json)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(source,observed_at,metric,region,metadata_json)
                DO UPDATE SET value=excluded.value, unit=excluded.unit""",
                (str(uuid4()), str(source), str(row["observed_at"]),
                 str(row["metric"]), value, str(row.get("unit") or ""),
                 str(region or "Global"), metadata),
            )
            saved += 1
    return saved


def list_global_observations(source=None, limit=5000):
    query = "SELECT * FROM global_observations"
    params = []
    if source:
        query += " WHERE source=?"
        params.append(source)
    query += " ORDER BY observed_at DESC, ingested_at DESC LIMIT ?"
    params.append(int(limit))
    with connect() as db:
        rows = [dict(row) for row in db.execute(query, params)]
    for row in rows:
        row["metadata"] = json.loads(row.pop("metadata_json") or "{}")
    return rows


def save_global_discoveries(source, features):
    """Upsert discovered real-world entities independently of the manual asset registry."""
    saved = 0
    with connect() as db:
        for item in features or []:
            try:
                lat, lon = float(item["latitude"]), float(item["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            external_id = str(item.get("external_id") or "")
            if not external_id:
                continue
            metadata = json.dumps(item.get("metadata") or {}, sort_keys=True, default=str)
            db.execute(
                """INSERT INTO global_discoveries
                (id,source,external_id,name,category,latitude,longitude,observed_at,region,metadata_json)
                VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(source,external_id) DO UPDATE SET
                  name=excluded.name, category=excluded.category,
                  latitude=excluded.latitude, longitude=excluded.longitude,
                  observed_at=excluded.observed_at, region=excluded.region,
                  metadata_json=excluded.metadata_json""",
                (str(uuid4()), str(source), external_id,
                 str(item.get("name") or "Unnamed discovered entity"),
                 str(item.get("category") or ""), lat, lon,
                 str(item.get("observed_at") or ""),
                 str(item.get("region") or ""), metadata),
            )
            saved += 1
    return saved


def list_global_discoveries(source=None, limit=10000):
    query = "SELECT * FROM global_discoveries"
    params = []
    if source:
        query += " WHERE source=?"
        params.append(source)
    query += " ORDER BY observed_at DESC, name COLLATE NOCASE LIMIT ?"
    params.append(int(limit))
    with connect() as db:
        rows = [dict(row) for row in db.execute(query, params)]
    for row in rows:
        row["metadata"] = json.loads(row.pop("metadata_json") or "{}")
    return rows


def get_global_scan_state(key, default="0"):
    with connect() as db:
        row = db.execute("SELECT state_value FROM global_scan_state WHERE state_key=?", (str(key),)).fetchone()
        return str(row["state_value"]) if row else str(default)


def set_global_scan_state(key, value):
    with connect() as db:
        db.execute(
            """INSERT INTO global_scan_state(state_key,state_value,updated_at)
               VALUES (?,?,CURRENT_TIMESTAMP)
               ON CONFLICT(state_key) DO UPDATE SET
                 state_value=excluded.state_value, updated_at=CURRENT_TIMESTAMP""",
            (str(key), str(value)),
        )



def seed_starter_assets():
    """Add a curated, deduplicated starter set of globally significant monitoring sites."""
    starter_assets = [
        ("Walmart Home Office", "Commercial & retail", "Retail store", "Bentonville, Arkansas, USA", 36.3636, -94.2088, "Track visible campus and surrounding commercial-site changes. Approximate site coordinate."),
        ("Port of Los Angeles", "Maritime & shipping", "Seaport", "Los Angeles, California, USA", 33.7361, -118.2639, "Track port-area land use, terminal expansion and visible yard changes. Approximate port coordinate."),
        ("Port of Shanghai", "Maritime & shipping", "Seaport", "Shanghai, China", 31.3547, 121.6250, "Track terminal footprint and visible container-yard changes. Approximate port coordinate."),
        ("Port of Singapore", "Maritime & shipping", "Seaport", "Singapore", 1.2644, 103.8200, "Track terminal expansion and visible port-area changes. Approximate port coordinate."),
        ("Port of Rotterdam", "Maritime & shipping", "Seaport", "Rotterdam, Netherlands", 51.9500, 4.1400, "Track industrial-port land use, terminal changes and expansion. Approximate port coordinate."),
        ("Jebel Ali Port", "Maritime & shipping", "Container terminal", "Dubai, United Arab Emirates", 24.9850, 55.0600, "Track container-terminal footprint and visible yard changes. Approximate terminal coordinate."),
        ("Suez Canal", "Maritime & shipping", "Canal / chokepoint", "Suez, Egypt", 30.4500, 32.3500, "Track canal corridor and adjacent infrastructure changes. Representative corridor coordinate."),
        ("Panama Canal", "Maritime & shipping", "Canal / chokepoint", "Panama", 9.0800, -79.6800, "Track canal corridor, locks and adjacent infrastructure changes. Representative corridor coordinate."),
        ("Ras Tanura Refinery", "Oil & energy", "Refinery", "Ras Tanura, Saudi Arabia", 26.6400, 50.1600, "Track visible refinery footprint, storage areas and facility expansion. Approximate facility coordinate."),
        ("Jamnagar Refining Complex", "Oil & energy", "Refinery", "Jamnagar, Gujarat, India", 22.3500, 69.8500, "Track refinery footprint, storage areas and visible industrial changes. Approximate facility coordinate."),
        ("Abqaiq Processing Facility", "Oil & energy", "Processing plant", "Abqaiq, Saudi Arabia", 25.9400, 49.6800, "Track visible facility footprint and surrounding industrial changes. Approximate facility coordinate."),
        ("Three Gorges Dam", "Infrastructure & environment", "Dam / reservoir", "Yichang, Hubei, China", 30.8230, 111.0030, "Track reservoir extent, shoreline and major infrastructure changes. Approximate dam coordinate."),
        ("Escondida Mine", "Mining & raw materials", "Open-pit mine", "Antofagasta Region, Chile", -24.2700, -69.0700, "Track pit footprint, tailings and visible stockpile changes. Approximate mine coordinate."),
        ("Grasberg Mine", "Mining & raw materials", "Open-pit mine", "Central Papua, Indonesia", -4.0600, 137.1200, "Track mine footprint, terrain disturbance and visible stockpile changes. Approximate mine coordinate."),
        ("Bingham Canyon Mine", "Mining & raw materials", "Open-pit mine", "Utah, USA", 40.5230, -112.1500, "Track pit geometry, excavation and tailings-area changes. Approximate mine coordinate."),
        ("TSMC Hsinchu Science Park", "Manufacturing & industry", "Semiconductor plant", "Hsinchu, Taiwan", 24.7810, 121.0050, "Track campus footprint and visible construction or expansion. Approximate campus coordinate."),
        ("Tesla Fremont Factory", "Manufacturing & industry", "Factory", "Fremont, California, USA", 37.4920, -121.9440, "Track factory footprint, construction and surrounding logistics-area changes. Approximate facility coordinate."),
        ("BASF Ludwigshafen Site", "Manufacturing & industry", "Chemical facility", "Ludwigshafen, Germany", 49.4900, 8.4300, "Track industrial-site footprint and visible construction or land-use changes. Approximate site coordinate."),
        ("Memphis International Airport", "Transportation & logistics", "Airport", "Memphis, Tennessee, USA", 35.0420, -89.9760, "Track airport and cargo-apron footprint, construction and surface changes. Approximate airport coordinate."),
        ("Dubai International Airport", "Transportation & logistics", "Airport", "Dubai, United Arab Emirates", 25.2530, 55.3650, "Track airport footprint, runway works and terminal-area changes. Approximate airport coordinate."),
        ("Heathrow Airport", "Transportation & logistics", "Airport", "London, United Kingdom", 51.4700, -0.4540, "Track airport footprint, runway works and terminal-area changes. Approximate airport coordinate."),
        ("Santos Port", "Maritime & shipping", "Seaport", "Santos, São Paulo, Brazil", -23.9500, -46.3000, "Track port footprint, terminal expansion and visible yard changes. Approximate port coordinate."),
        ("California Central Valley", "Agriculture & food", "Farmland", "California, USA", 36.7000, -119.8000, "Track broad agricultural land-use and seasonal vegetation patterns. Representative regional coordinate."),
        ("Mekong Delta", "Agriculture & food", "Farmland", "Vietnam", 10.0000, 105.8000, "Track agricultural land use, water patterns and seasonal crop conditions. Representative regional coordinate."),
        ("Amazon Basin Monitoring Area", "Infrastructure & environment", "Forest / protected area", "Amazonas, Brazil", -3.4653, -62.2159, "Track land-cover and forest-edge change in a representative monitoring area. Not a complete basin boundary."),
    ]
    added = 0
    with connect() as db:
        for name, sector, asset_type, location, lat, lon, objective in starter_assets:
            exists = db.execute(
                "SELECT 1 FROM assets WHERE name=? AND location=? LIMIT 1",
                (name, location),
            ).fetchone()
            if exists:
                continue
            db.execute(
                """INSERT INTO assets
                (id,name,sector,asset_type,location,latitude,longitude,monitoring_objective)
                VALUES (?,?,?,?,?,?,?,?)""",
                (str(uuid4()), name, sector, asset_type, location, lat, lon, objective),
            )
            added += 1
    return added


def save_anomaly_alerts(asset_id, anomalies):
    """Persist deduplicated candidate alerts from statistical screening."""
    saved = 0
    with connect() as db:
        for item in anomalies:
            detected_at = str(item.get("latest_timestamp") or "")
            if not detected_at:
                continue
            score = item.get("robust_z_score")
            try:
                score = float(score) if score is not None else None
            except (TypeError, ValueError):
                score = None
            magnitude = abs(score) if score is not None else 99.0
            severity = "HIGH" if magnitude >= 5 else "MEDIUM"
            cursor = db.execute(
                """INSERT OR IGNORE INTO alerts
                (id,asset_id,source,metric,detected_at,current_value,baseline_value,
                 robust_z_score,severity,details_json)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (str(uuid4()), asset_id, str(item.get("source", "Unknown")),
                 str(item.get("metric", "unknown")), detected_at,
                 float(item.get("latest_value", 0)),
                 float(item.get("baseline_median", 0)), score, severity,
                 json.dumps(item, sort_keys=True, default=str)),
            )
            saved += cursor.rowcount
    return saved


def list_alerts(asset_id=None, status=None, limit=500):
    query = """SELECT x.*, a.name AS asset_name FROM alerts x
               JOIN assets a ON a.id=x.asset_id"""
    clauses, params = [], []
    if asset_id:
        clauses.append("x.asset_id=?")
        params.append(asset_id)
    if status:
        clauses.append("x.status=?")
        params.append(status)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY x.created_at DESC LIMIT ?"
    params.append(int(limit))
    with connect() as db:
        rows = [dict(row) for row in db.execute(query, params)]
    for row in rows:
        row["details"] = json.loads(row.pop("details_json") or "{}")
    return rows


def update_alert_status(alert_id, status):
    allowed = {"OPEN", "REVIEWED", "DISMISSED"}
    if status not in allowed:
        raise ValueError("Unsupported alert status.")
    with connect() as db:
        cursor = db.execute("UPDATE alerts SET status=? WHERE id=?", (status, alert_id))
    return cursor.rowcount == 1


def save_raster_product(asset_id, product_type, observed_at, reference_at, object_ref, metadata):
    """Persist object-store reference and reproducibility metadata for a raster product."""
    backend = str(object_ref.get("backend") or "")
    object_key = str(object_ref.get("key") or object_ref.get("path") or "")
    if backend not in {"local", "s3"} or not object_key:
        raise ValueError("Raster object reference is incomplete.")
    product_id = str(uuid4())
    with connect() as db:
        db.execute(
            """INSERT INTO raster_products
            (id,asset_id,product_type,observed_at,reference_at,backend,object_key,metadata_json)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(asset_id,product_type,observed_at,reference_at)
            DO UPDATE SET backend=excluded.backend,object_key=excluded.object_key,
                          metadata_json=excluded.metadata_json""",
            (product_id, asset_id, product_type, str(observed_at), str(reference_at),
             backend, object_key, json.dumps(metadata, sort_keys=True, default=str)),
        )
        row = db.execute(
            """SELECT * FROM raster_products WHERE asset_id=? AND product_type=?
            AND observed_at=? AND reference_at=?""",
            (asset_id, product_type, str(observed_at), str(reference_at)),
        ).fetchone()
    return dict(row)


def list_raster_products(asset_id=None, limit=500):
    query = "SELECT p.*, a.name AS asset_name FROM raster_products p JOIN assets a ON a.id=p.asset_id"
    params = []
    if asset_id:
        query += " WHERE p.asset_id=?"
        params.append(asset_id)
    query += " ORDER BY p.observed_at DESC LIMIT ?"
    params.append(int(limit))
    with connect() as db:
        rows = [dict(row) for row in db.execute(query, params)]
    for row in rows:
        row["metadata"] = json.loads(row.pop("metadata_json") or "{}")
    return rows
