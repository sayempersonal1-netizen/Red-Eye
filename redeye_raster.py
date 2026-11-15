"""Automated Sentinel-2 multispectral acquisition and deterministic change analysis.

The Process API returns a georeferenced multi-band GeoTIFF. SCL classes are used
to exclude clouds, cirrus, cloud shadows, snow/ice and invalid pixels.
"""
from datetime import date, timedelta
from io import BytesIO

import numpy as np
import requests
import rasterio
from rasterio.io import MemoryFile

from redeye_vision import ndvi, ndwi, ndbi, compare_index_layers, summarize_index

PROCESS_URL = "https://services.sentinel-hub.com/api/v1/process"
TIMEOUT = 120

EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: [{ bands: ["B02", "B03", "B04", "B08", "B11", "SCL"],
              units: ["REFLECTANCE", "REFLECTANCE", "REFLECTANCE", "REFLECTANCE", "REFLECTANCE", "DN"] }],
    output: { bands: 6, sampleType: "FLOAT32" }
  };
}
function evaluatePixel(s) {
  return [s.B04, s.B03, s.B02, s.B08, s.B11, s.SCL];
}
"""


def fetch_multispectral(token, bbox, observation_date, window_days=3,
                        max_cloud=40, width=1024, height=1024, timeout=TIMEOUT):
    if not token:
        raise ValueError("Sentinel Hub access token is required.")
    if not isinstance(observation_date, date):
        raise TypeError("observation_date must be datetime.date.")
    if len(bbox) != 4 or float(bbox[0]) >= float(bbox[2]) or float(bbox[1]) >= float(bbox[3]):
        raise ValueError("bbox must be west, south, east, north with positive area.")
    start = observation_date - timedelta(days=int(window_days))
    end = observation_date + timedelta(days=int(window_days))
    payload = {
        "input": {
            "bounds": {"bbox": [float(v) for v in bbox],
                       "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
            "data": [{"type": "sentinel-2-l2a", "dataFilter": {
                "timeRange": {"from": f"{start.isoformat()}T00:00:00Z",
                              "to": f"{end.isoformat()}T23:59:59Z"},
                "maxCloudCoverage": int(max_cloud), "mosaickingOrder": "leastCC",
            }}],
        },
        "output": {"width": int(width), "height": int(height),
                   "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
        "evalscript": EVALSCRIPT,
    }
    response = requests.post(PROCESS_URL, json=payload,
        headers={"Authorization": f"Bearer {token}", "Accept": "image/tiff"}, timeout=timeout)
    if response.status_code in (401, 403):
        raise PermissionError("Sentinel Hub denied multispectral access; check credentials and plan entitlement.")
    if response.status_code == 404:
        raise LookupError("No usable Sentinel-2 imagery was returned for this date window.")
    response.raise_for_status()
    try:
        with MemoryFile(response.content) as memory:
            with memory.open() as dataset:
                if dataset.count < 6:
                    raise ValueError("Expected six Sentinel-2 bands including SCL.")
                bands = dataset.read([1, 2, 3, 4, 5, 6]).astype(np.float32)
                transform = tuple(dataset.transform)
                crs = str(dataset.crs) if dataset.crs else ""
    except Exception as exc:
        raise RuntimeError("Sentinel Hub response was not a valid six-band GeoTIFF.") from exc
    red, green, blue, nir_band, swir, scl = bands
    valid = np.isfinite(bands[:5]).all(axis=0)
    valid &= np.isin(scl, [4, 5, 6])
    valid &= (red >= 0) & (green >= 0) & (blue >= 0) & (nir_band >= 0) & (swir >= 0)
    valid_fraction = float(valid.mean()) if valid.size else 0.0
    return {
        "bands": {"red": red, "green": green, "blue": blue, "nir": nir_band, "swir": swir},
        "scl": scl, "valid_mask": valid, "transform": transform, "crs": crs,
        "metadata": {"provider": "Sentinel Hub Process API", "collection": "sentinel-2-l2a",
            "requested_date": observation_date.isoformat(), "search_start": start.isoformat(),
            "search_end": end.isoformat(), "max_cloud_cover": int(max_cloud),
            "width": int(width), "height": int(height),
            "valid_pixel_count": int(valid.sum()), "masked_pixel_count": int(valid.size-valid.sum()),
            "valid_pixel_fraction": valid_fraction,
            "acquisition_timestamp": None,
            "acquisition_note": "Least-cloud mosaic within requested date window; exact source acquisition is not exposed by this Process API response."},
    }


def _stac_asset_href(item, aliases, required=True):
    assets = item.get("assets") or {}
    for key in aliases:
        asset = assets.get(key) or {}
        if asset.get("href"):
            return asset["href"], key
    if required:
        raise ValueError("STAC scene lacks required band asset: " + "/".join(aliases))
    return None, None


def _require_qa_asset(item):
    """Return a scene QA asset or fail closed rather than comparing cloudy pixels."""
    href, key = _stac_asset_href(item, ("qa_pixel", "scl", "SCL", "QA_PIXEL"), required=False)
    if not href:
        raise ValueError("STAC scene has no SCL/QA_PIXEL asset; refusing an unmasked comparison.")
    return href, key


def fetch_stac_scene(item, bbox, width=1024, height=1024):
    """Read public Earth Search COG bands into a common EPSG:3857 grid."""
    from rasterio.warp import reproject, transform_bounds
    from rasterio.transform import from_bounds
    from rasterio.enums import Resampling as RasterResampling

    west, south, east, north = transform_bounds(
        "EPSG:4326", "EPSG:3857", *[float(v) for v in bbox], densify_pts=21)
    transform = from_bounds(west, south, east, north, int(width), int(height))
    grid = {"width": int(width), "height": int(height), "transform": transform,
            "crs": "EPSG:3857"}
    collection = str(item.get("collection") or "")
    is_landsat = "landsat" in collection.lower() or "nir08" in (item.get("assets") or {})
    aliases = {
        "red": ("red", "B04", "SR_B4"),
        "green": ("green", "B03", "SR_B3"),
        "blue": ("blue", "B02", "SR_B2"),
        "nir": ("nir", "nir08", "B08", "SR_B5"),
        "swir": ("swir16", "swir1", "B11", "SR_B6"),
    }
    bands = {}
    for name, options in aliases.items():
        href, asset_key = _stac_asset_href(item, options)
        output = np.full((grid["height"], grid["width"]), np.nan, dtype=np.float32)
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                          CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.TIF",
                          GDAL_HTTP_MAX_RETRY="3"):
            with rasterio.open(href) as source:
                reproject(source=rasterio.band(source, 1), destination=output,
                    src_transform=source.transform, src_crs=source.crs,
                    src_nodata=source.nodata, dst_transform=transform,
                    dst_crs=grid["crs"], dst_nodata=np.nan,
                    resampling=RasterResampling.bilinear, num_threads=2)
                scale = source.scales[0] if source.scales else 1.0
                offset = source.offsets[0] if source.offsets else 0.0
        band_asset = (item.get("assets") or {}).get(asset_key) or {}
        band_metadata = (band_asset.get("raster:bands") or [{}])[0]
        scale = band_metadata.get("scale", scale)
        offset = band_metadata.get("offset", offset)
        finite = np.isfinite(output)
        if scale not in (None, 0, 1):
            output[finite] *= float(scale)
        if offset:
            output[finite] += float(offset)
        bands[name] = output

    qa_href, qa_key = _require_qa_asset(item)
    valid = np.ones((grid["height"], grid["width"]), dtype=bool)
    for band in bands.values():
        valid &= np.isfinite(band)
    qa = np.zeros((grid["height"], grid["width"]), dtype=np.float32)
    if qa_href:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                          CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.TIF"):
            with rasterio.open(qa_href) as source:
                reproject(source=rasterio.band(source, 1), destination=qa,
                    src_transform=source.transform, src_crs=source.crs,
                    src_nodata=source.nodata, dst_transform=transform,
                    dst_crs=grid["crs"], dst_nodata=0,
                    resampling=RasterResampling.nearest, num_threads=2)
        if is_landsat or qa_key == "qa_pixel":
            qa_values = np.nan_to_num(qa, nan=0).astype(np.uint16)
            invalid_bits = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5)
            high_confidence_bits = (
                (qa_values & (3 << 8)) >= (2 << 8)
            ) | (
                (qa_values & (3 << 10)) >= (2 << 10)
            ) | (
                (qa_values & (3 << 12)) >= (2 << 12)
            ) | (
                (qa_values & (3 << 14)) >= (2 << 14)
            )
            valid &= ((qa_values & invalid_bits) == 0) & ~high_confidence_bits
        else:
            valid &= np.isin(qa.astype(np.uint8), [4, 5, 6])
    scl = qa if qa_href else np.zeros((grid["height"], grid["width"]), dtype=np.float32)
    valid &= np.isfinite(bands["red"]) & (bands["red"] >= 0)
    valid_fraction = float(valid.mean()) if valid.size else 0.0
    if valid_fraction < 0.05:
        raise ValueError(
            f"Only {valid_fraction:.1%} valid pixels remain after QA masking; refusing low-quality comparison."
        )
    props = item.get("properties") or {}
    return {
        "bands": bands, "scl": scl, "valid_mask": valid,
        "transform": tuple(transform), "crs": grid["crs"],
        "metadata": {
            "provider": "Element 84 Earth Search STAC",
            "collection": collection, "scene_id": item.get("id"),
            "acquisition_timestamp": props.get("datetime"),
            "cloud_cover": props.get("eo:cloud_cover"),
            "qa_asset": qa_key, "qa_mask_available": bool(qa_href),
            "valid_pixel_count": int(valid.sum()),
            "masked_pixel_count": int(valid.size - valid.sum()),
            "valid_pixel_fraction": float(valid.mean()) if valid.size else 0.0,
            "width": int(width), "height": int(height),
        },
    }


def analyze_arrays(previous, current, threshold=0.15):
    """Compare two already co-registered reflectance dictionaries without network I/O."""
    required = ("red", "green", "blue", "nir", "swir")
    for scene in (previous, current):
        if any(name not in scene["bands"] for name in required):
            raise ValueError("All five reflectance bands are required.")
    previous_mask = np.asarray(previous.get("valid", previous.get("valid_mask")), dtype=bool)
    current_mask = np.asarray(current.get("valid", current.get("valid_mask")), dtype=bool)
    if previous_mask.shape != current_mask.shape:
        raise ValueError("Scenes must be aligned to the same grid.")
    common = previous_mask & current_mask
    if not common.any():
        raise ValueError("No common valid pixels remain after masking.")
    index_pairs = {
        "NDVI": ("nir", "red"), "NDWI": ("green", "nir"), "NDBI": ("swir", "nir")
    }
    results = {}
    for name, (numerator, denominator) in index_pairs.items():
        old = (ndvi if name == "NDVI" else ndwi if name == "NDWI" else ndbi)(
            previous["bands"][numerator], previous["bands"][denominator], common)
        new = (ndvi if name == "NDVI" else ndwi if name == "NDWI" else ndbi)(
            current["bands"][numerator], current["bands"][denominator], common)
        comparison = compare_index_layers(old, new, threshold=threshold, valid_mask=common)
        results[name] = {key: value for key, value in comparison.items()
                         if key not in ("difference", "changed_mask")}
    return {
        "valid_pixels": int(common.sum()),
        "valid_pixel_percent": float(100 * common.sum() / common.size),
        "indices": results,
    }


def analyze_multispectral(scene):
    bands, mask = scene["bands"], scene["valid_mask"]
    indices = {
        "NDVI": ndvi(bands["nir"], bands["red"], mask),
        "NDWI": ndwi(bands["green"], bands["nir"], mask),
        "NDBI": ndbi(bands["swir"], bands["nir"], mask),
    }
    return {
        "indices": indices,
        "summaries": {name: summarize_index(values, mask) for name, values in indices.items()},
        "valid_pixels": int(mask.sum()),
    }


def compare_multispectral(previous, current, threshold=0.15):
    if previous["bands"]["red"].shape != current["bands"]["red"].shape:
        raise ValueError("Multispectral scenes must have identical dimensions.")
    if previous.get("crs") and current.get("crs") and previous["crs"] != current["crs"]:
        raise ValueError("Multispectral scenes must use the same CRS.")
    if previous.get("transform") and current.get("transform") and previous["transform"] != current["transform"]:
        raise ValueError("Multispectral scenes must use the same affine grid.")
    common_mask = np.asarray(previous["valid_mask"], dtype=bool) & np.asarray(current["valid_mask"], dtype=bool)
    if not common_mask.any():
        raise ValueError("No common valid pixels remain after cloud and quality masking.")
    previous_result = analyze_multispectral(previous)
    current_result = analyze_multispectral(current)
    comparisons = {
        name: compare_index_layers(previous_result["indices"][name],
                                   current_result["indices"][name],
                                   threshold=threshold,
                                   valid_mask=common_mask)
        for name in ("NDVI", "NDWI", "NDBI")
    }
    return {
        "comparisons": {name: {key: value for key, value in result.items()
                               if key not in ("difference", "changed_mask")}
                        for name, result in comparisons.items()},
        "previous_summary": previous_result["summaries"],
        "current_summary": current_result["summaries"],
        "warning": "Spectral shifts are indicators, not verified operational events. Seasonal effects, atmospheric conditions, mixed pixels and residual registration errors can cause differences.",
    }


def change_geotiff_bytes(previous, current):
    """Serialize co-registered NDVI/NDWI/NDBI difference layers as a georeferenced GeoTIFF."""
    from affine import Affine
    output = BytesIO()
    previous_indices = analyze_multispectral(previous)["indices"]
    current_indices = analyze_multispectral(current)["indices"]
    common = np.asarray(previous["valid_mask"], dtype=bool) & np.asarray(current["valid_mask"], dtype=bool)
    if common.shape != current["bands"]["red"].shape or not common.any():
        raise ValueError("No common valid pixels are available for a change raster.")
    nodata = -9999.0
    transform = Affine(*current["transform"][:6])
    with rasterio.open(output, "w", driver="GTiff",
        width=current["bands"]["red"].shape[1],
        height=current["bands"]["red"].shape[0],
        count=3, dtype="float32", crs=current["crs"] or None,
        transform=transform, nodata=nodata, compress="deflate") as dataset:
        for index, name in enumerate(("NDVI", "NDWI", "NDBI"), start=1):
            difference = current_indices[name] - previous_indices[name]
            layer = np.full(difference.shape, nodata, dtype=np.float32)
            valid = common & np.isfinite(difference)
            layer[valid] = difference[valid]
            dataset.write(layer, index)
            dataset.set_band_description(index, f"{name} change (current minus reference)")
        dataset.update_tags(
            product="RED EYE multispectral change",
            reference_scene=str(previous.get("metadata", {}).get("scene_id", "")),
            current_scene=str(current.get("metadata", {}).get("scene_id", "")),
            mask="common valid pixels after source QA masking",
        )
    return output.getvalue()


def geotiff_bytes(scene):
    """Serialize reflectance bands and SCL with georeferencing for object storage."""
    from affine import Affine
    output = BytesIO()
    transform = Affine(*scene["transform"][:6])
    with rasterio.open(output, "w", driver="GTiff",
        width=scene["bands"]["red"].shape[1], height=scene["bands"]["red"].shape[0],
        count=6, dtype="float32", crs=scene["crs"] or None, transform=transform,
        compress="deflate") as dataset:
        for index, name in enumerate(("red", "green", "blue", "nir", "swir"), start=1):
            dataset.write(scene["bands"][name].astype(np.float32), index)
        dataset.write(scene["scl"].astype(np.float32), 6)
        landsat = "landsat" in str(scene.get("metadata", {}).get("collection", "")).lower()
        descriptions = (
            ("SR_B4 red reflectance", "SR_B3 green reflectance", "SR_B2 blue reflectance",
             "SR_B5 near infrared reflectance", "SR_B6 shortwave infrared reflectance", "QA_PIXEL quality flags")
            if landsat else
            ("B04 red reflectance", "B03 green reflectance", "B02 blue reflectance",
             "B08 near infrared reflectance", "B11 shortwave infrared reflectance", "SCL scene classification")
        )
        for band_number, description in enumerate(descriptions, start=1):
            dataset.set_band_description(band_number, description)
    return output.getvalue()
