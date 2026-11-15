"""Free, deterministic image registration and pixel-change comparison."""
from io import BytesIO

import cv2
import numpy as np
from PIL import Image


def decode_image(upload):
    """Decode an uploaded image into RGB uint8 pixels."""
    image = Image.open(BytesIO(upload.getvalue()) if hasattr(upload, "getvalue") else upload)
    return np.asarray(image.convert("RGB"), dtype=np.uint8)


def compare_images(old_image, new_image, threshold=30, align=True):
    """Register two images and calculate pixel-level differences.

    Images must depict the same area with broadly comparable framing and scale.
    ECC translation registration compensates for small shifts; it is not a
    substitute for orthorectification or geospatial co-registration.
    """
    old = np.asarray(old_image, dtype=np.uint8)
    new = np.asarray(new_image, dtype=np.uint8)
    if old.ndim != 3 or new.ndim != 3 or old.shape[2] != 3 or new.shape[2] != 3:
        raise ValueError("Both images must be RGB images.")
    if min(old.shape[:2] + new.shape[:2]) < 32:
        raise ValueError("Images must be at least 32 × 32 pixels.")
    if old.shape[:2] != new.shape[:2]:
        new = cv2.resize(new, (old.shape[1], old.shape[0]), interpolation=cv2.INTER_AREA)

    warp = np.eye(2, 3, dtype=np.float32)
    aligned = new.copy()
    alignment_score = None
    if align:
        old_gray = cv2.cvtColor(old, cv2.COLOR_RGB2GRAY)
        new_gray = cv2.cvtColor(new, cv2.COLOR_RGB2GRAY)
        try:
            criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-6)
            alignment_score, warp = cv2.findTransformECC(
                old_gray, new_gray, warp, cv2.MOTION_TRANSLATION, criteria,
                None, 5,
            )
            aligned = cv2.warpAffine(
                new, warp, (old.shape[1], old.shape[0]),
                flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                borderMode=cv2.BORDER_REFLECT,
            )
        except cv2.error:
            # Flat or highly dissimilar images may not support ECC registration.
            alignment_score = None

    delta = np.abs(old.astype(np.int16) - aligned.astype(np.int16)).astype(np.uint8)
    intensity = np.mean(delta, axis=2)
    changed = intensity >= float(threshold)
    changed_percent = float(np.mean(changed) * 100.0)
    mean_difference = float(np.mean(intensity))
    diff_gray = np.clip(intensity * 3.0, 0, 255).astype(np.uint8)
    diff_rgb = np.stack([diff_gray, diff_gray, diff_gray], axis=2)
    highlight = aligned.copy()
    highlight[changed] = np.array([255, 40, 40], dtype=np.uint8)
    overlay = cv2.addWeighted(old, 0.5, aligned, 0.5, 0)
    return {
        "old": old,
        "new_aligned": aligned,
        "difference": diff_rgb,
        "highlight": highlight,
        "overlay": overlay,
        "changed_percent": changed_percent,
        "mean_difference": mean_difference,
        "changed_pixels": int(np.count_nonzero(changed)),
        "total_pixels": int(changed.size),
        "alignment_score": float(alignment_score) if alignment_score is not None else None,
        "threshold": float(threshold),
    }
