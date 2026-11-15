"""Automated two-date Sentinel-2 multispectral asset monitoring."""
import json
from datetime import datetime, timedelta, timezone

import redeye_imagery as imagery
import redeye_raster as raster
import redeye_sentinelhub as sentinelhub
from redeye_object_store import ObjectStore


def _token(secrets):
    ids = secrets.get_secret_values("SENTINEL_HUB_CLIENT_ID")
    keys = secrets.get_secret_values("SENTINEL_HUB_CLIENT_SECRET")
    failures = []
    for client_id in ids:
        for client_secret in keys:
            try:
                return sentinelhub.access_token(client_id, client_secret)
            except Exception as exc:
                failures.append(type(exc).__name__)
    raise RuntimeError("No valid Sentinel Hub credential pair: " + (", ".join(failures) or "credentials not configured"))


def _fetch_usable(token, bbox, target_date, window_days, max_cloud, width, height):
    failures = []
    for offset in (0, 5, 10, 15):
        candidate = target_date - timedelta(days=offset)
        try:
            scene = raster.fetch_multispectral(token, bbox, candidate,
                window_days=window_days, max_cloud=max_cloud, width=width, height=height)
            if scene["metadata"]["valid_pixel_fraction"] < 0.05:
                failures.append(f"{candidate}: insufficient clear pixels")
                continue
            scene["metadata"]["requested_date_fallback_days"] = offset
            return scene
        except Exception as exc:
            failures.append(f"{candidate}: {type(exc).__name__}")
    raise RuntimeError("No usable satellite mosaic found in fallback windows (" + "; ".join(failures) + ")")


def collect_raster_change(asset, secrets, storage, object_store=None,
                          reference_days=30, radius_km=3, window_days=3,
                          max_cloud=40, width=1024, height=1024):
    """Fetch two mosaics, mask invalid pixels, calculate spectral shifts and persist outputs."""
    from datetime import date
    today = datetime.now(timezone.utc).date()
    reference_date = today - timedelta(days=int(reference_days))
    bbox = imagery.point_buffer_bbox(asset["latitude"], asset["longitude"], radius_km)
    token = _token(secrets)
    current = _fetch_usable(token, bbox, today, window_days, max_cloud, width, height)
    previous = _fetch_usable(token, bbox, reference_date, window_days, max_cloud, width, height)
    if current["bands"]["red"].shape != previous["bands"]["red"].shape:
        raise ValueError("Current and reference raster grids have different dimensions.")
    if current["crs"] != previous["crs"] or current["transform"] != previous["transform"]:
        raise ValueError("Current and reference rasters are not on the same geospatial grid; refusing an unregistered comparison.")
    comparison = raster.compare_multispectral(previous, current)
    store = object_store or ObjectStore()
    prefix = f"assets/{asset['id']}/sentinel2"
    current_ref = store.put_bytes(raster.geotiff_bytes(current),
        f"{prefix}/{today.isoformat()}-multispectral.tif", "image/tiff")
    previous_ref = store.put_bytes(raster.geotiff_bytes(previous),
        f"{prefix}/{reference_date.isoformat()}-multispectral.tif", "image/tiff")
    result_payload = {
        "asset_id": asset["id"], "asset_name": asset["name"],
        "current": current["metadata"], "reference": previous["metadata"],
        "comparison": comparison, "bbox": bbox,
        "current_object": current_ref, "reference_object": previous_ref,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    result_ref = store.put_bytes(json.dumps(result_payload, indent=2, default=str).encode(),
        f"{prefix}/{today.isoformat()}-change-report.json", "application/json")
    stored = storage.save_raster_product(
        asset["id"], "sentinel2_multispectral_change",
        current["metadata"]["requested_date"], previous["metadata"]["requested_date"],
        result_ref, result_payload,
    )
    rows = []
    for index_name, result in comparison["comparisons"].items():
        rows.extend([
            {"observed_at": today.isoformat(), "metric": f"{index_name.lower()}_mean_current",
             "value": comparison["current_summary"][index_name]["mean"], "unit": "index",
             "metadata": {"reference_date": previous["metadata"]["requested_date"],
                          "valid_pixels": result["valid_pixels"]}},
            {"observed_at": today.isoformat(), "metric": f"{index_name.lower()}_changed_percent",
             "value": result["changed_percent_of_valid_pixels"], "unit": "% of valid pixels",
             "metadata": {"reference_date": previous["metadata"]["requested_date"],
                          "threshold": result["threshold"]}},
        ])
    saved_observations = storage.save_external_observations(
        asset["id"], "Sentinel-2 multispectral analysis", rows)
    return {
        "asset": asset["name"], "reference_date": previous["metadata"]["requested_date"],
        "current_date": current["metadata"]["requested_date"],
        "comparison": comparison, "raster_product_id": stored["id"],
        "saved_observations": saved_observations,
        "stored_result": result_ref,
    }
