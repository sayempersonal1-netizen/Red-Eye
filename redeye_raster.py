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
    return {
        "bands": {"red": red, "green": green, "blue": blue, "nir": nir_band, "swir": swir},
        "scl": scl, "valid_mask": valid, "transform": transform, "crs": crs,
        "metadata": {"provider": "Sentinel Hub Process API", "collection": "sentinel-2-l2a",
            "requested_date": observation_date.isoformat(), "search_start": start.isoformat(),
            "search_end": end.isoformat(), "max_cloud_cover": int(max_cloud),
            "width": int(width), "height": int(height),
            "valid_pixel_count": int(valid.sum()), "masked_pixel_count": int(valid.size-valid.sum()),
            "valid_pixel_fraction": float(valid.mean()) if valid.size else 0.0,
            "acquisition_timestamp": None,
            "acquisition_note": "Least-cloud mosaic within requested date window; exact source acquisition is not exposed by this Process API response."},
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
    previous_result = analyze_multispectral(previous)
    current_result = analyze_multispectral(current)
    comparisons = {
        name: compare_index_layers(previous_result["indices"][name],
                                   current_result["indices"][name],
                                   threshold=threshold,
                                   valid_mask=previous["valid_mask"] & current["valid_mask"])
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
        dataset.set_band_description(1, "B04 red reflectance")
        dataset.set_band_description(2, "B03 green reflectance")
        dataset.set_band_description(3, "B02 blue reflectance")
        dataset.set_band_description(4, "B08 near infrared reflectance")
        dataset.set_band_description(5, "B11 shortwave infrared reflectance")
        dataset.set_band_description(6, "SCL scene classification")
    return output.getvalue()
