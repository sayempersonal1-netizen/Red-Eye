from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import urlparse

import requests

PLANET_API = "https://api.planet.com/data/v1"
PLANET_ITEM_TYPES = {"PSScene","SkySatScene","SkySatCollect","TanagerScene","TanagerMethane","PelicanScene"}


def planet_catalog_search(
    latitude: float, longitude: float, api_key: str, *,
    start_date: str, end_date: str, item_type: str = "PSScene",
    cloud_cover_max: float | None = None, limit: int = 50, http: Any = requests,
) -> dict[str, Any]:
    """Search Planet Data API catalog only. Never activates or downloads a paid asset."""
    key=str(api_key or "").strip()
    if not key: raise ValueError("Planet API key is not configured.")
    lat,lon=float(latitude),float(longitude)
    if not (-90<=lat<=90 and -180<=lon<=180): raise ValueError("Invalid latitude or longitude.")
    if item_type not in PLANET_ITEM_TYPES: raise ValueError("Unsupported Planet item type.")
    try:
        start=date.fromisoformat(str(start_date))
        end=date.fromisoformat(str(end_date))
    except ValueError as exc:
        raise ValueError("Use valid ISO dates (YYYY-MM-DD).") from exc
    if start>end: raise ValueError("Start date must not be after end date.")
    if (end-start).days>730: raise ValueError("Limit each catalog search to a 2-year date window.")
    if cloud_cover_max is not None and not 0<=float(cloud_cover_max)<=1:
        raise ValueError("Cloud-cover threshold must be between 0 and 1.")
    filters=[
        {"type":"DateRangeFilter","field_name":"acquired",
         "config":{"gte":start.isoformat()+"T00:00:00Z","lte":end.isoformat()+"T23:59:59Z"}},
        {"type":"GeometryFilter","field_name":"geometry","relation":"intersects",
         "config":{"type":"Point","coordinates":[lon,lat]}},
    ]
    if cloud_cover_max is not None and item_type != "TanagerMethane":
        filters.append({"type":"RangeFilter","field_name":"cloud_cover","config":{"lte":float(cloud_cover_max)}})
    payload={"item_types":[item_type],"filter":{"type":"AndFilter","config":filters}}
    response=http.post(
        PLANET_API+"/quick-search",
        params={"_page_size":max(1,min(int(limit),100)),"_sort":"acquired desc"},
        json=payload,auth=(key,""),headers={"Content-Type":"application/json"},
        timeout=(10,45),
    )
    response.raise_for_status()
    data=response.json()
    features=data.get("features",[])
    if not isinstance(features,list): raise RuntimeError("Planet returned an unexpected catalog response.")
    results=[]
    for feature in features:
        if not isinstance(feature,dict): continue
        props=feature.get("properties") or {}
        links=feature.get("_links") or {}
        assets=feature.get("assets") or {}
        permissions=feature.get("_permissions") or []
        results.append({
            "id":feature.get("id"),"item_type":feature.get("item_type") or item_type,
            "acquired":props.get("acquired"),"published":props.get("published"),
            "cloud_cover":props.get("cloud_cover"),"quality_category":props.get("quality_category"),
            "gsd":props.get("gsd"),"sun_azimuth":props.get("sun_azimuth"),
            "sun_elevation":props.get("sun_elevation"),"satellite_id":props.get("satellite_id"),
            "instrument":props.get("instrument"),"thumbnail_url":links.get("thumbnail"),
            "item_url":links.get("_self"),"assets":assets,"permissions":permissions,
            "geometry":feature.get("geometry"),
        })
    return {"source":"Planet Data API","source_url":"https://docs.planet.com/develop/apis/data/",
            "query":{"latitude":lat,"longitude":lon,"start_date":start_date,"end_date":end_date,
                     "item_type":item_type,"cloud_cover_max":cloud_cover_max},
            "count":len(results),"features":results,"next_page":(data.get("_links") or {}).get("_next")}


def planet_fetch_preview(thumbnail_url: str, api_key: str, *, http: Any = requests) -> bytes:
    """Fetch an advertised thumbnail through the server; no asset activation or full-resolution download."""
    key=str(api_key or "").strip()
    if not key: raise ValueError("Planet API key is not configured.")
    parsed=urlparse(str(thumbnail_url or ""))
    if parsed.scheme!="https" or not ((parsed.hostname or "")=="planet.com" or (parsed.hostname or "").endswith(".planet.com")):
        raise ValueError("Preview URL is not an approved Planet HTTPS host.")
    response=http.get(thumbnail_url,auth=(key,""),timeout=(10,35))
    response.raise_for_status()
    content_type=response.headers.get("Content-Type","").lower()
    if not content_type.startswith("image/"):
        raise RuntimeError("Planet preview endpoint did not return an image.")
    content=response.content
    if not content or len(content)>8_000_000:
        raise RuntimeError("Planet preview was empty or exceeded the 8 MB safety limit.")
    return content
