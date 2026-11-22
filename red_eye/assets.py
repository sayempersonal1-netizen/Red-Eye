from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

import requests

from . import core

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
USER_AGENT = "RED-EYE-Oil-Intelligence/0.2 (public OpenStreetMap asset discovery)"
MAX_BBOX_SPAN = 8.0
ASSET_TYPES = (
    "Refinery",
    "Storage tank",
    "Oil terminal / depot",
    "Oil well",
    "Pipeline segment",
)

def validate_bbox(bbox: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    if len(bbox) != 4:
        raise ValueError("Enter south, west, north and east coordinates.")
    south, west, north, east = (float(value) for value in bbox)
    if not (-90 <= south < north <= 90):
        raise ValueError("Latitude bounds must satisfy -90 ≤ south < north ≤ 90.")
    if not (-180 <= west < east <= 180):
        raise ValueError("Longitude bounds must satisfy -180 ≤ west < east ≤ 180.")
    if north - south > MAX_BBOX_SPAN or east - west > MAX_BBOX_SPAN:
        raise ValueError(f"Search areas are limited to {MAX_BBOX_SPAN:g}° in each direction to protect public map services.")
    return south, west, north, east


def resolve_place_bbox(place: str, *, http: Any = requests) -> tuple[str, tuple[float, float, float, float]]:
    query = str(place or "").strip()
    if len(query) < 2 or len(query) > 160:
        raise ValueError("Enter a place name between 2 and 160 characters.")
    response = http.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": query, "format": "jsonv2", "limit": 1},
        headers={"User-Agent": USER_AGENT},
        timeout=(8, 20),
    )
    response.raise_for_status()
    results = response.json()
    if not results:
        raise ValueError("No matching place was found. Try a nearby city, port or industrial area.")
    item = results[0]
    try:
        south, north, west, east = (float(value) for value in item["boundingbox"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("The place service returned no usable geographic boundary.")
    bbox = validate_bbox((south, west, north, east))
    return str(item.get("display_name") or query), bbox


def build_overpass_query(bbox: tuple[float, float, float, float]) -> str:
    south, west, north, east = validate_bbox(bbox)
    bounds = f"({south},{west},{north},{east})"
    return (
        "[out:json][timeout:60];\n("
        f'nwr["man_made"~"^(petroleum_well|oil_well)$"]{bounds};'
        f'nwr["man_made"="storage_tank"]["content"~"oil|petroleum|crude"]{bounds};'
        f'nwr["man_made"="storage_tank"]["substance"~"oil|petroleum|crude"]{bounds};'
        f'nwr["man_made"="storage_tank"]["product"~"oil|petroleum|crude"]{bounds};'
        f'nwr["man_made"="pipeline"]["substance"~"oil|petroleum|crude"]{bounds};'
        f'nwr["man_made"="pipeline"]["product"~"oil|petroleum|crude"]{bounds};'
        f'nwr["man_made"="pipeline"]["content"~"oil|petroleum|crude"]{bounds};'
        f'nwr["industrial"~"^(oil_refinery|oil_terminal|oil_depot)$"]{bounds};'
        f'nwr["oil"~"^(well|storage_tank|terminal)$"]{bounds};'
        ");\nout center meta;"
    )


def classify_asset(tags: dict[str, Any]) -> str | None:
    man_made = str(tags.get("man_made", "")).lower()
    industrial = str(tags.get("industrial", "")).lower()
    oil = str(tags.get("oil", "")).lower()
    oil_context = any(
        re.search(r"oil|petroleum|crude", str(tags.get(key, "")).lower())
        for key in ("substance", "product", "content", "material")
    )
    if industrial == "oil_refinery" or (industrial == "refinery" and oil_context) or (man_made == "refinery" and oil_context):
        return "Refinery"
    if (man_made == "storage_tank" and oil_context) or oil == "storage_tank":
        return "Storage tank"
    if industrial in {"oil_terminal", "oil_depot"} or man_made == "oil_terminal" or oil == "terminal":
        return "Oil terminal / depot"
    if man_made in {"petroleum_well", "oil_well"} or oil == "well":
        return "Oil well"
    if man_made == "pipeline" and oil_context:
        return "Pipeline segment"
    return None


def _element_coordinates(element: dict[str, Any]) -> tuple[float, float] | None:
    if element.get("type") == "node":
        lat, lon = element.get("lat"), element.get("lon")
    else:
        center = element.get("center") or {}
        lat, lon = center.get("lat"), center.get("lon")
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def normalize_element(element: dict[str, Any]) -> dict[str, Any] | None:
    tags = element.get("tags") or {}
    asset_type = classify_asset(tags)
    coords = _element_coordinates(element)
    if not asset_type or not coords:
        return None
    osm_type = str(element.get("type", ""))
    osm_id = str(element.get("id", ""))
    if osm_type not in {"node", "way", "relation"} or not osm_id.isdigit():
        return None
    name = str(tags.get("name") or tags.get("ref") or f"Unnamed {asset_type.lower()}")
    return {
        "asset_id": f"osm:{osm_type}:{osm_id}",
        "osm_type": osm_type,
        "osm_id": osm_id,
        "name": name[:300],
        "asset_type": asset_type,
        "latitude": coords[0],
        "longitude": coords[1],
        "tags": tags,
        "source": "OpenStreetMap",
        "source_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
        "source_updated_at": element.get("timestamp"),
    }


def init_asset_store() -> None:
    core.init_db()
    with core.connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS oil_assets (
                asset_id TEXT PRIMARY KEY,
                osm_type TEXT NOT NULL,
                osm_id TEXT NOT NULL,
                name TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                tags_json TEXT NOT NULL,
                source TEXT NOT NULL,
                source_url TEXT NOT NULL,
                source_updated_at TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_oil_assets_type ON oil_assets(asset_type)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_oil_assets_coords ON oil_assets(latitude, longitude)")
        conn.commit()


def discover_assets(
    bbox: tuple[float, float, float, float],
    *,
    http: Any = requests,
) -> dict[str, Any]:
    """Explicitly search a bounded area; never called automatically at app startup."""
    query = build_overpass_query(bbox)
    headers = {"User-Agent": USER_AGENT}
    failures: list[str] = []
    payload = None
    endpoint_used = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            response = http.post(endpoint, data={"data": query}, headers=headers, timeout=(10, 75))
            response.raise_for_status()
            payload = response.json()
            endpoint_used = endpoint
            break
        except (requests.RequestException, ValueError) as exc:
            failures.append(type(exc).__name__)
    if payload is None:
        detail = ", ".join(failures) if failures else "no response"
        raise RuntimeError(f"OpenStreetMap Overpass search failed ({detail}). Try again later or use a smaller area.")

    elements = payload.get("elements")
    if not isinstance(elements, list):
        raise RuntimeError("OpenStreetMap returned an unexpected response format.")

    normalized = []
    for element in elements:
        if isinstance(element, dict):
            record = normalize_element(element)
            if record:
                normalized.append(record)

    init_asset_store()
    now = core.iso()
    with core._DB_LOCK, core.connection() as conn:
        for record in normalized:
            conn.execute(
                """INSERT INTO oil_assets
                (asset_id,osm_type,osm_id,name,asset_type,latitude,longitude,tags_json,source,source_url,
                 source_updated_at,first_seen_at,last_seen_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    name=excluded.name, asset_type=excluded.asset_type,
                    latitude=excluded.latitude, longitude=excluded.longitude,
                    tags_json=excluded.tags_json, source_url=excluded.source_url,
                    source_updated_at=excluded.source_updated_at, last_seen_at=excluded.last_seen_at""",
                (record["asset_id"], record["osm_type"], record["osm_id"], record["name"],
                 record["asset_type"], record["latitude"], record["longitude"],
                 json.dumps(record["tags"], ensure_ascii=False), record["source"],
                 record["source_url"], record["source_updated_at"], now, now),
            )
        conn.commit()

    return {
        "count": len(normalized),
        "elements_received": len(elements),
        "endpoint": endpoint_used,
        "searched_at": now,
        "assets": normalized,
    }


def list_assets(limit: int = 1000, asset_type: str | None = None) -> list[dict[str, Any]]:
    init_asset_store()
    clauses, params = [], []
    if asset_type:
        clauses.append("asset_type=?")
        params.append(asset_type)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    params.append(max(1, min(int(limit), 10000)))
    with core.connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM oil_assets{where} ORDER BY last_seen_at DESC, name LIMIT ?",
            params,
        ).fetchall()
    output = []
    for row in rows:
        item = dict(row)
        item["tags"] = json.loads(item.pop("tags_json") or "{}")
        output.append(item)
    return output


def get_asset(asset_id: str) -> dict[str, Any] | None:
    init_asset_store()
    with core.connection() as conn:
        row = conn.execute("SELECT * FROM oil_assets WHERE asset_id=?", (asset_id,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item["tags"] = json.loads(item.pop("tags_json") or "{}")
    return item
