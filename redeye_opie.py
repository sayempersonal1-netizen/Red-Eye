"""OPIE Earth data API connectivity.

Only the documented authentication ping is implemented here. Product endpoints
must be added against the provider's API reference before data ingestion is enabled.
"""
import requests

PING_URL = "https://api.opie.earth/opie/pingauth"


def ping(api_key, timeout=10):
    """Check one OPIE key without returning or logging the credential."""
    if not api_key or not str(api_key).strip():
        return {"ok": False, "message": "No API key supplied."}
    try:
        response = requests.get(
            PING_URL,
            headers={"opie-key": str(api_key).strip()},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        return {"ok": False, "message": f"Connection error: {type(exc).__name__}"}
    if 200 <= response.status_code < 300:
        return {"ok": True, "message": f"Authenticated (HTTP {response.status_code})."}
    if response.status_code in (401, 403):
        return {"ok": False, "message": f"Authentication rejected (HTTP {response.status_code})."}
    return {"ok": False, "message": f"OPIE returned HTTP {response.status_code}."}
