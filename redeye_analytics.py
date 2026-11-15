"""Statistical baselines and anomaly indicators for RED EYE observations.

These are transparent statistical signals, not proof of operational activity.
"""
import math
import statistics


def score_series(values, minimum_baseline=5, z_threshold=3.5):
    """Score the latest finite value against earlier values using a robust scale.

    The final value is always treated as the observation being tested; all earlier
    finite values form the baseline. A zero-MAD baseline uses IQR, then population
    standard deviation, and finally an explicit zero-variance result.
    """
    if isinstance(minimum_baseline, bool) or not isinstance(minimum_baseline, int) or minimum_baseline < 2:
        raise ValueError("minimum_baseline must be an integer of at least 2")
    try:
        threshold = float(z_threshold)
    except (TypeError, ValueError) as exc:
        raise ValueError("z_threshold must be a positive finite number") from exc
    if not math.isfinite(threshold) or threshold <= 0:
        raise ValueError("z_threshold must be a positive finite number")

    cleaned = []
    for value in values:
        if isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(number):
            cleaned.append(number)

    if len(cleaned) < minimum_baseline + 1:
        return {
            "ready": False, "sample_count": len(cleaned),
            "reason": f"Need at least {minimum_baseline + 1} valid observations.",
            "robust_z_score": None, "is_anomaly": False,
        }

    baseline = cleaned[:-1]
    current = cleaned[-1]
    center = statistics.median(baseline)
    deviations = [abs(value - center) for value in baseline]
    mad = statistics.median(deviations)

    if mad > 0:
        robust_scale = 1.4826 * mad
        scale_method = "MAD"
    else:
        q1, q3 = statistics.quantiles(baseline, n=4, method="inclusive")[0::2]
        iqr = q3 - q1
        if iqr > 0:
            robust_scale = iqr / 1.3489795003921634
            scale_method = "IQR fallback"
        else:
            robust_scale = statistics.pstdev(baseline)
            scale_method = "population standard deviation" if robust_scale > 0 else "zero variance"

    if robust_scale > 1e-12:
        z_score = (current - center) / robust_scale
        anomaly = abs(z_score) >= threshold
    else:
        z_score = 0.0 if math.isclose(current, center, rel_tol=1e-12, abs_tol=1e-12) else None
        anomaly = z_score is None

    percent_from_baseline = (
        None if math.isclose(center, 0.0, rel_tol=1e-12, abs_tol=1e-12)
        else ((current - center) / abs(center)) * 100.0
    )
    return {
        "ready": True, "sample_count": len(cleaned),
        "baseline_count": len(baseline), "baseline_median": center,
        "baseline_mad": mad, "robust_scale": robust_scale,
        "scale_method": scale_method, "z_threshold": threshold,
        "latest_value": current, "absolute_deviation": current - center,
        "robust_z_score": z_score, "percent_from_baseline": percent_from_baseline,
        "is_anomaly": bool(anomaly),
        "status": (
            "Outside zero-variance baseline" if anomaly and z_score is None
            else "Statistical outlier" if anomaly else "Within baseline"
        ),
    }
