"""Statistical baselines and anomaly indicators for RED EYE observations.

These are transparent statistical signals, not proof of operational activity.
"""
import math
import statistics


def score_series(values, minimum_baseline=5, z_threshold=3.5):
    """Score the latest numeric observation against prior values using robust MAD.

    Returns an explicit insufficient-history result rather than inventing a score.
    """
    cleaned = []
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            cleaned.append(number)
    if len(cleaned) < minimum_baseline + 1:
        return {
            "ready": False, "sample_count": len(cleaned),
            "reason": f"Need at least {minimum_baseline + 1} valid observations.",
        }
    baseline = cleaned[:-1]
    current = cleaned[-1]
    center = statistics.median(baseline)
    deviations = [abs(value - center) for value in baseline]
    mad = statistics.median(deviations)
    if mad > 0:
        robust_scale = 1.4826 * mad
    else:
        standard_deviation = statistics.pstdev(baseline)
        robust_scale = standard_deviation
    if robust_scale <= 1e-12:
        z_score = 0.0 if abs(current - center) <= 1e-12 else None
    else:
        z_score = (current - center) / robust_scale
    percent_from_baseline = None if abs(center) <= 1e-12 else ((current - center) / abs(center)) * 100.0
    anomaly = (abs(current - center) > 1e-12) if z_score is None else abs(z_score) >= float(z_threshold)
    return {
        "ready": True, "sample_count": len(cleaned),
        "baseline_count": len(baseline), "baseline_median": center,
        "baseline_mad": mad, "latest_value": current,
        "robust_z_score": z_score, "percent_from_baseline": percent_from_baseline,
        "is_anomaly": bool(anomaly),
        "status": ("Outside zero-variance baseline" if z_score is None else "Statistical outlier") if anomaly else "Within baseline",
    }
