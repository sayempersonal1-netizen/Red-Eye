"""One-click, best-effort collection pipeline for a registered RED EYE asset.

Each connector is isolated: one provider failure does not stop other sources.
All successful records are persisted with their original source and timestamps.
"""
from datetime import date, timedelta
from urllib.parse import quote, quote_plus


def _try_keys(keys, operation):
    errors = []
    for index, key in enumerate(keys or [], start=1):
        try:
            return operation(key), index
        except Exception as exc:
            errors.append(f"credential {index}: {type(exc).__name__}")
    raise RuntimeError("; ".join(errors) if errors else "No credential configured")


def _safe_error(exc, secrets):
    """Format provider diagnostics without ever echoing configured credentials."""
    message = f"{type(exc).__name__}: {exc}"
    for name in getattr(secrets, "SUPPORTED_KEYS", {}):
        try:
            values = secrets.get_secret_values(name)
        except Exception:
            values = []
        for value in values or []:
            secret = str(value).strip()
            if not secret:
                continue
            for variant in (secret, quote(secret, safe=""), quote_plus(secret)):
                message = message.replace(variant, "[REDACTED]")
    return message


def _market_context_for_asset(asset):
    """Select defensible public macro and commodity benchmarks by asset sector."""
    sector = str(asset.get("sector", "")).strip().lower()
    asset_type = str(asset.get("asset_type", "")).strip().lower()
    text = f"{sector} {asset_type}"

    if any(term in text for term in ("oil", "energy", "refinery", "fuel", "lng", "power")):
        return {"fred": "DCOILWTICO", "eia": True, "alpha": "WTI"}
    if any(term in text for term in ("mining", "mine", "raw material", "metal")):
        return {"fred": "INDPRO", "eia": False, "alpha": "COPPER"}
    if any(term in text for term in ("agriculture", "farm", "food", "grain")):
        return {"fred": "CPIAUCSL", "eia": False, "alpha": "WHEAT"}
    if any(term in text for term in ("manufacturing", "industry", "factory", "industrial")):
        return {"fred": "INDPRO", "eia": False, "alpha": "ALUMINUM"}
    if any(term in text for term in ("transportation", "logistics", "maritime", "shipping", "port", "harbour", "harbor", "vessel", "terminal")):
        return {"fred": "DCOILWTICO", "eia": True, "alpha": "WTI"}
    if any(term in text for term in ("retail", "commercial", "shopping", "warehouse", "distribution")):
        return {"fred": "RSAFS", "eia": False, "alpha": None}
    return {"fred": "INDPRO", "eia": False, "alpha": None}


def collect_asset(asset, storage, secrets, lookback_days=30, radius_km=5):
    import redeye_data as data
    import redeye_imagery as imagery

    today = date.today()
    market_context = _market_context_for_asset(asset)
    start = today - timedelta(days=int(lookback_days))
    results = []

    def record(name, operation):
        try:
            details = operation()
            results.append({"provider": name, "status": "success", "details": details or ""})
        except Exception as exc:
            results.append({"provider": name, "status": "unavailable",
                            "details": _safe_error(exc, secrets)})

    def save_result(result):
        saved = storage.save_external_observations(
            asset["id"], result["source"], result.get("rows", []),
        )
        return f"saved {saved} observations"

    def open_meteo():
        result = data.fetch_historical_weather(
            asset["latitude"], asset["longitude"], start, today - timedelta(days=5),
        )
        return save_result(result)
    record("Open-Meteo historical weather", open_meteo)

    def nasa_power():
        result = data.fetch_nasa_power_daily(
            asset["latitude"], asset["longitude"], start, today - timedelta(days=2),
        )
        return save_result(result)
    record("NASA POWER daily climate and solar context", nasa_power)

    ow_keys = secrets.get_secret_values("OPENWEATHER_API_KEY")
    if ow_keys:
        def openweather():
            result, slot = _try_keys(ow_keys, lambda key: data.fetch_openweather_current(
                key, asset["latitude"], asset["longitude"], "metric"))
            return save_result(result) + f" (credential slot {slot})"
        record("OpenWeather current conditions", openweather)
        def forecast():
            result, slot = _try_keys(ow_keys, lambda key: data.fetch_openweather_forecast(
                key, asset["latitude"], asset["longitude"], "metric"))
            return save_result(result) + f" (credential slot {slot})"
        record("OpenWeather 5-day forecast", forecast)
    else:
        results.append({"provider": "OpenWeather", "status": "skipped", "details": "No API key configured"})

    def osm():
        result = data.fetch_osm_context(
            asset["latitude"], asset["longitude"], float(radius_km) * 1000,
        )
        rows = [{
            "observed_at": today.isoformat(), "metric": "mapped_feature",
            "value": 1.0, "unit": item.get("category", "feature"),
            "metadata": item,
        } for item in result.get("features", [])]
        saved = storage.save_external_observations(asset["id"], result["source"], rows)
        return f"{len(result.get('features', []))} mapped features; saved {saved}"
    record("OpenStreetMap infrastructure context", osm)

    for label, collection in imagery.COLLECTIONS.items():
        def search_stac(collection=collection, label=label):
            result = imagery.search_catalogue(
                asset["latitude"], asset["longitude"], radius_km,
                start, today, collection=collection, max_cloud=60, limit=40,
            )
            saved = storage.save_scenes(asset["id"], result["items"])
            return f"{len(result['items'])} scenes discovered; {len(saved)} scene records saved"
        record(f"{label} catalogue", search_stac)

    fred_keys = secrets.get_secret_values("FRED_API_KEY")
    if fred_keys and market_context["fred"]:
        fred_series = market_context["fred"]
        def fred():
            result, slot = _try_keys(fred_keys, lambda key: data.fetch_fred_observations(
                key, fred_series, start, today))
            return save_result(result) + f" · {fred_series} (credential slot {slot})"
        record(f"FRED {fred_series} economic context", fred)
    elif not fred_keys:
        results.append({"provider": "FRED", "status": "skipped", "details": "No API key configured"})
    else:
        results.append({"provider": "FRED", "status": "skipped", "details": "No FRED benchmark selected for this asset sector"})

    eia_keys = secrets.get_secret_values("EIA_API_KEY")
    if eia_keys and market_context["eia"]:
        def eia():
            result, slot = _try_keys(eia_keys, lambda key: data.fetch_eia_series(key, "PET.RWTC.D"))
            return save_result(result) + f" (credential slot {slot})"
        record("EIA WTI energy benchmark", eia)
    elif not eia_keys:
        results.append({"provider": "EIA", "status": "skipped", "details": "No API key configured"})
    else:
        results.append({"provider": "EIA", "status": "skipped", "details": "Petroleum benchmarks are not relevant to this asset sector"})

    alpha_keys = secrets.get_secret_values("ALPHAVANTAGE_API_KEY")
    alpha_function = market_context["alpha"]
    if alpha_keys and alpha_function:
        def alpha():
            result, slot = _try_keys(alpha_keys, lambda key: data.fetch_alpha_vantage_commodity(
                key, alpha_function, "monthly"))
            return save_result(result) + f" · {alpha_function} benchmark (credential slot {slot})"
        record(f"Alpha Vantage {alpha_function} commodity context", alpha)
    elif not alpha_keys:
        results.append({"provider": "Alpha Vantage", "status": "skipped", "details": "No API key configured"})
    else:
        results.append({"provider": "Alpha Vantage", "status": "skipped", "details": "No selected commodity benchmark for this asset sector"})

    earthdata_tokens = secrets.get_secret_values("NASA_EARTHDATA_TOKEN")
    if earthdata_tokens:
        for collection in ("HLSL30", "HLSS30"):
            def cmr(collection=collection):
                bbox = imagery.point_buffer_bbox(asset["latitude"], asset["longitude"], radius_km)
                result, slot = _try_keys(earthdata_tokens, lambda token: data.search_nasa_cmr_granules(
                    token, bbox, start, today, collection))
                rows = [{
                    "observed_at": item.get("time_start") or today.isoformat(),
                    "metric": "nasa_hls_granule", "value": 1.0, "unit": "granule",
                    "metadata": {"granule_id": item.get("producer_granule_id"),
                                 "collection": collection, "links": item.get("links")},
                } for item in result["items"]]
                saved = storage.save_external_observations(asset["id"], result["source"], rows)
                return f"{len(result['items'])} granules; saved {saved} (credential slot {slot})"
            record(f"NASA Earthdata {collection} catalogue", cmr)
    else:
        results.append({"provider": "NASA Earthdata", "status": "skipped", "details": "No Earthdata token configured"})

    ais_keys = secrets.get_secret_values("AISSTREAM_API_KEY")
    sector_text = (str(asset.get("sector", "")) + " " + str(asset.get("asset_type", ""))).lower()
    if ais_keys and any(term in sector_text for term in ("maritime", "port", "harbour", "harbor", "shipping", "vessel")):
        def ais():
            bbox = imagery.point_buffer_bbox(asset["latitude"], asset["longitude"], radius_km)
            result, slot = _try_keys(ais_keys, lambda key: data.fetch_aisstream_snapshot(
                key, bbox, capture_seconds=5, max_messages=150))
            saved = storage.save_external_observations(asset["id"], result["source"], result["rows"])
            return f"{len(result['rows'])} live vessel reports; saved {saved} (credential slot {slot})"
        record("AISstream live vessel snapshot", ais)
    elif not ais_keys:
        results.append({"provider": "AISstream", "status": "skipped", "details": "No AISstream API key configured"})
    else:
        results.append({"provider": "AISstream", "status": "skipped", "details": "Not applicable to this asset type"})

    firms_keys = secrets.get_secret_values("MAP_KEY") + secrets.get_secret_values("NASA_FIRMS_MAP_KEY")
    firms_keys = list(dict.fromkeys(firms_keys))
    if firms_keys:
        def firms():
            bbox = imagery.point_buffer_bbox(asset["latitude"], asset["longitude"], radius_km)
            result, slot = _try_keys(firms_keys, lambda key: data.fetch_firms_hotspots(
                key, bbox, source="VIIRS_NOAA21_NRT", day_range=1))
            saved = storage.save_external_observations(asset["id"], result["source"], result["rows"])
            return f"{len(result['rows'])} nearby satellite hotspot detections; saved {saved} environmental-context records (credential slot {slot})"
        record("NASA FIRMS environmental hotspot context", firms)
    else:
        results.append({"provider": "NASA FIRMS", "status": "skipped", "details": "No MAP_KEY configured"})

    planet_keys = secrets.get_secret_values("PLANET_API_KEY")
    if planet_keys:
        def planet():
            bbox = imagery.point_buffer_bbox(asset["latitude"], asset["longitude"], radius_km)
            result, slot = _try_keys(planet_keys, lambda key: data.search_planet_scenes(
                key, bbox, start, today, max_cloud=60, limit=40))
            rows = []
            for item in result["items"]:
                props = item.get("properties") or {}
                if props.get("acquired"):
                    rows.append({
                        "observed_at": props["acquired"], "metric": "planet_scene",
                        "value": 1.0, "unit": "scene",
                        "metadata": {"scene_id": item.get("id"),
                                     "cloud_cover": props.get("cloud_cover"),
                                     "gsd": props.get("gsd"),
                                     "thumbnail": (item.get("_links") or {}).get("thumbnail")},
                    })
            saved = storage.save_external_observations(asset["id"], result["source"], rows)
            return f"{len(result['items'])} scenes; saved {saved} (credential slot {slot})"
        record("Planet commercial imagery catalogue", planet)
    else:
        results.append({"provider": "Planet", "status": "skipped", "details": "No Planet API key configured"})

    return {
        "asset_id": asset["id"], "asset_name": asset["name"],
        "started_period": start.isoformat(), "ended_period": today.isoformat(),
        "results": results,
        "successful": sum(item["status"] == "success" for item in results),
        "unavailable": sum(item["status"] == "unavailable" for item in results),
        "skipped": sum(item["status"] == "skipped" for item in results),
    }
