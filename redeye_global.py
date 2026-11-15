"""Asset-independent global intelligence collection.

Discovers mapped facilities, captures regional AIS vessel broadcasts, and
collects macro/commodity series without requiring manual asset registration.
Provider coverage is explicitly bounded by public-data completeness and quotas.
"""
from datetime import date, datetime, timedelta, timezone
import logging
import math
import json

import redeye_data as data
import redeye_storage as storage
import redeye_secrets as secrets

LOG = logging.getLogger("redeye.global")

FRED_SERIES = [
    ("DCOILWTICO", "United States", "WTI crude oil spot price"),
    ("DEXUSEU", "FX market", "US dollars to euros exchange rate"),
    ("DEXCHUS", "FX market", "Chinese yuan to US dollars exchange rate"),
    ("DEXJPUS", "FX market", "Japanese yen to US dollars exchange rate"),
    ("INDPRO", "United States", "Industrial production index"),
    ("RSAFS", "United States", "Retail sales"),
    ("CPIAUCSL", "United States", "Consumer price index"),
    ("UNRATE", "United States", "Unemployment rate"),
    ("DGS10", "United States", "10-year Treasury constant maturity rate"),
]
ALPHA_FUNCTIONS = [
    "WTI", "BRENT", "NATURAL_GAS", "COPPER", "ALUMINUM",
    "WHEAT", "CORN", "COTTON", "SUGAR", "COFFEE",
]
AIS_REGIONS = [
    ("English Channel", [-2.5, 49.0, 2.5, 52.5]),
    ("North Sea", [2.0, 53.0, 8.0, 58.0]),
    ("Strait of Malacca", [98.0, 0.5, 104.0, 5.5]),
    ("Singapore Strait", [103.0, 0.0, 105.5, 2.5]),
    ("South China Sea", [110.0, 8.0, 118.0, 16.0]),
    ("Persian Gulf", [48.0, 23.0, 56.0, 29.0]),
    ("Suez and Red Sea", [31.0, 12.0, 36.0, 30.0]),
    ("US Gulf Coast", [-97.0, 24.0, -89.0, 30.0]),
    ("Panama Canal approaches", [-81.5, 7.0, -78.0, 10.0]),
    ("East China Sea", [120.0, 25.0, 128.0, 33.0]),
    ("Brazilian southeast coast", [-48.0, -26.0, -42.0, -20.0]),
    ("Gulf of Aden", [43.0, 10.0, 52.0, 15.0]),
]


def _now():
    return datetime.now(timezone.utc)


def _tiles():
    """A deterministic 10-degree global grid, ordered from major economic hubs outward."""
    tiles = []
    south = -60.0
    while south < 80.0:
        west = -180.0
        while west < 180.0:
            tiles.append((west, south, min(180.0, west + 10.0), min(85.0, south + 10.0)))
            west += 10.0
        south += 10.0
    hubs = [(51, 4), (31, 121), (1, 104), (24, 55), (40, -74),
            (34, -118), (19, 73), (22, 114), (-23, -46), (-6, 107),
            (30, 32), (36, 140), (52, 13), (-33, 151)]
    def priority(tile):
        west, south, east, north = tile
        lat, lon = (south + north) / 2, (west + east) / 2
        return min((lat - hlat) ** 2 + ((lon - hlon) * math.cos(math.radians(lat))) ** 2
                   for hlat, hlon in hubs)
    return sorted(tiles, key=priority)


def _safe_error(exc):
    message = f"{type(exc).__name__}: {exc}"
    for key_name in secrets.SUPPORTED_KEYS:
        for key in secrets.get_secret_values(key_name):
            if key:
                message = message.replace(str(key), "[REDACTED]")
    return message[:500]


def _due(state_key, seconds):
    value = storage.get_global_scan_state(state_key, "")
    if not value:
        return True
    try:
        previous = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
        return (_now() - previous).total_seconds() >= seconds
    except (TypeError, ValueError):
        return True


def collect_global_fred(force=False):
    keys = secrets.get_secret_values("FRED_API_KEY")
    if not keys:
        return {"provider": "FRED", "status": "not_configured", "records": 0}
    today = date.today()
    if not force and storage.get_global_scan_state("fred_last_date", "") == today.isoformat():
        return {"provider": "FRED", "status": "cooldown", "records": 0}
    total = 0
    completed = 0
    failures = []
    start = today - timedelta(days=120)
    for series_id, region, description in FRED_SERIES:
        try:
            last_error = None
            result = None
            for key in keys:
                try:
                    result = data.fetch_fred_observations(key, series_id, start, today)
                    break
                except Exception as exc:
                    last_error = exc
            if result is None:
                raise last_error or RuntimeError("No usable FRED credential")
            for row in result["rows"]:
                row.setdefault("metadata", {}).update({"description": description, "series_id": series_id})
            total += storage.save_global_observations(result["source"], result["rows"], region)
            completed += 1
        except Exception as exc:
            failures.append(f"{series_id}: {_safe_error(exc)}")
    if completed == len(FRED_SERIES):
        storage.set_global_scan_state("fred_last_date", today.isoformat())
    return {"provider": "FRED", "status": "success" if completed else "unavailable",
            "series_completed": completed, "records": total, "errors": failures}


def collect_global_alpha(force=False):
    keys = secrets.get_secret_values("ALPHAVANTAGE_API_KEY")
    if not keys:
        return {"provider": "Alpha Vantage", "status": "not_configured", "records": 0}
    today = date.today()
    if not force and storage.get_global_scan_state("alpha_last_date", "") == today.isoformat():
        return {"provider": "Alpha Vantage", "status": "cooldown", "records": 0}
    cursor = int(storage.get_global_scan_state("alpha_cursor", "0")) % len(ALPHA_FUNCTIONS)
    selected = [ALPHA_FUNCTIONS[(cursor + offset) % len(ALPHA_FUNCTIONS)] for offset in range(4)]
    total = 0
    completed = 0
    failures = []
    for function in selected:
        try:
            last_error = None
            result = None
            for key in keys:
                try:
                    result = data.fetch_alpha_vantage_commodity(key, function, "monthly")
                    break
                except Exception as exc:
                    last_error = exc
            if result is None:
                raise last_error or RuntimeError("No usable Alpha Vantage credential")
            total += storage.save_global_observations(result["source"], result["rows"], "Global commodity market")
            completed += 1
        except Exception as exc:
            failures.append(f"{function}: {_safe_error(exc)}")
    if completed == len(selected):
        storage.set_global_scan_state("alpha_cursor", (cursor + len(selected)) % len(ALPHA_FUNCTIONS))
        storage.set_global_scan_state("alpha_last_date", today.isoformat())
    return {"provider": "Alpha Vantage", "status": "success" if completed else "unavailable",
            "commodities_requested": selected, "completed": completed,
            "records": total, "errors": failures,
            "quota_note": "Four monthly commodity endpoints per daily cycle; rotates through the catalogue to respect provider limits."}


def discover_osm_tile(force=False):
    if not force and not _due("osm_last_at", 3600):
        return {"provider": "OpenStreetMap", "status": "cooldown", "discovered": 0}
    tiles = _tiles()
    cursor = int(storage.get_global_scan_state("osm_tile_cursor", "0")) % len(tiles)
    bbox = tiles[cursor]
    result = data.fetch_osm_global_bbox(bbox)
    features = []
    for item in result["features"]:
        item["observed_at"] = _now().isoformat()
        features.append(item)
    saved = storage.save_global_discoveries(result["source"], features)
    storage.set_global_scan_state("osm_tile_cursor", (cursor + 1) % len(tiles))
    storage.set_global_scan_state("osm_last_at", _now().isoformat())
    return {"provider": "OpenStreetMap global discovery", "status": "success",
            "tile": bbox, "features_found": len(features), "new_or_updated": saved,
            "tiles_in_scan_grid": len(tiles),
            "coverage_note": "Incremental global scan; one bounded 10-degree tile per hour. Mapped candidates are not independently verified."}


def collect_global_ais(force=False):
    keys = secrets.get_secret_values("AISSTREAM_API_KEY")
    if not keys:
        return {"provider": "AISstream", "status": "not_configured", "vessels": 0}
    if not force and not _due("ais_last_at", 6 * 3600):
        return {"provider": "AISstream", "status": "cooldown", "vessels": 0}
    cursor = int(storage.get_global_scan_state("ais_region_cursor", "0")) % len(AIS_REGIONS)
    region_name, bbox = AIS_REGIONS[cursor]
    last_error = None
    result = None
    for key in keys:
        try:
            result = data.fetch_aisstream_snapshot(
                key, bbox, capture_seconds=8, max_messages=500)
            break
        except Exception as exc:
            last_error = exc
    if result is None:
        raise last_error or RuntimeError("No usable AISstream credential")
    observed = _now().isoformat()
    features = []
    for row in result.get("rows", []):
        meta = row.get("metadata") or {}
        mmsi = meta.get("mmsi")
        lat, lon = meta.get("latitude"), meta.get("longitude")
        if not mmsi or lat is None or lon is None:
            continue
        features.append({
            "external_id": f"MMSI:{mmsi}", "name": (meta.get("ship_name") or f"Vessel {mmsi}").strip(),
            "category": "AIS vessel position", "latitude": lat, "longitude": lon,
            "observed_at": row.get("observed_at") or observed, "region": region_name,
            "metadata": {**meta, "region": region_name,
                         "verification": "Live AIS broadcast; identity and reported position are provider-supplied"},
        })
    saved = storage.save_global_discoveries("AISstream live vessels", features)
    storage.set_global_scan_state("ais_region_cursor", (cursor + 1) % len(AIS_REGIONS))
    storage.set_global_scan_state("ais_last_at", observed)
    return {"provider": "AISstream", "status": "success",
            "region": region_name, "messages": len(result.get("rows", [])),
            "vessels_saved": saved,
            "coverage_note": "Rotating bounded live samples across major shipping corridors, not a complete worldwide vessel feed."}


def run_global_cycle(force=False):
    """Run independent global discovery and market collection without asset IDs."""
    storage.init_db()
    if not force and not _due("global_last_cycle", 600):
        return {"run_at": storage.get_global_scan_state("global_last_cycle", ""),
                "status": "cooldown",
                "results": json.loads(storage.get_global_scan_state("last_provider_results", "[]")),
                "discovered_entities": len(storage.list_global_discoveries(limit=100000)),
                "global_observations": len(storage.list_global_observations(limit=100000))}
    results = []
    operations = [
        ("OpenStreetMap", lambda: discover_osm_tile(force=force)),
        ("FRED", lambda: collect_global_fred(force=force)),
        ("Alpha Vantage", lambda: collect_global_alpha(force=force)),
        ("AISstream", lambda: collect_global_ais(force=force)),
    ]
    for name, operation in operations:
        try:
            results.append(operation())
        except Exception as exc:
            LOG.exception("Global %s collection failed", name)
            results.append({"provider": name, "status": "unavailable",
                            "error": _safe_error(exc)})
    completed = _now().isoformat()
    storage.set_global_scan_state("global_last_cycle", completed)
    storage.set_global_scan_state("last_provider_results", json.dumps(results, default=str))
    return {"run_at": completed, "results": results,
            "discovered_entities": len(storage.list_global_discoveries(limit=100000)),
            "global_observations": len(storage.list_global_observations(limit=100000))}
