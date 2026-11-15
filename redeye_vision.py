"""Deterministic multispectral indicators for RED EYE.

Functions operate on co-registered reflectance arrays. They do not fetch imagery;
callers must provide calibrated, same-grid bands and a valid-pixel mask.
"""
import numpy as np


def _band(values, name):
    array = np.asarray(values, dtype=np.float32)
    if array.ndim != 2:
        raise ValueError(f"{name} must be a 2-D single-band array.")
    return array


def _index(numerator, denominator, valid_mask=None, epsilon=1e-6):
    numerator = np.asarray(numerator, dtype=np.float32)
    denominator = np.asarray(denominator, dtype=np.float32)
    if numerator.shape != denominator.shape:
        raise ValueError("Input bands must have identical dimensions.")
    valid = np.isfinite(numerator) & np.isfinite(denominator) & (np.abs(denominator) > epsilon)
    if valid_mask is not None:
        mask = np.asarray(valid_mask, dtype=bool)
        if mask.shape != numerator.shape:
            raise ValueError("valid_mask must match the band dimensions.")
        valid &= mask
    output = np.full(numerator.shape, np.nan, dtype=np.float32)
    output[valid] = numerator[valid] / denominator[valid]
    return output


def ndvi(nir, red, valid_mask=None):
    """Normalized Difference Vegetation Index: (NIR - red)/(NIR + red)."""
    nir, red = _band(nir, "nir"), _band(red, "red")
    return _index(nir - red, nir + red, valid_mask)


def ndwi(green, nir, valid_mask=None):
    """McFeeters Normalized Difference Water Index: (green - NIR)/(green + NIR)."""
    green, nir = _band(green, "green"), _band(nir, "nir")
    return _index(green - nir, green + nir, valid_mask)


def ndbi(swir, nir, valid_mask=None):
    """Normalized Difference Built-up Index: (SWIR - NIR)/(SWIR + NIR)."""
    swir, nir = _band(swir, "swir"), _band(nir, "nir")
    return _index(swir - nir, swir + nir, valid_mask)


def compare_index_layers(previous, current, threshold=0.15, valid_mask=None):
    """Compare two same-grid index layers and summarize positive/negative shifts."""
    previous = _band(previous, "previous")
    current = _band(current, "current")
    if previous.shape != current.shape:
        raise ValueError("Index layers must be co-registered and have identical dimensions.")
    valid = np.isfinite(previous) & np.isfinite(current)
    if valid_mask is not None:
        mask = np.asarray(valid_mask, dtype=bool)
        if mask.shape != previous.shape:
            raise ValueError("valid_mask must match the index dimensions.")
        valid &= mask
    difference = np.full(previous.shape, np.nan, dtype=np.float32)
    difference[valid] = current[valid] - previous[valid]
    changed = valid & (np.abs(difference) >= float(threshold))
    positive = valid & (difference >= float(threshold))
    negative = valid & (difference <= -float(threshold))
    valid_count = int(valid.sum())
    changed_count = int(changed.sum())
    return {
        "difference": difference,
        "changed_mask": changed,
        "valid_pixels": valid_count,
        "changed_pixels": changed_count,
        "changed_percent_of_valid_pixels": (100.0 * changed_count / valid_count) if valid_count else 0.0,
        "positive_change_pixels": int(positive.sum()),
        "negative_change_pixels": int(negative.sum()),
        "mean_change": float(np.mean(difference[valid])) if valid_count else None,
        "mean_absolute_change": float(np.mean(np.abs(difference[valid]))) if valid_count else None,
        "threshold": float(threshold),
        "warning": "Index shifts are spectral indicators, not verified land-cover or operational changes. Clouds, shadows, seasonality, atmosphere and registration errors can affect results.",
    }


def summarize_index(values, valid_mask=None):
    values = _band(values, "index")
    valid = np.isfinite(values)
    if valid_mask is not None:
        mask = np.asarray(valid_mask, dtype=bool)
        if mask.shape != values.shape:
            raise ValueError("valid_mask must match the index dimensions.")
        valid &= mask
    selected = values[valid]
    if not selected.size:
        return {"valid_pixels": 0, "mean": None, "median": None, "minimum": None, "maximum": None}
    return {
        "valid_pixels": int(selected.size),
        "mean": float(np.mean(selected)),
        "median": float(np.median(selected)),
        "minimum": float(np.min(selected)),
        "maximum": float(np.max(selected)),
    }
