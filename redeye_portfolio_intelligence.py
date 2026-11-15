"""Cross-asset portfolio intelligence for RED EYE.

Ranks analyst review workload from stored evidence. Scores are triage aids,
not probabilities of incidents, business performance or operational risk.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone

import redeye_intelligence


def _parse(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def build_portfolio_brief(assets, external_by_asset, scenes_by_asset,
                          observations_by_asset, alerts_by_asset, now=None):
    now = now or datetime.now(timezone.utc)
    rows, anomaly_clusters, sector_counts = [], defaultdict(set), defaultdict(Counter)
    for asset in assets:
        aid = asset["id"]
        external = list(external_by_asset.get(aid, []))
        scenes = list(scenes_by_asset.get(aid, []))
        notes = list(observations_by_asset.get(aid, []))
        alerts = list(alerts_by_asset.get(aid, []))
        open_alerts = [a for a in alerts if str(a.get("status", "OPEN")).upper() == "OPEN"]
        report = redeye_intelligence.build_asset_report(asset, external, scenes, notes, now=now)
        anomalies = report["anomalies"]
        for anomaly in anomalies:
            # Keep provider/source in the key: same-named metrics from different
            # providers may represent different populations or methodologies.
            key = (str(anomaly.get("source") or "Unknown"),
                   str(anomaly.get("metric") or "unknown"),
                   str(anomaly.get("unit") or ""))
            anomaly_clusters[key].add(aid)
        latest_candidates = [
            _parse(x.get("observed_at")) for x in external + notes
        ] + [_parse(x.get("acquired_at")) for x in scenes]
        latest = max((x for x in latest_candidates if x), default=None)
        age = (now - latest).total_seconds() / 86400 if latest else None
        severity_points = {"CRITICAL": 40, "HIGH": 25, "MEDIUM": 12, "LOW": 5}
        alert_points = sum(severity_points.get(str(a.get("severity", "")).upper(), 5)
                           for a in open_alerts)
        anomaly_points = min(len(anomalies), 5) * 8
        review_score = min(100, alert_points + anomaly_points)
        sector_counts[asset.get("sector", "Unclassified")]["assets"] += 1
        sector_counts[asset.get("sector", "Unclassified")]["records"] += len(external) + len(scenes) + len(notes)
        rows.append({
            "asset_id": aid, "asset": asset.get("name"), "sector": asset.get("sector"),
            "asset_type": asset.get("asset_type"), "location": asset.get("location"),
            "external_records": len(external), "satellite_scenes": len(scenes),
            "analyst_evidence": len(notes),
            "evidence_records": len(external) + len(scenes) + len(notes),
            "source_count": report["counts"]["sources"],
            "open_alerts": len(open_alerts), "anomalies": len(anomalies),
            "data_quality_percent": report["quality"]["quality_percent"],
            "latest_evidence_utc": latest.isoformat() if latest else None,
            "evidence_age_days": round(age, 1) if age is not None else None,
            "review_priority_index": review_score,
            "priority_basis": {
                "open_alert_points": alert_points,
                "statistical_deviation_points": anomaly_points,
            },
            "quality_checks": report["quality"]["checks"],
        })
    rows.sort(key=lambda x: (x["review_priority_index"], x["open_alerts"],
                             x["anomalies"], x["evidence_records"] if "evidence_records" in x else 0),
              reverse=True)
    clusters = [
        {"source": source, "metric": metric, "unit": unit,
         "asset_count": len(ids), "asset_ids": sorted(ids)}
        for (source, metric, unit), ids in anomaly_clusters.items() if len(ids) > 1
    ]
    clusters.sort(key=lambda x: (x["asset_count"], x["source"], x["metric"]), reverse=True)
    sector_summary = [
        {"sector": sector, "assets": values["assets"], "evidence_records": values["records"]}
        for sector, values in sorted(sector_counts.items())
    ]
    total_alerts = sum(x["open_alerts"] for x in rows)
    total_anomalies = sum(x["anomalies"] for x in rows)
    return {
        "generated_at_utc": now.isoformat(),
        "portfolio": {
            "assets": len(rows),
            "assets_with_evidence": sum(bool(x["external_records"] or x["satellite_scenes"] or x["analyst_evidence"]) for x in rows),
            "open_candidate_alerts": total_alerts,
            "statistical_deviations": total_anomalies,
            "distinct_external_sources": len({r.get("source") for values in external_by_asset.values() for r in values}),
        },
        "review_queue": rows,
        "cross_asset_anomaly_clusters": clusters,
        "sector_coverage": sector_summary,
        "methodology": {
            "review_priority_index": "Triage score only: open alert severity points plus up to five statistical deviations at eight points each, capped at 100.",
            "not_a_probability": True,
            "cross_asset_clusters": "Same metric and unit show statistical deviations at multiple assets; this is a review lead, not proof of a shared cause.",
            "coverage": "Record counts and freshness describe evidence availability, not real-world activity.",
        },
    }
