"""STAC discovery for open Sentinel-2 L2A imagery."""
from datetime import datetime, timezone

import requests

EARTH_SEARCH = "https://earth-search.aws.element84.com/v1"
COLLECTIONS = {
    "Sentinel-2 Level-2A": "sentinel-2-l2a",
    "Landsat Collection 2 Level-2": "landsat-c2-l2",
}
COLLECTION = "sentinel-2-l2a"
USER_AGENT = "Project-Red-Eye/0.1 (open satellite catalog discovery)"


def point_buffer_bbox(latitude, longitude, radius_km):
    """Approximate WGS84 bbox around a point; suitable for catalog discovery."""
    lat_delta = float(radius_km) / 111.0
    cosine = max(0.05, abs(__import__("math").cos(__import__("math").radians(float(latitude)))))
    lon_delta = float(radius_km) / (111.0 * cosine)
    return [
        max(-180.0, float(longitude) - lon_delta),
        max(-90.0, float(latitude) - lat_delta),
        min(180.0, float(longitude) + lon_delta),
        min(90.0, float(latitude) + lat_delta),
    ]


def search_catalogue(latitude, longitude, radius_km, start_date, end_date,
                     collection=COLLECTION, max_cloud=40, limit=30):
    if start_date > end_date:
        raise ValueError("Start date must be on or before end date.")
    bbox = point_buffer_bbox(latitude, longitude, radius_km)
    payload = {
        "collections": [collection],
        "bbox": bbox,
        "datetime": f"{start_date.isoformat()}T00:00:00Z/{end_date.isoformat()}T23:59:59Z",
        "limit": min(max(int(limit), 1), 100),
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
    }
    response = requests.post(
        f"{EARTH_SEARCH}/search",
        json=payload,
        headers={"Accept": "application/geo+json", "User-Agent": USER_AGENT},
        timeout=45,
    )
    response.raise_for_status()
    body = response.json()
    features = body.get("features", [])
    kept = []
    for item in features:
        props = item.get("properties") or {}
        cloud = props.get("eo:cloud_cover")
        try:
            cloud = float(cloud) if cloud is not None else None
        except (TypeError, ValueError):
            cloud = None
        if cloud is None or cloud <= float(max_cloud):
            kept.append(item)
    return {"items": kept, "bbox": bbox, "returned": len(features), "endpoint": EARTH_SEARCH, "collection": collection}


def scene_summary(item):
    props = item.get("properties") or {}
    assets = item.get("assets") or {}
    def href_for(*keys):
        for key in keys:
            asset = assets.get(key) or {}
            if asset.get("href"):
                return asset["href"]
        return ""
    return {
        "Scene ID": item.get("id", ""),
        "Acquired (UTC)": props.get("datetime", ""),
        "Cloud cover (%)": props.get("eo:cloud_cover"),
        "Platform": props.get("platform", ""),
        "Instrument": props.get("instruments", ""),
        "Processing baseline": props.get("s2:processing_baseline", ""),
        "Thumbnail": href_for("thumbnail", "rendered_preview"),
        "Visual asset": href_for("visual"),
        "Red band": href_for("red"),
        "Green band": href_for("green"),
        "Blue band": href_for("blue"),
        "STAC item": next((link.get("href", "") for link in item.get("links", []) if link.get("rel") == "self"), ""),
    }
