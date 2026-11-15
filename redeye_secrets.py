"""Central, non-disclosing access to RED EYE integration credentials.

Secrets are configured in Streamlit Community Cloud -> App settings -> Secrets,
or as environment variables for local development. Values are never rendered.
"""
import os

import streamlit as st


# A provider can have one key (string) or multiple keys (TOML list).
# The legacy NASA FIRMS MAP_KEY name is retained for the user's existing setup.
PROVIDERS = {
    "Earth observation & satellite": {
        "OPIE_API_KEY": "OPIE Earth observation API key",
        "NASA_EARTHDATA_TOKEN": "NASA Earthdata token",
        "NASA_API_KEY": "NASA API key",
        "MAP_KEY": "NASA FIRMS MAP_KEY (existing credential; fire monitoring remains out of scope)",
        "NASA_FIRMS_MAP_KEY": "NASA FIRMS MAP_KEY (alternate name)",
        "SENTINEL_HUB_CLIENT_ID": "Sentinel Hub client ID",
        "SENTINEL_HUB_CLIENT_SECRET": "Sentinel Hub client secret",
        "PLANET_API_KEY": "Planet imagery API key",
    },
    "Geospatial & mapping": {
        "MAPBOX_ACCESS_TOKEN": "Mapbox access token",
        "GOOGLE_MAPS_API_KEY": "Google Maps API key",
    },
    "Maritime & logistics": {
        "AISSTREAM_API_KEY": "AISstream API key",
        "MARINETRAFFIC_API_KEY": "MarineTraffic API key",
        "VESSELFINDER_API_KEY": "VesselFinder API key",
    },
    "Weather, climate & environment": {
        "OPENWEATHER_API_KEY": "OpenWeather API key",
        "WEATHERAPI_KEY": "WeatherAPI key",
    },
    "Economic, commodities & public data": {
        "FRED_API_KEY": "FRED economic data API key",
        "ALPHAVANTAGE_API_KEY": "Alpha Vantage market data API key",
        "EIA_API_KEY": "US Energy Information Administration API key",
    },
    "AI & language models": {
        "OPENAI_API_KEY": "OpenAI API key",
        "ANTHROPIC_API_KEY": "Anthropic API key",
    },
}

SUPPORTED_KEYS = {
    key: label
    for provider_keys in PROVIDERS.values()
    for key, label in provider_keys.items()
}


def get_secret(name, default=None):
    """Read a scalar or list of credentials without exposing them in the UI."""
    value = None
    try:
        value = st.secrets.get(name)
    except Exception:
        value = None
    if value is None or value == "":
        value = os.getenv(name)
    if value is None:
        return default
    if isinstance(value, (list, tuple)):
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        return cleaned or default
    return str(value).strip() or default


def get_secret_values(name):
    """Normalize one or many configured credentials to a list."""
    value = get_secret(name)
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def configured_status():
    """Return counts only; never return or display credential values."""
    status = {}
    for name in SUPPORTED_KEYS:
        # MAP_KEY and NASA_FIRMS_MAP_KEY are aliases for one existing credential.
        aliases = [name]
        if name == "MAP_KEY":
            aliases.append("NASA_FIRMS_MAP_KEY")
        elif name == "NASA_FIRMS_MAP_KEY":
            aliases.append("MAP_KEY")
        values = []
        for alias in aliases:
            values.extend(get_secret_values(alias))
        status[name] = len(values)
    return status
