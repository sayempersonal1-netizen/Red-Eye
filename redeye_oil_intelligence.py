"""Evidence-led oil-market analytics for RED EYE.

This module computes descriptive price signals from observed provider series.
It deliberately does not generate price forecasts or infer physical supply
conditions from spot prices alone.
"""
from datetime import datetime, timezone
from statistics import median


def _clean_series(rows):
    points = []
    for row in rows or []:
        try:
            value = float(row.get("value"))
            stamp = str(row.get("observed_at") or "")[:10]
            if stamp and value > 0:
                points.append((stamp, value, row))
        except (TypeError, ValueError):
            continue
    return sorted({stamp: (stamp, value, row) for stamp, value, row in points}.values())


def _pct_change(current, previous):
    if previous in (None, 0):
        return None
    return (current / previous - 1.0) * 100.0


def analyse_price_series(rows, label):
    points = _clean_series(rows)
    if not points:
        return {"label": label, "count": 0, "latest": None, "change_7": None,
                "change_30": None, "momentum": "Insufficient data", "points": []}
    values = [p[1] for p in points]
    latest_date, latest, _ = points[-1]
    p7 = values[-8] if len(values) >= 8 else None
    p30 = values[-31] if len(values) >= 31 else None
    change7, change30 = _pct_change(latest, p7), _pct_change(latest, p30)
    if change7 is None or change30 is None:
        momentum = "Insufficient history"
    elif change7 > 1 and change30 > 1:
        momentum = "Positive momentum"
    elif change7 < -1 and change30 < -1:
        momentum = "Negative momentum"
    else:
        momentum = "Mixed / range-bound"
    return {
        "label": label, "count": len(points), "latest": latest,
        "latest_date": latest_date, "change_7": change7, "change_30": change30,
        "momentum": momentum,
        "unit": next((p[2].get("unit") for p in reversed(points) if p[2].get("unit")), ""),
        "points": [{"date": p[0], "value": p[1]} for p in points],
    }


def build_oil_market_brief(wti_rows=None, brent_rows=None, eia_rows=None):
    """Summarise available price series; missing supply data stays explicitly missing."""
    wti = analyse_price_series(wti_rows, "WTI")
    brent = analyse_price_series(brent_rows, "Brent")
    spread = None
    if wti["latest"] is not None and brent["latest"] is not None:
        spread = brent["latest"] - wti["latest"]
    available_returns = [x for x in (wti["change_7"], brent["change_7"]) if x is not None]
    if len(available_returns) == 2:
        if all(x > 1 for x in available_returns):
            pressure = "Bullish price momentum across both benchmarks"
        elif all(x < -1 for x in available_returns):
            pressure = "Bearish price momentum across both benchmarks"
        else:
            pressure = "Mixed benchmark momentum"
    elif available_returns:
        pressure = "Single-benchmark momentum only; corroboration unavailable"
    else:
        pressure = "Insufficient historical price observations"
    eia_count = len(_clean_series(eia_rows))
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "wti": wti, "brent": brent, "brent_minus_wti": spread,
        "price_signal": pressure,
        "eia_observations": eia_count,
        "physical_market_assessment": (
            "Not assessed: crude inventories, production, imports/exports and refinery "
            "utilisation are not present in this collection."
        ),
        "limitations": [
            "Spot-price momentum is descriptive, not a reliable standalone prediction.",
            "This brief does not include futures curves, positioning, inventories or full demand data.",
            "Provider publication delays and missing observations can affect freshness.",
        ],
    }
