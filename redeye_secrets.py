"""Central, non-disclosing access to RED EYE integration credentials."""
import os

import streamlit as st


# Keep this list aligned with the API & integrations page and secrets template.
SUPPORTED_KEYS = {
    "NASA_EARTHDATA_TOKEN": "NASA Earthdata",
    "SENTINEL_HUB_CLIENT_ID": "Sentinel Hub client ID",
    "SENTINEL_HUB_CLIENT_SECRET": "Sentinel Hub client secret",
    "MAPBOX_ACCESS_TOKEN": "Mapbox access token",
    "AISSTREAM_API_KEY": "AISstream API key",
    "OPENAI_API_KEY": "OpenAI API key",
    "GOOGLE_MAPS_API_KEY": "Google Maps API key",
}


def get_secret(name, default=None):
    """Read a secret from Streamlit secrets first, then environment variables."""
    value = None
    try:
        value = st.secrets.get(name)
    except Exception:
        # No local secrets.toml / hosted secrets configured.
        value = None
    if value is None or str(value).strip() == "":
        value = os.getenv(name)
    return value if value is not None and str(value).strip() else default


def configured_status():
    """Return safe booleans only; never return or display credential values."""
    return {name: bool(get_secret(name)) for name in SUPPORTED_KEYS}
