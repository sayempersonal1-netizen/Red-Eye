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


def collect_stac_pair(asset, previous_item, current_item, bbox, storage,
                      object_store=None, width=1024, height=1024, threshold=0.15):
    """Ingest two public STAC COG scenes, mask QA pixels, compare, and persist artifacts."""
    import json
    from datetime import datetime, timezone

    previous = raster.fetch_stac_scene(previous_item, bbox, width, height)
    current = raster.fetch_stac_scene(current_item, bbox, width, height)
    if previous["bands"]["red"].shape != current["bands"]["red"].shape:
        raise ValueError("Selected STAC scenes did not resolve to a common grid.")
    if previous["crs"] != current["crs"] or previous["transform"] != current["transform"]:
        raise ValueError("Selected STAC scenes are not registered to the same geospatial grid.")
    comparison = raster.compare_multispectral(previous, current, threshold=threshold)
    store = object_store or ObjectStore()
    prefix = f"assets/{asset['id']}/earth-search/{current_item.get('collection') or 'unknown'}"
    previous_date = previous["metadata"].get("acquisition_timestamp") or previous["metadata"].get("scene_id")
    current_date = current["metadata"].get("acquisition_timestamp") or current["metadata"].get("scene_id")
    previous_ref = store.put_bytes(raster.geotiff_bytes(previous),
        f"{prefix}/{previous['metadata']['scene_id']}-multispectral.tif", "image/tiff")
    current_ref = store.put_bytes(raster.geotiff_bytes(current),
        f"{prefix}/{current['metadata']['scene_id']}-multispectral.tif", "image/tiff")
    change_ref = store.put_bytes(raster.change_geotiff_bytes(previous, current),
        f"{prefix}/{current['metadata']['scene_id']}-spectral-change.tif", "image/tiff")
    payload = {
        "asset_id": asset["id"], "asset_name": asset["name"],
        "previous": previous["metadata"], "current": current["metadata"],
        "comparison": comparison, "bbox": bbox,
        "previous_object": previous_ref, "current_object": current_ref,
        "change_object": change_ref,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    report_ref = store.put_bytes(json.dumps(payload, indent=2, default=str).encode(),
        f"{prefix}/{current['metadata']['scene_id']}-change-report.json", "application/json")
    stored = storage.save_raster_product(
        asset["id"], ("landsat_stac_multispectral_change" if "landsat" in str(current_item.get("collection") or "").lower() else "sentinel2_stac_multispectral_change"),
        str(current_date), str(previous_date), report_ref, payload,
    )
    observed_at = str(current_date)
    rows = []
    for index_name, result in comparison["comparisons"].items():
        current_summary = comparison["current_summary"][index_name]
        rows.extend([
            {"observed_at": observed_at, "metric": f"{index_name.lower()}_mean_current",
             "value": current_summary["mean"], "unit": "index",
             "metadata": {"reference_scene": previous["metadata"]["scene_id"],
                          "current_scene": current["metadata"]["scene_id"],
                          "valid_pixels": result["valid_pixels"]}},
            {"observed_at": observed_at, "metric": f"{index_name.lower()}_changed_percent",
             "value": result["changed_percent_of_valid_pixels"], "unit": "% of valid pixels",
             "metadata": {"reference_scene": previous["metadata"]["scene_id"],
                          "current_scene": current["metadata"]["scene_id"],
                          "threshold": result["threshold"]}},
        ])
    source_name = "Landsat" if "landsat" in str(current_item.get("collection") or "").lower() else "Sentinel-2"
    saved = storage.save_external_observations(asset["id"], f"{source_name} STAC multispectral analysis", rows)
    return {"asset": asset["name"], "previous": previous["metadata"],
            "current": current["metadata"], "comparison": comparison,
            "raster_product_id": stored["id"], "saved_observations": saved,
            "stored_result": report_ref, "previous_object": previous_ref,
            "current_object": current_ref, "change_object": change_ref}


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
    change_ref = store.put_bytes(raster.change_geotiff_bytes(previous, current),
        f"{prefix}/{today.isoformat()}-spectral-change.tif", "image/tiff")
    result_payload = {
        "asset_id": asset["id"], "asset_name": asset["name"],
        "current": current["metadata"], "reference": previous["metadata"],
        "comparison": comparison, "bbox": bbox,
        "current_object": current_ref, "reference_object": previous_ref,
        "change_object": change_ref,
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
        "stored_result": result_ref, "change_object": change_ref,
        "current_object": current_ref, "reference_object": previous_ref,
    }
