"""NASA API integration for RED EYE.

Uses the NASA API key for EPIC full-disk Earth observation metadata.
EPIC is planetary context imagery, not facility-resolution imagery.
"""
from datetime import date
import requests

BASE_URL = "https://api.nasa.gov/EPIC/api"


def get_epic_images(api_key, image_type="natural", target_date=None, timeout=30):
    if not api_key or not str(api_key).strip():
        raise ValueError("NASA_API_KEY is not configured.")
    if image_type not in {"natural", "enhanced"}:
        raise ValueError("image_type must be 'natural' or 'enhanced'.")
    path = f"{BASE_URL}/{image_type}/images"
    if target_date:
        if isinstance(target_date, date):
            target_date = target_date.isoformat()
        path = f"{BASE_URL}/{image_type}/date/{target_date}"
    secret = str(api_key).strip()
    try:
        response = requests.get(
            path,
            params={"api_key": secret},
            headers={"Accept": "application/json", "User-Agent": "Project-Red-Eye/1.0"},
            timeout=timeout,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        message = str(exc).replace(secret, "[REDACTED]")
        raise RuntimeError(f"{type(exc).__name__}: {message}") from None
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("NASA EPIC returned an unexpected response format.")
    return payload


def image_url(item, image_type="natural"):
    name = item.get("image")
    stamp = item.get("date", "")
    if not name or len(stamp) < 10:
        return ""
    day = stamp[:10].replace("-", "/")
    return f"https://epic.gsfc.nasa.gov/archive/{image_type}/{day}/png/{name}.png"
