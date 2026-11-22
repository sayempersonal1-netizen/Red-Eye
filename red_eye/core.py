from __future__ import annotations

import csv
from contextlib import contextmanager
import io
import json
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

UTC = timezone.utc
DB_PATH = Path(os.getenv("RED_EYE_DB_PATH", "data/red_eye.sqlite3"))
CYCLE_SECONDS = 300
SESSION_SECONDS = 3600
TOTAL_CYCLES = 12
HTTP = requests.Session()
HTTP.headers.update({"User-Agent": "RED-EYE/0.1 (+oil-intelligence; contact: project operator)"})
_DB_LOCK = threading.RLock()
_SCHEDULER_LOCK = threading.Lock()
_SCHEDULER_STARTED = False
_SECRET_VALUES: dict[str, str] = {}


def now_utc() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime | None = None) -> str:
    return (value or now_utc()).astimezone(UTC).isoformat(timespec="seconds")


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


@contextmanager
def connection():
    conn = db()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with _DB_LOCK, connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS live_sessions (
            id TEXT PRIMARY KEY,
            started_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            status TEXT NOT NULL,
            next_cycle INTEGER NOT NULL DEFAULT 1,
            completed_cycles INTEGER NOT NULL DEFAULT 0,
            last_cycle_at TEXT
        );
        CREATE TABLE IF NOT EXISTS provider_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            cycle_number INTEGER NOT NULL,
            provider TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            detail TEXT
        );
        CREATE TABLE IF NOT EXISTS observations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            cycle_number INTEGER NOT NULL,
            provider TEXT NOT NULL,
            metric TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT,
            observed_at TEXT,
            retrieved_at TEXT NOT NULL,
            metadata_json TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_obs_metric_time ON observations(metric, observed_at);
        CREATE INDEX IF NOT EXISTS idx_runs_session ON provider_runs(session_id, cycle_number);
        CREATE TABLE IF NOT EXISTS thermal_detections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            cycle_number INTEGER NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            confidence TEXT,
            frp REAL,
            acquired_at TEXT,
            satellite TEXT,
            instrument TEXT,
            retrieved_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_thermal_session ON thermal_detections(session_id, acquired_at);
        CREATE TABLE IF NOT EXISTS vessel_positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            cycle_number INTEGER NOT NULL,
            mmsi TEXT NOT NULL,
            ship_name TEXT,
            ship_type INTEGER,
            imo TEXT,
            call_sign TEXT,
            destination TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            sog REAL,
            cog REAL,
            heading REAL,
            observed_at TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            metadata_json TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_vessel_session_time ON vessel_positions(session_id, observed_at);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_vessel_unique ON vessel_positions(session_id, mmsi, observed_at);
        """)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            conn.execute("DROP INDEX IF EXISTS idx_obs_provider_metric_date")
            conn.execute("DROP INDEX IF EXISTS idx_thermal_unique")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_obs_provider_metric_date ON observations(provider, metric, observed_at, session_id)")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_thermal_unique ON thermal_detections(latitude, longitude, acquired_at, satellite, instrument, session_id)")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_vessel_unique ON vessel_positions(session_id, mmsi, observed_at)")
            conn.execute("PRAGMA user_version=1")
        conn.commit()


def secret(name: str, secrets_obj: Any = None) -> str:
    value = os.getenv(name, "")
    if value:
        return value.strip()
    if secrets_obj is not None:
        try:
            return str(secrets_obj.get(name, "")).strip()
        except Exception:
            return ""
    return ""


def get_active_session() -> dict[str, Any] | None:
    init_db()
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM live_sessions WHERE status='active' ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        if row and parse_time(row["ends_at"]) and now_utc() >= parse_time(row["ends_at"]):
            conn.execute("UPDATE live_sessions SET status='completed' WHERE id=? AND status='active'", (row["id"],))
            conn.commit()
            return None
    return dict(row) if row else None


def get_latest_session() -> dict[str, Any] | None:
    init_db()
    with connection() as conn:
        row = conn.execute("SELECT * FROM live_sessions ORDER BY started_at DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def start_session() -> dict[str, Any]:
    init_db()
    current = get_active_session()
    if current:
        return current
    started = now_utc()
    record = {
        "id": str(uuid.uuid4()),
        "started_at": iso(started),
        "ends_at": iso(started + timedelta(seconds=SESSION_SECONDS)),
        "status": "active",
        "next_cycle": 1,
        "completed_cycles": 0,
        "last_cycle_at": None,
    }
    with _DB_LOCK, connection() as conn:
        conn.execute(
            "INSERT INTO live_sessions (id,started_at,ends_at,status,next_cycle,completed_cycles,last_cycle_at) VALUES (?,?,?,?,?,?,?)",
            (record["id"], record["started_at"], record["ends_at"], "active", 1, 0, None),
        )
        conn.commit()
    return record


def stop_expired_session(session: dict[str, Any]) -> None:
    if now_utc() >= (parse_time(session.get("ends_at")) or now_utc()):
        with _DB_LOCK, connection() as conn:
            conn.execute("UPDATE live_sessions SET status='completed' WHERE id=? AND status='active'", (session["id"],))
            conn.commit()


def _record_run(session_id: str, cycle: int, provider: str, status: str, started: str, detail: str = "") -> None:
    with _DB_LOCK, connection() as conn:
        conn.execute(
            "INSERT INTO provider_runs(session_id,cycle_number,provider,status,started_at,finished_at,detail) VALUES(?,?,?,?,?,?,?)",
            (session_id, cycle, provider, status, started, iso(), detail[:500]),
        )
        conn.commit()


def _record_observation(session_id: str, cycle: int, provider: str, metric: str, value: float,
                        unit: str, observed_at: str, metadata: dict[str, Any] | None = None) -> None:
    with _DB_LOCK, connection() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO observations(session_id,cycle_number,provider,metric,value,unit,observed_at,retrieved_at,metadata_json) VALUES(?,?,?,?,?,?,?,?,?)",
            (session_id, cycle, provider, metric, float(value), unit, observed_at, iso(),
             json.dumps(metadata or {}, ensure_ascii=False)[:4000]),
        )
        conn.commit()


def _eia_series(api_key: str, series_id: str, metric: str) -> tuple[int, str]:
    url = f"https://api.eia.gov/v2/seriesid/{series_id}"
    params = [
        ("api_key", api_key), ("sort[0][column]", "period"),
        ("sort[0][direction]", "desc"), ("length", "90"),
    ]
    response = HTTP.get(url, params=params, timeout=(4, 10))
    response.raise_for_status()
    rows = response.json().get("response", {}).get("data", [])
    count = 0
    for row in rows:
        try:
            value = float(row["value"])
            period = str(row["period"])
            if value >= 0:
                _record_observation(_SESSION_ID[0], _CYCLE[0], "EIA", metric, value, "USD/bbl", period,
                                    {"series_id": series_id})
                count += 1
        except (KeyError, TypeError, ValueError):
            continue
    return count, f"{series_id}: {count} observations"


def _eia_weekly_series(api_key: str, series_id: str, metric: str, unit: str) -> tuple[int, str]:
    url = f"https://api.eia.gov/v2/seriesid/{series_id}"
    params = [
        ("api_key", api_key), ("sort[0][column]", "period"),
        ("sort[0][direction]", "desc"), ("length", "90"),
    ]
    response = HTTP.get(url, params=params, timeout=(4, 10))
    response.raise_for_status()
    rows = response.json().get("response", {}).get("data", [])
    count = 0
    for row in rows:
        try:
            value = float(row["value"])
            period = str(row["period"])
            if value >= 0:
                _record_observation(_SESSION_ID[0], _CYCLE[0], "EIA", metric, value, unit, period,
                                    {"series_id": series_id, "frequency": "weekly"})
                count += 1
        except (KeyError, TypeError, ValueError):
            continue
    return count, f"{series_id}: {count} weekly observations"



def _eia_monthly_series(api_key: str, series_id: str, metric: str, unit: str) -> tuple[int, str]:
    url = f"https://api.eia.gov/v2/seriesid/{series_id}"
    params = [
        ("api_key", api_key), ("sort[0][column]", "period"),
        ("sort[0][direction]", "desc"), ("length", "90"),
    ]
    response = HTTP.get(url, params=params, timeout=(4, 10))
    response.raise_for_status()
    rows = response.json().get("response", {}).get("data", [])
    count = 0
    for row in rows:
        try:
            value = float(row["value"])
            period = str(row["period"])
            if len(period) == 6 and period.isdigit():
                period = f"{period[:4]}-{period[4:]}"
            if value >= 0:
                _record_observation(_SESSION_ID[0], _CYCLE[0], "EIA", metric, value, unit, period,
                                    {"series_id": series_id, "frequency": "monthly",
                                     "series_kind": "STEO estimate/forecast"})
                count += 1
        except (KeyError, TypeError, ValueError):
            continue
    return count, f"{series_id}: {count} monthly observations"

def _fred_series(api_key: str, series: str, metric: str) -> tuple[int, str]:
    response = HTTP.get(
        "https://api.stlouisfed.org/fred/series/observations",
        params={"series_id": series, "api_key": api_key, "file_type": "json", "sort_order": "desc", "limit": 90},
        timeout=(4, 10),
    )
    response.raise_for_status()
    rows = response.json().get("observations", [])
    count = 0
    for row in rows:
        try:
            value = float(row["value"])
            if value >= 0:
                _record_observation(_SESSION_ID[0], _CYCLE[0], "FRED", metric, value, "USD/bbl", row["date"],
                                    {"series": series})
                count += 1
        except (KeyError, TypeError, ValueError):
            continue
    return count, f"{series}: {count} observations"



def _alphavantage_series(api_key: str, function: str, metric: str) -> tuple[int, str]:
    response = HTTP.get(
        "https://www.alphavantage.co/query",
        params={"function": function, "interval": "daily", "apikey": api_key},
        timeout=(4, 10),
    )
    response.raise_for_status()
    payload = response.json()
    if any(key in payload for key in ("Error Message", "Note", "Information")):
        raise ValueError("Alpha Vantage returned an API notice or error")
    rows = payload.get("data", [])
    count = 0
    for row in rows:
        try:
            value = float(row["value"])
            date = str(row["date"])
            if value >= 0:
                _record_observation(_SESSION_ID[0], _CYCLE[0], "Alpha Vantage", metric, value,
                                    "USD/bbl", date, {"function": function, "interval": "daily"})
                count += 1
        except (KeyError, TypeError, ValueError):
            continue
    if not count:
        raise ValueError("No valid commodity observations returned")
    return count, f"{function}: {count} daily observations"


def _aisstream_sample(api_key: str, seconds: int = 8, max_messages: int = 500) -> tuple[int, str]:
    from websockets.sync.client import connect

    subscription = {
        "APIKey": api_key,
        "BoundingBoxes": [[[90, -180], [-90, 180]]],
        "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
    }
    received = 0
    stored = 0
    deadline = time.monotonic() + seconds
    with connect(
        "wss://stream.aisstream.io/v0/stream",
        compression="deflate",
        open_timeout=5,
        close_timeout=2,
        max_size=2_000_000,
    ) as ws:
        ws.send(json.dumps(subscription))
        while time.monotonic() < deadline and received < max_messages:
            try:
                raw = ws.recv(timeout=min(1.0, max(0.1, deadline - time.monotonic())))
            except TimeoutError:
                continue
            if raw is None:
                continue
            received += 1
            try:
                event = json.loads(raw)
                kind = event.get("MessageType")
                if kind not in ("PositionReport", "ExtendedClassBPositionReport", "StandardClassBPositionReport", "ShipStaticData"):
                    continue
                meta = event.get("MetaData") or {}
                message = event.get("Message") or {}
                detail = message.get(kind) or {}
                mmsi = str(meta.get("MMSI") or detail.get("UserID") or detail.get("MMSI") or "").strip()
                if not mmsi:
                    continue
                lat = meta.get("Latitude", detail.get("Latitude"))
                lon = meta.get("Longitude", detail.get("Longitude"))
                if lat is None or lon is None:
                    continue
                lat, lon = float(lat), float(lon)
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    continue
                static = message.get("ShipStaticData") or {}
                position = message.get("PositionReport") or message.get("ExtendedClassBPositionReport") or message.get("StandardClassBPositionReport") or detail
                name = meta.get("ShipName") or static.get("Name")
                ship_type = static.get("Type")
                try:
                    ship_type = int(ship_type) if ship_type is not None else None
                except (TypeError, ValueError):
                    ship_type = None
                observed = meta.get("time_utc") or iso()
                retrieved = iso()
                with _DB_LOCK, connection() as conn:
                    conn.execute(
                        """INSERT OR IGNORE INTO vessel_positions
                        (session_id,cycle_number,mmsi,ship_name,ship_type,imo,call_sign,destination,
                         latitude,longitude,sog,cog,heading,observed_at,retrieved_at,metadata_json)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (_SESSION_ID[0], _CYCLE[0], mmsi, name, ship_type,
                         str(static.get("ImoNumber") or static.get("IMO") or "") or None,
                         static.get("CallSign"), static.get("Destination"),
                         lat, lon, position.get("Sog"), position.get("Cog"),
                         position.get("TrueHeading"), str(observed), retrieved,
                         json.dumps({"message_type": kind, "meta": meta, "static": static}, ensure_ascii=False)[:4000]),
                    )
                    conn.commit()
                    stored += 1
            except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                continue
    return stored, f"{stored} vessel position/static observations from an {seconds}-second global sample; cargo is not verified"

def _firms(api_key: str) -> tuple[int, str]:
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{api_key}/VIIRS_SNPP_NRT/world/1"
    response = HTTP.get(url, timeout=(8, 30))
    response.raise_for_status()
    reader = csv.DictReader(io.StringIO(response.text))
    rows = list(reader)
    inserted = 0
    retrieved = iso()
    with _DB_LOCK, connection() as conn:
        for row in rows[:12000]:
            try:
                lat = float(row.get("latitude", ""))
                lon = float(row.get("longitude", ""))
                frp = float(row.get("frp") or 0)
                acquired = f"{row.get('acq_date', '')}T{str(row.get('acq_time', '0000')).zfill(4)[:2]}:{str(row.get('acq_time', '0000')).zfill(4)[2:]}:00Z"
                conn.execute(
                    """INSERT OR IGNORE INTO thermal_detections
                    (session_id,cycle_number,latitude,longitude,confidence,frp,acquired_at,satellite,instrument,retrieved_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (_SESSION_ID[0], _CYCLE[0], lat, lon, row.get("confidence"), frp, acquired,
                     row.get("satellite"), row.get("instrument"), retrieved),
                )
                inserted += 1
            except (TypeError, ValueError):
                continue
        conn.commit()
    return inserted, f"{inserted} detections; thermal observations only, not verified oil activity"


_SESSION_ID = [""]
_CYCLE = [0]


def collect_cycle(session_id: str, cycle: int, secrets_obj: Any = None) -> None:
    _SESSION_ID[0], _CYCLE[0] = session_id, cycle
    configured = {
        "EIA": secret("EIA_API_KEY", secrets_obj),
        "FRED": secret("FRED_API_KEY", secrets_obj),
        "NASA FIRMS": secret("NASA_FIRMS_MAP_KEY", secrets_obj) or secret("FIRMS_MAP_KEY", secrets_obj) or secret("MAP_KEY", secrets_obj),
        "Alpha Vantage": secret("ALPHAVANTAGE_API_KEY", secrets_obj) or secret("ALPHA_VANTAGE_API_KEY", secrets_obj),
    }
    jobs = []
    if configured["EIA"]:
        jobs.extend([
            ("EIA", lambda: _eia_series(configured["EIA"], "PET.RWTC.D", "WTI")),
            ("EIA", lambda: _eia_series(configured["EIA"], "PET.RBRTE.D", "BRENT")),
            ("EIA", lambda: _eia_weekly_series(configured["EIA"], "PET.WCESTUS1.W", "US_CRUDE_STOCKS", "thousand barrels")),
            ("EIA", lambda: _eia_weekly_series(configured["EIA"], "PET.WCRFPUS2.W", "US_CRUDE_PRODUCTION", "thousand barrels/day")),
            ("EIA", lambda: _eia_weekly_series(configured["EIA"], "PET.WCRIMUS2.W", "US_CRUDE_IMPORTS", "thousand barrels/day")),
            ("EIA", lambda: _eia_weekly_series(configured["EIA"], "PET.WCREXUS2.W", "US_CRUDE_EXPORTS", "thousand barrels/day")),
            ("EIA", lambda: _eia_weekly_series(configured["EIA"], "PET.WCRRIUS2.W", "US_REFINERY_CRUDE_INPUT", "thousand barrels/day")),
            ("EIA", lambda: _eia_weekly_series(configured["EIA"], "PET.WPULEUS3.W", "US_REFINERY_UTILIZATION", "percent")),
            ("EIA", lambda: _eia_monthly_series(configured["EIA"], "STEO.PAPR_WORLD.M", "WORLD_LIQUIDS_PRODUCTION", "million barrels/day")),
            ("EIA", lambda: _eia_monthly_series(configured["EIA"], "STEO.PATC_WORLD.M", "WORLD_LIQUIDS_CONSUMPTION", "million barrels/day")),
        ])
    if configured["FRED"]:
        jobs.extend([
            ("FRED", lambda: _fred_series(configured["FRED"], "DCOILWTICO", "WTI")),
            ("FRED", lambda: _fred_series(configured["FRED"], "DCOILBRENTEU", "BRENT")),
        ])
    elif configured["Alpha Vantage"] and not configured["EIA"]:
        if cycle == 1:
            jobs.extend([
                ("Alpha Vantage", lambda: _alphavantage_series(configured["Alpha Vantage"], "WTI", "WTI")),
                ("Alpha Vantage", lambda: _alphavantage_series(configured["Alpha Vantage"], "BRENT", "BRENT")),
            ])
        else:
            _record_run(session_id, cycle, "Alpha Vantage", "skipped", iso(),
                        "Daily commodity feed queried once at session start; no new request this cycle.")
    if configured["NASA FIRMS"]:
        jobs.append(("NASA FIRMS", lambda: _firms(configured["NASA FIRMS"])))
    if secret("AISSTREAM_API_KEY", secrets_obj):
        jobs.append(("AISstream", lambda: _aisstream_sample(secret("AISSTREAM_API_KEY", secrets_obj))))

    if not jobs:
        _record_run(session_id, cycle, "Provider configuration", "not_configured", iso(),
                    "No supported API credentials found. Add EIA_API_KEY, FRED_API_KEY or NASA_FIRMS_MAP_KEY in Streamlit secrets.")
    else:
        for provider, job in jobs:
            started = iso()
            try:
                count, detail = job()
                _record_run(session_id, cycle, provider, "success" if count else "empty", started, detail)
            except requests.HTTPError as exc:
                status = getattr(exc.response, "status_code", "HTTP error")
                _record_run(session_id, cycle, provider, "error", started, f"Provider returned {status}")
            except requests.RequestException as exc:
                _record_run(session_id, cycle, provider, "error", started, f"Network error: {type(exc).__name__}")
            except (ValueError, KeyError, TypeError) as exc:
                _record_run(session_id, cycle, provider, "error", started, f"Invalid provider response: {type(exc).__name__}")
            except Exception as exc:
                _record_run(session_id, cycle, provider, "error", started, f"Collection failed: {type(exc).__name__}")

    with _DB_LOCK, connection() as conn:
        conn.execute(
            "UPDATE live_sessions SET completed_cycles=?, next_cycle=?, last_cycle_at=? WHERE id=?",
            (cycle, cycle + 1, iso(), session_id),
        )
        conn.commit()


def scheduler_loop() -> None:
    while True:
        try:
            session = get_active_session()
            if session:
                end = parse_time(session["ends_at"])
                start = parse_time(session["started_at"])
                now = now_utc()
                if end and now >= end:
                    stop_expired_session(session)
                elif start and int(session["next_cycle"]) <= TOTAL_CYCLES:
                    cycle = int(session["next_cycle"])
                    due = start + timedelta(seconds=(cycle - 1) * CYCLE_SECONDS)
                    if now >= due:
                        collect_cycle(session["id"], cycle, _SECRET_VALUES)
                elif int(session["completed_cycles"]) >= TOTAL_CYCLES:
                    stop_expired_session(session)
        except Exception:
            # Keep the worker alive; individual provider failures are recorded above.
            pass
        time.sleep(5)


def start_scheduler(secrets_obj: Any = None) -> None:
    global _SCHEDULER_STARTED, _SECRET_VALUES
    with _SCHEDULER_LOCK:
        if _SCHEDULER_STARTED:
            return
        names = ("EIA_API_KEY", "FRED_API_KEY", "NASA_FIRMS_MAP_KEY", "FIRMS_MAP_KEY", "MAP_KEY", "ALPHAVANTAGE_API_KEY", "ALPHA_VANTAGE_API_KEY", "AISSTREAM_API_KEY")
        _SECRET_VALUES = {name: secret(name, secrets_obj) for name in names}
        thread = threading.Thread(target=scheduler_loop, name="red-eye-live-collector", daemon=True)
        thread.start()
        _SCHEDULER_STARTED = True


def observations(metric: str | None = None, limit: int = 300, session_id: str | None = None) -> list[dict[str, Any]]:
    init_db()
    clauses, params = [], []
    if metric:
        clauses.append("metric=?"); params.append(metric)
    if session_id:
        clauses.append("session_id=?"); params.append(session_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    with connection() as conn:
        rows = conn.execute(f"SELECT * FROM observations{where} ORDER BY observed_at DESC, id DESC LIMIT ?", params).fetchall()
    return [dict(row) for row in rows]


def provider_runs(limit: int = 50) -> list[dict[str, Any]]:
    init_db()
    with connection() as conn:
        rows = conn.execute("SELECT * FROM provider_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def thermal_detections(limit: int = 12000, session_id: str | None = None) -> list[dict[str, Any]]:
    init_db()
    with connection() as conn:
        if session_id:
            rows = conn.execute("SELECT * FROM thermal_detections WHERE session_id=? ORDER BY acquired_at DESC LIMIT ?", (session_id, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM thermal_detections ORDER BY acquired_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]



def vessel_positions(session_id: str | None = None, limit: int = 5000) -> list[dict[str, Any]]:
    init_db()
    with connection() as conn:
        if session_id:
            rows = conn.execute(
                "SELECT * FROM vessel_positions WHERE session_id=? ORDER BY observed_at DESC, id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM vessel_positions ORDER BY observed_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [dict(row) for row in rows]


def latest_value(metric: str) -> dict[str, Any] | None:
    rows = observations(metric, 1)
    return rows[0] if rows else None


def session_progress(session: dict[str, Any] | None) -> dict[str, Any]:
    if not session:
        return {"active": False, "remaining": 0, "completed": 0, "next_cycle": None}
    end = parse_time(session["ends_at"])
    remaining = max(0, int((end - now_utc()).total_seconds())) if end else 0
    return {
        "active": session["status"] == "active" and remaining > 0,
        "remaining": remaining,
        "completed": int(session.get("completed_cycles", 0)),
        "next_cycle": int(session.get("next_cycle", 1)),
    }


def credentials_status(secrets_obj: Any = None) -> dict[str, bool]:
    return {
        "EIA": bool(secret("EIA_API_KEY", secrets_obj)),
        "FRED": bool(secret("FRED_API_KEY", secrets_obj)),
        "NASA FIRMS": bool(secret("NASA_FIRMS_MAP_KEY", secrets_obj) or secret("FIRMS_MAP_KEY", secrets_obj) or secret("MAP_KEY", secrets_obj)),
        "Alpha Vantage": bool(secret("ALPHAVANTAGE_API_KEY", secrets_obj) or secret("ALPHA_VANTAGE_API_KEY", secrets_obj)),
        "AISstream": bool(secret("AISSTREAM_API_KEY", secrets_obj)),
        "OpenWeather": bool(secret("OPENWEATHER_API_KEY", secrets_obj)),
        "Planet": bool(secret("PLANET_API_KEY", secrets_obj) or secret("PL_API_KEY", secrets_obj)),
        "OPIE": bool(secret("OPIE_API_KEY", secrets_obj) or secret("OPIE_KEY", secrets_obj)),
        "OpenAI": bool(secret("OPENAI_API_KEY", secrets_obj)),
    }
