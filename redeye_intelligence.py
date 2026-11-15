"""Evidence-first intelligence synthesis for RED EYE.

Combines stored observations, satellite scene metadata and manual evidence into
transparent asset reports. It never equates a proxy metric with business output.
"""
from collections import defaultdict
from datetime import datetime, timezone
import json
import math

from redeye_analytics import score_series


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _safe_metadata(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def assess_data_quality(asset, external_records, scenes, observations, now=None):
    """Return explainable completeness, freshness and integrity checks."""
    now = now or datetime.now(timezone.utc)
    checks = []
    lat, lon = asset.get("latitude"), asset.get("longitude")
    coordinates_ok = (
        isinstance(lat, (int, float)) and isinstance(lon, (int, float))
        and math.isfinite(float(lat)) and math.isfinite(float(lon))
        and -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180
    )
    checks.append({"check": "Asset coordinates", "passed": coordinates_ok,
                   "detail": "Valid latitude/longitude" if coordinates_ok else "Missing or invalid coordinates"})
    all_times = []
    observation_times = []
    future_count = 0
    for row in list(external_records) + list(scenes) + list(observations):
        parsed = _parse_time(row.get("observed_at") or row.get("acquired_at") or row.get("datetime"))
        if parsed:
            all_times.append(parsed)
            metric = str(row.get("metric") or "").lower()
            metadata = _safe_metadata(row.get("metadata") or row.get("metadata_json"))
            is_forecast = metric.startswith("forecast_") or "forecast" in str(metadata.get("source_product", "")).lower()
            if not is_forecast:
                observation_times.append(parsed)
                future_count += parsed > now.replace(microsecond=0)
    checks.append({"check": "Timestamp integrity", "passed": future_count == 0,
                   "detail": f"{future_count} future-dated records; {len(all_times)} parseable timestamps"})
    malformed = 0
    for row in external_records:
        try:
            value = float(row.get("value"))
            malformed += not math.isfinite(value)
        except (TypeError, ValueError):
            malformed += 1
    checks.append({"check": "Numeric observations", "passed": malformed == 0,
                   "detail": f"{malformed} invalid numeric records across {len(external_records)} observations"})
    checks.append({"check": "Evidence provenance", "passed": bool(external_records or scenes or observations),
                   "detail": f"{len(external_records)} external measurements, {len(scenes)} satellite scenes, {len(observations)} manual evidence records"})
    latest = max(observation_times) if observation_times else None
    age_days = (now - latest).total_seconds() / 86400 if latest else None
    checks.append({"check": "Data freshness", "passed": age_days is not None and age_days <= 45,
                   "detail": "No timestamped evidence available" if age_days is None else f"Newest timestamp is {age_days:.1f} days old"})
    passed = sum(bool(item["passed"]) for item in checks)
    return {"checks": checks, "passed": passed, "total": len(checks),
            "quality_percent": round(100 * passed / len(checks)) if checks else 0,
            "latest_observation_age_days": round(age_days, 2) if age_days is not None else None}


def build_asset_report(asset, external_records, scenes, observations, now=None):
    """Synthesize a reproducible asset report with conservative anomaly flags."""
    now = now or datetime.now(timezone.utc)
    groups = defaultdict(list)
    for row in sorted(external_records, key=lambda item: str(item.get("observed_at", ""))):
        groups[(row.get("source", "Unknown"), row.get("metric", "unknown"), row.get("unit", ""))].append(row)
    metric_results = []
    for (source, metric, unit), rows in groups.items():
        result = score_series([row.get("value") for row in rows])
        if result.get("ready"):
            result.update({"source": source, "metric": metric, "unit": unit,
                           "latest_timestamp": rows[-1].get("observed_at")})
            metric_results.append(result)
    anomalies = [item for item in metric_results if item.get("is_anomaly")]
    quality = assess_data_quality(asset, external_records, scenes, observations, now=now)
    source_counts = defaultdict(int)
    for row in external_records:
        source_counts[row.get("source", "Unknown")] += 1
    scene_dates = [row.get("acquired_at") for row in scenes if row.get("acquired_at")]
    evidence = sorted(observations, key=lambda row: str(row.get("observed_at", "")), reverse=True)
    return {
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "asset": {key: asset.get(key) for key in ("id", "name", "sector", "asset_type", "location", "latitude", "longitude", "monitoring_objective")},
        "counts": {"external_measurements": len(external_records), "satellite_scenes": len(scenes),
                   "manual_evidence": len(observations), "sources": len(source_counts)},
        "source_counts": dict(source_counts),
        "quality": quality,
        "metric_analysis": metric_results,
        "anomalies": anomalies,
        "latest_scene": max(scene_dates) if scene_dates else None,
        "latest_manual_evidence": evidence[0] if evidence else None,
        "interpretation": (
            "Statistical deviations are screening signals, not proof of a real-world event. "
            "Satellite scene counts describe imagery availability, not operational activity. "
            "Weather, commodity and economic indicators are contextual signals unless directly "
            "measured at the asset. Validate material findings with independent evidence."
        ),
    }


def report_to_markdown(report):
    asset = report["asset"]
    counts = report["counts"]
    lines = [
        f"# RED EYE Intelligence Report — {asset.get('name') or 'Unnamed asset'}",
        "",
        f"- Generated (UTC): {report['generated_at']}",
        f"- Sector / type: {asset.get('sector')} / {asset.get('asset_type')}",
        f"- Location: {asset.get('location')} ({asset.get('latitude')}, {asset.get('longitude')})",
        f"- Monitoring objective: {asset.get('monitoring_objective') or 'Not specified'}",
        "",
        "## Evidence coverage",
        f"- External measurements: {counts['external_measurements']}",
        f"- Satellite scenes: {counts['satellite_scenes']}",
        f"- Manual evidence records: {counts['manual_evidence']}",
        f"- Distinct external sources: {counts['sources']}",
        f"- Data quality checks: {report['quality']['passed']}/{report['quality']['total']} ({report['quality']['quality_percent']}%)",
        "",
        "## Source coverage",
    ]
    lines.extend([f"- {source}: {count} records" for source, count in sorted(report["source_counts"].items())] or ["- No external source records"])
    lines.extend(["", "## Statistical screening"])
    if report["metric_analysis"]:
        for item in report["metric_analysis"]:
            lines.append(
                f"- **{item['source']} / {item['metric']}**: {item['status']}; "
                f"latest={item['latest_value']} {item['unit']}; "
                f"robust z={item['robust_z_score'] if item['robust_z_score'] is not None else 'undefined (zero-variance baseline)'}"
            )
    else:
        lines.append("- Insufficient history for statistical baseline scoring.")
    lines.extend(["", "## Data quality"])
    lines.extend([f"- {'PASS' if item['passed'] else 'REVIEW'} — {item['check']}: {item['detail']}" for item in report["quality"]["checks"]])
    lines.extend(["", "## Interpretation and limitations", report["interpretation"], "",
                  "This report is an evidence summary, not a financial valuation, production estimate, or claim of continuous surveillance."])
    return "\n".join(lines) + "\n"
