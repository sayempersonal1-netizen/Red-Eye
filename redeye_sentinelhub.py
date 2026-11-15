"""Sentinel Hub Process API access for automatic satellite image retrieval.

Uses OAuth client credentials and the Sentinel-2 L2A collection. API limits and
account entitlements are respected; this module does not bypass provider quotas.
"""
from datetime import date, timedelta
from io import BytesIO

import requests
from PIL import Image

TOKEN_URL = "https://services.sentinel-hub.com/auth/realms/main/protocol/openid-connect/token"
PROCESS_URL = "https://services.sentinel-hub.com/api/v1/process"
TIMEOUT = 90

RGB_EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: [{ bands: ["B02", "B03", "B04"] }],
    output: { bands: 3, sampleType: "UINT8" }
  };
}
function evaluatePixel(sample) {
  return [
    Math.max(0, Math.min(255, sample.B04 * 255 * 2.5)),
    Math.max(0, Math.min(255, sample.B03 * 255 * 2.5)),
    Math.max(0, Math.min(255, sample.B02 * 255 * 2.5))
  ];
}
"""


def access_token(client_id, client_secret, timeout=20):
    """Exchange OAuth client credentials for a short-lived bearer token."""
    if not client_id or not client_secret:
        raise ValueError("Sentinel Hub client ID and secret are required.")
    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": str(client_id).strip(),
            "client_secret": str(client_secret).strip(),
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=timeout,
    )
    if response.status_code in (401, 403):
        raise PermissionError("Sentinel Hub rejected the configured OAuth credentials.")
    response.raise_for_status()
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("Sentinel Hub authentication response contained no access token.")
    return token


def fetch_rgb(token, bbox, observation_date, window_days=5, max_cloud=40,
              width=1024, height=1024, timeout=TIMEOUT):
    """Fetch a cloud-minimised RGB image around a target date.

    The requested time window is +/- window_days because Sentinel-2 does not
    acquire every location every day. The provider's least-cloudy mosaic is
    returned for that window; callers should retain the requested window and
    returned image metadata as provenance.
    """
    if not isinstance(observation_date, date):
        raise TypeError("observation_date must be a datetime.date.")
    if len(bbox) != 4:
        raise ValueError("bbox must contain west, south, east, north.")
    start = observation_date - timedelta(days=int(window_days))
    end = observation_date + timedelta(days=int(window_days))
    payload = {
        "input": {
            "bounds": {
                "bbox": [float(v) for v in bbox],
                "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"},
            },
            "data": [{
                "type": "sentinel-2-l2a",
                "dataFilter": {
                    "timeRange": {
                        "from": f"{start.isoformat()}T00:00:00Z",
                        "to": f"{end.isoformat()}T23:59:59Z",
                    },
                    "maxCloudCoverage": int(max_cloud),
                    "mosaickingOrder": "leastCC",
                },
            }],
        },
        "output": {
            "width": int(width),
            "height": int(height),
            "responses": [{"identifier": "default", "format": {"type": "image/png"}}],
        },
        "evalscript": RGB_EVALSCRIPT,
    }
    response = requests.post(
        PROCESS_URL,
        json=payload,
        headers={"Authorization": f"Bearer {token}", "Accept": "image/png"},
        timeout=timeout,
    )
    if response.status_code in (401, 403):
        raise PermissionError("Sentinel Hub denied image access; check account permissions and plan limits.")
    if response.status_code == 404:
        raise LookupError("No Sentinel-2 image was available for this location and date window.")
    response.raise_for_status()
    try:
        image = Image.open(BytesIO(response.content)).convert("RGB")
    except Exception as exc:
        # Avoid returning raw provider response bodies, which may contain details.
        raise RuntimeError("Sentinel Hub did not return a readable image. Check the area, dates and data access.") from exc
    return image, {
        "provider": "Sentinel Hub Process API",
        "collection": "sentinel-2-l2a",
        "requested_date": observation_date.isoformat(),
        "search_start": start.isoformat(),
        "search_end": end.isoformat(),
        "max_cloud_cover": int(max_cloud),
        "width": image.width,
        "height": image.height,
    }
