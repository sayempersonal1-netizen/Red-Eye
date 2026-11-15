"""Cross-source public and credentialed data connectors for RED EYE.

All returned records retain source identifiers and observation timestamps. These
connectors provide context; they do not claim to directly measure facility output.
"""
from datetime import date, datetime, timedelta, timezone
import json
import math
import time
from urllib.parse import quote, quote_plus

import requests

HEADERS = {"User-Agent": "Project-Red-Eye/1.0 (research and public-data integration)"}
TIMEOUT = 45


def _request_json(url, params=None, headers=None, timeout=TIMEOUT):
    try:
        response = requests.get(url, params=params, headers=headers or HEADERS, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        message = str(exc)
        for key, value in (params or {}).items():
            if str(key).lower() in {"api_key", "apikey", "appid"} and value:
                secret = str(value)
                for variant in (secret, quote(secret, safe=""), quote_plus(secret)):
                    message = message.replace(variant, "[REDACTED]")
        raise RuntimeError(f"{type(exc).__name__}: {message}") from None
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Provider returned an unexpected JSON structure.")
    return payload


def fetch_historical_weather(latitude, longitude, start_date=None, end_date=None):
    """Fetch daily ERA5/ERA5-Land weather context from Open-Meteo (no key)."""
    end_date = end_date or date.today() - timedelta(days=5)
    start_date = start_date or end_date - timedelta(days=29)
    if start_date > end_date:
        raise ValueError("Weather start date must be on or before end date.")
    payload = _request_json(
        "https://archive-api.open-meteo.com/v1/archive",
        params={
            "latitude": float(latitude), "longitude": float(longitude),
            "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
            "daily": "temperature_2m_mean,precipitation_sum,wind_speed_10m_max,et0_fao_evapotranspiration",
            "timezone": "UTC",
        },
    )
    daily = payload.get("daily") or {}
    dates = daily.get("time") or []
    rows = []
    variables = [
        ("temperature_2m_mean", "°C"),
        ("precipitation_sum", "mm"),
        ("wind_speed_10m_max", "km/h"),
        ("et0_fao_evapotranspiration", "mm"),
    ]
    for index, day in enumerate(dates):
        for key, unit in variables:
            values = daily.get(key) or []
            value = values[index] if index < len(values) else None
            if value is not None:
                rows.append({
                    "observed_at": day, "metric": key, "value": float(value),
                    "unit": unit, "metadata": {"latitude": latitude, "longitude": longitude,
                    "timezone": payload.get("timezone"), "model": "ERA5/ERA5-Land reanalysis"},
                })
    return {"source": "Open-Meteo Historical Weather", "rows": rows,
            "metadata": {"latitude": latitude, "longitude": longitude,
                         "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
                         "timezone": payload.get("timezone"), "elevation": payload.get("elevation")}}


def fetch_osm_context(latitude, longitude, radius_m=5000, timeout=60):
    """Find mapped industrial, transport and commercial features near an asset."""
    radius_m = int(max(100, min(float(radius_m), 25000)))
    query = f"""
    [out:json][timeout:40];
    (
      nwr(around:{radius_m},{float(latitude)},{float(longitude)})[industrial];
      nwr(around:{radius_m},{float(latitude)},{float(longitude)})[man_made~"works|storage_tank|warehouse|silo|pier"];
      nwr(around:{radius_m},{float(latitude)},{float(longitude)})[landuse~"industrial|commercial|port|railway"];
      nwr(around:{radius_m},{float(latitude)},{float(longitude)})[amenity~"ferry_terminal|port|fuel"];
      nwr(around:{radius_m},{float(latitude)},{float(longitude)})[building~"industrial|warehouse"];
    );
    out center tags;
    """
    response = requests.post(
        "https://overpass-api.de/api/interpreter", data={"data": query},
        headers=HEADERS, timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    features = []
    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        center = element.get("center") or {}
        lat = element.get("lat", center.get("lat"))
        lon = element.get("lon", center.get("lon"))
        features.append({
            "osm_type": element.get("type"), "osm_id": element.get("id"),
            "name": tags.get("name") or tags.get("operator") or "Unnamed mapped feature",
            "category": next((f"{key}={tags[key]}" for key in
                              ("industrial", "man_made", "landuse", "amenity", "building")
                              if tags.get(key)), "mapped feature"),
            "latitude": lat, "longitude": lon, "tags": tags,
            "source_url": f"https://www.openstreetmap.org/{element.get('type')}/{element.get('id')}",
        })
    return {"source": "OpenStreetMap Overpass", "features": features,
            "metadata": {"radius_m": radius_m, "latitude": latitude, "longitude": longitude,
                         "attribution": "© OpenStreetMap contributors"}}



def fetch_osm_global_bbox(bbox, timeout=90):
    """Discover mapped commercial, industrial, transport and infrastructure features in a global scan tile."""
    if len(bbox) != 4:
        raise ValueError("bbox must be [west, south, east, north].")
    west, south, east, north = [float(value) for value in bbox]
    if not all(math.isfinite(value) for value in (west, south, east, north)):
        raise ValueError("Global scan bounds must be finite.")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Global scan bounds are invalid.")
    if east - west > 12 or north - south > 12:
        raise ValueError("Global scan tiles are limited to 12 degrees per side.")
    query = f"""
    [out:json][timeout:75];
    (
      nwr({south},{west},{north},{east})[industrial];
      nwr({south},{west},{north},{east})[man_made~"works|storage_tank|warehouse|silo|pier|pipeline"];
      nwr({south},{west},{north},{east})[landuse~"industrial|commercial|port|railway"];
      nwr({south},{west},{north},{east})[amenity~"ferry_terminal|port|fuel"];
      nwr({south},{west},{north},{east})[building~"industrial|warehouse"];
      nwr({south},{west},{north},{east})[aeroway~"aerodrome|terminal"];
      nwr({south},{west},{north},{east})[railway=yard];
      nwr({south},{west},{north},{east})[power~"plant|substation"];
    );
    out center tags;
    """
    response = requests.post(
        "https://overpass-api.de/api/interpreter", data={"data": query},
        headers=HEADERS, timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    features = []
    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        center = element.get("center") or {}
        lat = element.get("lat", center.get("lat"))
        lon = element.get("lon", center.get("lon"))
        if lat is None or lon is None:
            continue
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        category = next((f"{key}={tags[key]}" for key in
                         ("industrial", "man_made", "landuse", "amenity",
                          "building", "aeroway", "railway", "power")
                         if tags.get(key)), "mapped infrastructure")
        element_type = str(element.get("type", ""))
        element_id = element.get("id")
        features.append({
            "external_id": f"{element_type}/{element_id}",
            "name": tags.get("name") or tags.get("operator") or tags.get("brand") or "Unnamed mapped feature",
            "category": category, "latitude": lat, "longitude": lon,
            "region": f"{south:g},{west:g},{north:g},{east:g}",
            "metadata": {
                "osm_type": element_type, "osm_id": element_id, "tags": tags,
                "source_url": f"https://www.openstreetmap.org/{element_type}/{element_id}",
                "verification": "OpenStreetMap mapped candidate; not independently verified",
                "attribution": "© OpenStreetMap contributors",
            },
        })
    return {"source": "OpenStreetMap Overpass global discovery",
            "features": features,
            "metadata": {"bbox": [west, south, east, north],
                         "returned": len(features),
                         "attribution": "© OpenStreetMap contributors"}}


def fetch_fred_observations(api_key, series_id="DCOILWTICO", start_date=None, end_date=None):
    """Retrieve a FRED series using its documented observations endpoint."""
    if not api_key:
        raise ValueError("FRED_API_KEY is not configured.")
    params = {
        "api_key": str(api_key).strip(), "file_type": "json",
        "series_id": str(series_id).strip().upper(), "sort_order": "asc",
        "limit": 10000,
    }
    if start_date:
        params["observation_start"] = start_date.isoformat() if hasattr(start_date, "isoformat") else str(start_date)
    if end_date:
        params["observation_end"] = end_date.isoformat() if hasattr(end_date, "isoformat") else str(end_date)
    payload = _request_json("https://api.stlouisfed.org/fred/series/observations",
                            params=params)
    rows = []
    for item in payload.get("observations", []):
        value = item.get("value")
        if value in (None, ".", ""):
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        rows.append({"observed_at": item.get("date", ""), "metric": params["series_id"],
                     "value": numeric, "unit": "FRED series units",
                     "metadata": {"realtime_start": item.get("realtime_start"),
                                  "realtime_end": item.get("realtime_end")}})
    return {"source": "Federal Reserve Economic Data (FRED)", "rows": rows,
            "metadata": {"series_id": params["series_id"], "count": len(rows)}}


def fetch_eia_electricity(api_key, state="US", sector="IND", start_period=None, end_period=None):
    """Retrieve EIA v2 monthly electricity sales/price data.

    State facets use EIA's two-letter US state codes; US requests omit the state
    facet because the route's aggregate availability varies by dataset.
    """
    if not api_key:
        raise ValueError("EIA_API_KEY is not configured.")
    params = [
        ("api_key", str(api_key).strip()),
        ("frequency", "monthly"),
        ("data[]", "sales"),
        ("data[]", "price"),
        ("facets[sectorid][]", str(sector).upper()),
        ("sort[0][column]", "period"),
        ("sort[0][direction]", "desc"),
        ("length", "120"),
    ]
    if state and str(state).upper() != "US":
        params.append(("facets[stateid][]", str(state).upper()))
    if start_period:
        params.append(("start", str(start_period)))
    if end_period:
        params.append(("end", str(end_period)))
    payload = _request_json("https://api.eia.gov/v2/electricity/retail-sales/data/",
                            params=params)
    response = payload.get("response") or {}
    rows = []
    for item in response.get("data", []):
        for metric in ("sales", "price"):
            value = item.get(metric)
            if value in (None, ""):
                continue
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                continue
            rows.append({"observed_at": item.get("period", ""), "metric": metric,
                         "value": numeric, "unit": item.get(f"{metric}-units", ""),
                         "metadata": {"state": item.get("stateid", state),
                                      "sector": item.get("sectorid", sector),
                                      "sector_name": item.get("sectorName")}})
    return {"source": "US Energy Information Administration", "rows": rows,
            "metadata": {"route": "/v2/electricity/retail-sales/data/",
                         "total": response.get("total"), "state": state, "sector": sector}}


def fetch_aisstream_snapshot(api_key, bbox, capture_seconds=8, max_messages=300):
    """Capture bounded AIS positions plus static vessel identity/type data."""
    if not api_key:
        raise ValueError("AISSTREAM_API_KEY is not configured.")
    if len(bbox) != 4:
        raise ValueError("bbox must be [west, south, east, north].")
    try:
        import websocket
    except ImportError as exc:
        raise RuntimeError("Install websocket-client to use AISstream.") from exc
    west, south, east, north = [float(value) for value in bbox]
    if not all(math.isfinite(value) for value in (west, south, east, north)):
        raise ValueError("AISstream bounding box must contain finite coordinates.")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("AISstream bounding box coordinates are invalid.")
    capture_seconds = max(3, min(int(capture_seconds), 30))
    max_messages = max(1, min(int(max_messages), 2000))
    socket = websocket.create_connection("wss://stream.aisstream.io/v0/stream", timeout=3)
    vessels = {}
    message_count = 0
    try:
        socket.send(json.dumps({
            "APIKey": str(api_key).strip(),
            "BoundingBoxes": [[[south, west], [north, east]]],
            "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport", "ShipStaticData"],
        }))
        deadline = time.monotonic() + capture_seconds
        while time.monotonic() < deadline and message_count < max_messages:
            try:
                raw = socket.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if not raw:
                break
            try:
                item = json.loads(raw)
            except (TypeError, ValueError):
                continue
            provider_error = item.get("error") or item.get("Error")
            if provider_error:
                raise RuntimeError(f"AISstream rejected the subscription: {provider_error}")
            message = item.get("Message") or {}
            meta = item.get("MetaData") or {}
            mmsi = meta.get("MMSI")
            if not mmsi or not isinstance(message, dict):
                continue
            message_count += 1
            vessel = vessels.setdefault(str(mmsi), {"mmsi": str(mmsi)})
            vessel["ship_name"] = (meta.get("ShipName") or vessel.get("ship_name") or "").strip()
            vessel_type = message.get("ShipStaticData")
            if isinstance(vessel_type, dict):
                vessel["ship_type"] = vessel_type.get("Type", vessel.get("ship_type"))
                vessel["destination"] = (vessel_type.get("Destination") or vessel.get("destination") or "").strip()
                vessel["call_sign"] = (vessel_type.get("CallSign") or vessel.get("call_sign") or "").strip()
                vessel["ship_name"] = (vessel_type.get("Name") or vessel.get("ship_name") or "").strip()
            report = message.get("PositionReport") or message.get("StandardClassBPositionReport") or {}
            if report:
                vessel.update({
                    "latitude": report.get("Latitude"), "longitude": report.get("Longitude"),
                    "speed_over_ground": report.get("Sog"), "course_over_ground": report.get("Cog"),
                    "navigation_status": report.get("NavigationalStatus"),
                    "observed_at": meta.get("time_utc") or "",
                })
    finally:
        socket.close()
    rows = []
    for vessel in vessels.values():
        if vessel.get("latitude") is None or vessel.get("longitude") is None:
            continue
        rows.append({
            "observed_at": vessel.get("observed_at") or "",
            "metric": "vessel_position", "value": 1.0, "unit": "position report",
            "metadata": vessel,
        })
    return {"source": "AISstream", "rows": rows,
            "metadata": {"capture_seconds": capture_seconds, "message_count": message_count,
                         "vessels_with_positions": len(rows), "bbox": bbox,
                         "coverage_note": "Bounded live AIS sample with static vessel metadata where broadcast; not a complete vessel history."}}

def search_planet_scenes(api_key, bbox, start_date, end_date, max_cloud=40, limit=50):
    """Search Planet's imagery catalogue using its documented quick-search API.

    This searches metadata only. Download/ordering permissions and commercial
    entitlements remain controlled by the Planet account.
    """
    if not api_key:
        raise ValueError("PLANET_API_KEY is not configured.")
    if len(bbox) != 4:
        raise ValueError("bbox must be [west, south, east, north].")
    west, south, east, north = [float(value) for value in bbox]
    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [west, south], [east, south], [east, north],
            [west, north], [west, south],
        ]],
    }
    payload = {
        "item_types": ["PSScene"],
        "geometry": geometry,
        "filter": {
            "type": "AndFilter",
            "config": [
                {"type": "DateRangeFilter", "field_name": "acquired",
                 "config": {"gte": f"{start_date}T00:00:00Z", "lte": f"{end_date}T23:59:59Z"}},
                {"type": "RangeFilter", "field_name": "cloud_cover",
                 "config": {"lte": float(max_cloud) / 100.0}},
            ],
        },
    }
    response = requests.post(
        "https://api.planet.com/data/v1/quick-search",
        params={"_page_size": min(max(int(limit), 1), 100), "_sort": "acquired desc"},
        json=payload, auth=(str(api_key).strip(), ""),
        headers={**HEADERS, "Content-Type": "application/json"}, timeout=TIMEOUT,
    )
    response.raise_for_status()
    body = response.json()
    items = body.get("features") or body.get("items") or []
    return {"source": "Planet Data API", "items": items,
            "metadata": {"item_type": "PSScene", "bbox": bbox,
                         "start_date": str(start_date), "end_date": str(end_date),
                         "max_cloud_cover_percent": max_cloud,
                         "returned": len(items), "next": (body.get("_links") or {}).get("_next")}}




def get_planet_item_assets(api_key, item_id, item_type="PSScene"):
    """Inspect Planet asset availability and account permissions for one scene."""
    if not api_key:
        raise ValueError("PLANET_API_KEY is not configured.")
    item_id = str(item_id).strip()
    if not item_id or "/" in item_id:
        raise ValueError("A valid Planet item ID is required.")
    item_type = str(item_type).strip()
    if not item_type.isalnum():
        raise ValueError("Invalid Planet item type.")
    url = f"https://api.planet.com/data/v1/item-types/{item_type}/items/{item_id}/assets"
    try:
        response = requests.get(
            url, auth=(str(api_key).strip(), ""),
            headers=HEADERS, timeout=TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        raise RuntimeError(f"Planet asset lookup failed: {type(exc).__name__}") from None
    if not isinstance(payload, dict):
        raise ValueError("Planet returned an unexpected asset-list format.")
    assets = []
    for asset_type, details in payload.items():
        details = details if isinstance(details, dict) else {}
        links = details.get("_links") or {}
        assets.append({
            "asset_type": asset_type,
            "status": details.get("status", "unknown"),
            "has_activation_link": bool(links.get("activate")),
            "download_ready": bool(details.get("location")),
            "location": details.get("location"),
            "permissions": details.get("permissions"),
        })
    return {"item_id": item_id, "item_type": item_type, "assets": assets}


def fetch_planet_thumbnail(api_key, thumbnail_url, width=512):
    """Fetch a Planet scene preview without activating or downloading a paid asset."""
    if not api_key:
        raise ValueError("PLANET_API_KEY is not configured.")
    if not thumbnail_url or not str(thumbnail_url).startswith("https://"):
        raise ValueError("Planet did not provide a valid HTTPS thumbnail link.")
    response = requests.get(
        str(thumbnail_url),
        params={"api_key": str(api_key).strip(), "width": min(max(int(width), 128), 512)},
        headers={**HEADERS, "Accept": "image/png,image/jpeg"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    content_type = str(response.headers.get("Content-Type", "")).lower()
    if not content_type.startswith("image/"):
        raise ValueError("Planet thumbnail endpoint did not return an image.")
    if not response.content:
        raise ValueError("Planet returned an empty thumbnail.")
    return response.content


def search_nasa_cmr_granules(earthdata_token, bbox, start_date, end_date,
                             short_name="HLSL30", limit=100):
    """Search NASA CMR granule metadata using an Earthdata bearer token."""
    if not earthdata_token:
        raise ValueError("NASA_EARTHDATA_TOKEN is not configured.")
    if len(bbox) != 4:
        raise ValueError("bbox must be [west, south, east, north].")
    response = requests.get(
        "https://cmr.earthdata.nasa.gov/search/granules.json",
        params={
            "short_name": str(short_name).strip(),
            "bounding_box": ",".join(str(float(value)) for value in bbox),
            "temporal": f"{start_date}T00:00:00Z,{end_date}T23:59:59Z",
            "page_size": min(max(int(limit), 1), 2000),
            "sort_key": "-start_date",
        },
        headers={**HEADERS, "Authorization": f"Bearer {str(earthdata_token).strip()}"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    entries = (payload.get("feed") or {}).get("entry") or []
    return {"source": "NASA Earthdata CMR", "items": entries,
            "metadata": {"short_name": short_name, "bbox": bbox,
                         "start_date": str(start_date), "end_date": str(end_date),
                         "returned": len(entries)}}


def fetch_alpha_vantage_commodity(api_key, function="WTI", interval="monthly"):
    """Fetch documented Alpha Vantage commodity price history."""
    if not api_key:
        raise ValueError("ALPHAVANTAGE_API_KEY is not configured.")
    allowed = {"WTI", "BRENT", "NATURAL_GAS", "COPPER", "ALUMINUM",
               "WHEAT", "CORN", "COTTON", "SUGAR", "COFFEE"}
    function = str(function).upper()
    if function not in allowed:
        raise ValueError("Unsupported commodity function.")
    if interval not in {"daily", "weekly", "monthly"}:
        raise ValueError("interval must be daily, weekly or monthly.")
    payload = _request_json(
        "https://www.alphavantage.co/query",
        params={"function": function, "interval": interval,
                "apikey": str(api_key).strip()},
    )
    if payload.get("Error Message") or payload.get("Note") or payload.get("Information"):
        raise RuntimeError(str(payload.get("Error Message") or payload.get("Note") or payload.get("Information")))
    rows = []
    for item in payload.get("data", []):
        value = item.get("value")
        if value in (None, "", "."):
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        rows.append({
            "observed_at": item.get("date", ""), "metric": function,
            "value": numeric, "unit": payload.get("unit", "provider-defined commodity price unit"),
            "metadata": {"interval": payload.get("interval", interval),
                         "name": payload.get("name", function)},
        })
    return {"source": "Alpha Vantage Commodities", "rows": rows,
            "metadata": {"function": function, "interval": interval, "count": len(rows),
                         "unit": payload.get("unit")}}


def fetch_eia_series(api_key, series_id="PET.RWTC.D", length=120):
    """Retrieve a documented EIA APIv2 legacy-series-ID route.

    PET.RWTC.D is WTI Cushing spot price; PET.RBRTE.D is Brent spot price.
    """
    if not api_key:
        raise ValueError("EIA_API_KEY is not configured.")
    allowed = {"PET.RWTC.D", "PET.RBRTE.D"}
    series_id = str(series_id).upper()
    if series_id not in allowed:
        raise ValueError("Unsupported EIA petroleum series.")
    payload = _request_json(
        f"https://api.eia.gov/v2/seriesid/{series_id}/data/",
        params={"api_key": str(api_key).strip(), "length": min(max(int(length), 1), 5000),
                "sort[0][column]": "period", "sort[0][direction]": "desc"},
    )
    response = payload.get("response") or {}
    rows = []
    for item in response.get("data", []):
        value = item.get("value")
        if value in (None, ""):
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        rows.append({
            "observed_at": item.get("period", ""), "metric": series_id,
            "value": numeric, "unit": item.get("units", "provider-defined units"),
            "metadata": {"series_id": series_id, "series_name": item.get("series-description")},
        })
    return {"source": "US Energy Information Administration", "rows": rows,
            "metadata": {"series_id": series_id, "returned": len(rows)}}


def fetch_openweather_current(api_key, latitude, longitude, units="metric"):
    """Fetch current conditions from OpenWeather Current Weather Data API 2.5."""
    if not api_key:
        raise ValueError("OPENWEATHER_API_KEY is not configured.")
    if units not in {"standard", "metric", "imperial"}:
        raise ValueError("units must be standard, metric or imperial.")
    payload = _request_json(
        "https://api.openweathermap.org/data/2.5/weather",
        params={"lat": float(latitude), "lon": float(longitude),
                "appid": str(api_key).strip(), "units": units},
    )
    main = payload.get("main") or {}
    wind = payload.get("wind") or {}
    clouds = payload.get("clouds") or {}
    rain = payload.get("rain") or {}
    snow = payload.get("snow") or {}
    weather = (payload.get("weather") or [{}])[0]
    timestamp = payload.get("dt")
    if timestamp is None:
        raise ValueError("OpenWeather response did not include an observation timestamp.")
    observed_at = datetime.fromtimestamp(int(timestamp), timezone.utc).isoformat()
    temperature_unit = {"metric": "°C", "imperial": "°F", "standard": "K"}[units]
    rows = []
    values = [
        ("temperature", main.get("temp"), temperature_unit),
        ("feels_like", main.get("feels_like"), temperature_unit),
        ("humidity", main.get("humidity"), "%"),
        ("pressure", main.get("pressure"), "hPa"),
        ("wind_speed", wind.get("speed"), {"metric": "m/s", "imperial": "mph", "standard": "m/s"}[units]),
        ("wind_direction", wind.get("deg"), "degrees"),
        ("cloud_cover", clouds.get("all"), "%"),
        ("visibility", payload.get("visibility"), "m"),
        ("rain_1h", rain.get("1h"), "mm"),
        ("snow_1h", snow.get("1h"), "mm"),
    ]
    for metric, value, unit in values:
        if value is not None:
            rows.append({
                "observed_at": observed_at, "metric": metric,
                "value": float(value), "unit": unit,
                "metadata": {"weather": weather.get("description"),
                             "condition": weather.get("main"),
                             "provider_timestamp": int(timestamp),
                             "city": payload.get("name"),
                             "country": (payload.get("sys") or {}).get("country"),
                             "units": units, "source_product": "current_weather"},
            })
    return {"source": "OpenWeather", "rows": rows,
            "metadata": {"city": payload.get("name"), "country": (payload.get("sys") or {}).get("country"),
                         "weather": weather.get("description"), "timestamp": int(timestamp)}}


def fetch_openweather_forecast(api_key, latitude, longitude, units="metric", count=40):
    """Fetch 5-day/3-hour forecast from OpenWeather Forecast API 2.5."""
    if not api_key:
        raise ValueError("OPENWEATHER_API_KEY is not configured.")
    if units not in {"standard", "metric", "imperial"}:
        raise ValueError("units must be standard, metric or imperial.")
    payload = _request_json(
        "https://api.openweathermap.org/data/2.5/forecast",
        params={"lat": float(latitude), "lon": float(longitude),
                "appid": str(api_key).strip(), "units": units,
                "cnt": min(max(int(count), 1), 40)},
    )
    entries = payload.get("list") or []
    temperature_unit = {"metric": "°C", "imperial": "°F", "standard": "K"}[units]
    wind_unit = {"metric": "m/s", "imperial": "mph", "standard": "m/s"}[units]
    rows = []
    for entry in entries:
        timestamp = entry.get("dt")
        if timestamp is None:
            continue
        observed_at = datetime.fromtimestamp(int(timestamp), timezone.utc).isoformat()
        main = entry.get("main") or {}
        wind = entry.get("wind") or {}
        clouds = entry.get("clouds") or {}
        rain = entry.get("rain") or {}
        snow = entry.get("snow") or {}
        weather = (entry.get("weather") or [{}])[0]
        values = [
            ("forecast_temperature", main.get("temp"), temperature_unit),
            ("forecast_feels_like", main.get("feels_like"), temperature_unit),
            ("forecast_humidity", main.get("humidity"), "%"),
            ("forecast_pressure", main.get("pressure"), "hPa"),
            ("forecast_wind_speed", wind.get("speed"), wind_unit),
            ("forecast_wind_direction", wind.get("deg"), "degrees"),
            ("forecast_cloud_cover", clouds.get("all"), "%"),
            ("forecast_rain_3h", rain.get("3h"), "mm"),
            ("forecast_snow_3h", snow.get("3h"), "mm"),
        ]
        for metric, value, unit in values:
            if value is not None:
                rows.append({
                    "observed_at": observed_at,
                    "metric": metric, "value": float(value), "unit": unit,
                    "metadata": {"provider_timestamp": int(timestamp),
                                 "weather": weather.get("description"),
                                 "condition": weather.get("main"),
                                 "city": (payload.get("city") or {}).get("name"),
                                 "units": units, "source_product": "5_day_3_hour_forecast"},
                })
    return {"source": "OpenWeather Forecast", "rows": rows,
            "metadata": {"returned_intervals": len(entries),
                         "city": (payload.get("city") or {}).get("name"),
                         "forecast_step": "3 hours"}}

def fetch_nasa_power_daily(latitude, longitude, start_date=None, end_date=None):
    """Fetch NASA POWER daily point climate and solar context for an asset.

    POWER is gridded environmental context, not a direct measurement at the
    facility. Its daily service is available without a NASA API key.
    """
    end_date = end_date or date.today() - timedelta(days=2)
    start_date = start_date or end_date - timedelta(days=29)
    if start_date > end_date:
        raise ValueError("NASA POWER start date must be on or before end date.")
    parameters = [
        "T2M", "T2M_MAX", "T2M_MIN", "RH2M", "PRECTOTCORR",
        "WS10M", "ALLSKY_SFC_SW_DWN",
    ]
    payload = _request_json(
        "https://power.larc.nasa.gov/api/temporal/daily/point",
        params={
            "parameters": ",".join(parameters),
            "community": "RE",
            "longitude": float(longitude),
            "latitude": float(latitude),
            "start": start_date.strftime("%Y%m%d"),
            "end": end_date.strftime("%Y%m%d"),
            "format": "JSON",
            "time-standard": "UTC",
        },
    )
    properties = payload.get("properties") or {}
    parameter_values = properties.get("parameter") or {}
    units = properties.get("parameter_units") or {}
    labels = {
        "T2M": "air_temperature_mean",
        "T2M_MAX": "air_temperature_max",
        "T2M_MIN": "air_temperature_min",
        "RH2M": "relative_humidity",
        "PRECTOTCORR": "precipitation_corrected",
        "WS10M": "wind_speed_10m",
        "ALLSKY_SFC_SW_DWN": "surface_solar_irradiance",
    }
    rows = []
    for parameter in parameters:
        values = parameter_values.get(parameter) or {}
        for day, raw_value in values.items():
            try:
                numeric = float(raw_value)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(numeric) or numeric <= -900:
                continue
            rows.append({
                "observed_at": f"{day[:4]}-{day[4:6]}-{day[6:8]}",
                "metric": labels[parameter],
                "value": numeric,
                "unit": units.get(parameter, ""),
                "metadata": {
                    "provider_parameter": parameter,
                    "latitude": float(latitude),
                    "longitude": float(longitude),
                    "community": "RE",
                    "time_standard": "UTC",
                    "source_product": "NASA POWER daily point",
                    "spatial_resolution_note": "Gridded environmental estimate; not an on-site sensor reading.",
                },
            })
    return {
        "source": "NASA POWER Daily",
        "rows": rows,
        "metadata": {
            "latitude": float(latitude), "longitude": float(longitude),
            "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
            "parameters": parameters, "returned_observations": len(rows),
            "time_standard": "UTC",
        },
    }


def fetch_firms_hotspots(api_key, bbox, source="VIIRS_NOAA21_NRT", day_range=1, timeout=30):
    """Fetch bounded NASA FIRMS VIIRS hotspot detections near one monitored asset.

    Hotspots are environmental context only, not proof of a facility incident.
    """
    import csv
    from io import StringIO

    if not api_key or not str(api_key).strip():
        raise ValueError("NASA FIRMS MAP_KEY is not configured.")
    allowed_sources = {
        "VIIRS_NOAA21_NRT", "VIIRS_NOAA20_NRT", "VIIRS_SNPP_NRT",
        "MODIS_NRT", "MODIS_SP", "VIIRS_NOAA21_SP", "VIIRS_NOAA20_SP",
        "VIIRS_SNPP_SP",
    }
    if source not in allowed_sources:
        raise ValueError("Unsupported NASA FIRMS source.")
    if len(bbox) != 4:
        raise ValueError("bbox must be [west, south, east, north].")
    west, south, east, north = [float(value) for value in bbox]
    if not (-180 <= west <= 180 and -180 <= east <= 180
            and -90 <= south <= 90 and -90 <= north <= 90
            and west < east and south < north):
        raise ValueError("Invalid FIRMS bounding box.")
    day_range = int(day_range)
    if not 1 <= day_range <= 5:
        raise ValueError("FIRMS day_range must be between 1 and 5.")
    key = str(api_key).strip()
    url = (
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
        f"{key}/{source}/{west:.5f},{south:.5f},{east:.5f},{north:.5f}/{day_range}"
    )
    try:
        response = requests.get(url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        message = str(exc)
        for variant in (key, quote(key, safe=""), quote_plus(key)):
            message = message.replace(variant, "[REDACTED]")
        raise RuntimeError(f"NASA FIRMS request failed: {type(exc).__name__}: {message}") from None

    reader = csv.DictReader(StringIO(response.text))
    if not reader.fieldnames or "latitude" not in reader.fieldnames or "longitude" not in reader.fieldnames:
        raise ValueError("NASA FIRMS returned an unexpected CSV response.")
    rows = []
    for item in reader:
        try:
            latitude = float(item["latitude"])
            longitude = float(item["longitude"])
        except (TypeError, ValueError, KeyError):
            continue
        if not (math.isfinite(latitude) and math.isfinite(longitude)
                and -90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        acq_date = str(item.get("acq_date") or "").strip()
        acq_time = str(item.get("acq_time") or "").strip().zfill(4)
        observed_at = f"{acq_date}T{acq_time[:2]}:{acq_time[2:4]}:00Z" if acq_date and len(acq_time) == 4 else acq_date
        try:
            frp = float(item.get("frp")) if item.get("frp") not in (None, "") else None
        except (TypeError, ValueError):
            frp = None
        rows.append({
            "observed_at": observed_at,
            "metric": "thermal_hotspot_detection",
            "value": 1.0,
            "unit": "satellite hotspot detection",
            "metadata": {
                "latitude": latitude, "longitude": longitude,
                "confidence": item.get("confidence"), "frp_mw": frp,
                "brightness_ti4": item.get("bright_ti4"), "brightness_ti5": item.get("bright_ti5"),
                "scan_km": item.get("scan"), "track_km": item.get("track"),
                "satellite": item.get("satellite"), "instrument": item.get("instrument"),
                "daynight": item.get("daynight"), "source_product": source,
                "interpretation": "Environmental hotspot context only; not verified facility activity.",
            },
        })
    return {
        "source": f"NASA FIRMS {source}", "rows": rows,
        "metadata": {"source_product": source, "bbox": [west, south, east, north],
                     "day_range": day_range, "count": len(rows),
                     "data_type": "satellite thermal hotspot detections"},
    }
