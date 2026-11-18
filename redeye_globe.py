"""Lightweight bounded orthographic globe for RED EYE asset locations."""
from collections import defaultdict
import math

import plotly.graph_objects as go

SECTOR_COLORS = {
    "Oil & energy": "#f4b942",
    "Commercial & retail": "#73dce4",
    "Maritime & shipping": "#4e9bff",
    "Mining & raw materials": "#d58cff",
    "Agriculture & food": "#8fce72",
    "Manufacturing & industry": "#ff8b70",
    "Transportation & logistics": "#a8b8cc",
    "Infrastructure & environment": "#6ed0b0",
    "Unclassified": "#c5ced8",
}


def _valid_asset(asset):
    try:
        lat = float(asset.get("latitude"))
        lon = float(asset.get("longitude"))
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None
    return lat, lon


def build_globe_figure(assets, center_lat=18, center_lon=0, theme="dark"):
    """Build a compact globe; every valid asset remains individually represented."""
    groups = defaultdict(list)
    skipped = 0
    for asset in assets:
        coords = _valid_asset(asset)
        if coords is None:
            skipped += 1
            continue
        sector = str(asset.get("sector") or "Unclassified")
        groups[sector].append((asset, coords[0], coords[1]))

    fig = go.Figure()
    # Keep one trace per sector for a compact legend, but strip expensive marker outlines.
    for sector in sorted(groups):
        entries = groups[sector]
        fig.add_trace(go.Scattergeo(
            lat=[entry[1] for entry in entries],
            lon=[entry[2] for entry in entries],
            text=[
                f"<b>{entry[0].get('name', 'Unnamed asset')}</b><br>"
                f"{sector} · {entry[0].get('asset_type', 'Unspecified')}<br>"
                f"{entry[0].get('location', 'Location unavailable')}"
                for entry in entries
            ],
            mode="markers",
            name=sector,
            marker={
                "size": 6,
                "color": SECTOR_COLORS.get(sector, SECTOR_COLORS["Unclassified"]),
                "opacity": 0.9,
            },
            hovertemplate="%{text}<extra></extra>",
        ))

    valid_count = sum(len(items) for items in groups.values())
    light = str(theme).lower() == "light"
    land_color = "#e5ebf1" if light else "#24384a"
    ocean_color = "#f5f8fb" if light else "#071b2d"
    text_color = "#263747" if light else "#eaf2fa"
    border_color = "#9aaebe" if light else "#456078"
    country_color = "#b7c5d1" if light else "#3c5267"
    fig.update_layout(
        height=480,
        margin={"l": 0, "r": 0, "t": 4, "b": 4},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#eaf2fa", "family": "Arial", "size": 10},
        legend={
            "orientation": "h", "yanchor": "bottom", "y": 0,
            "xanchor": "center", "x": 0.5, "font": {"size": 9},
            "bgcolor": "rgba(255,255,255,0.82)" if light else "rgba(8,18,31,0.65)",
            "itemsizing": "constant",
        },
        uirevision="redeye-globe-v2",
        geo={
            "domain": {"x": [0.01, 0.99], "y": [0.02, 0.98]},
            "projection": {
                "type": "orthographic", "scale": 0.98,
                "rotation": {"lat": float(center_lat), "lon": float(center_lon), "roll": 0},
            },
            "showland": True, "landcolor": land_color,
            "showocean": True, "oceancolor": ocean_color,
            "showlakes": False,
            "showcoastlines": True, "coastlinecolor": border_color, "coastlinewidth": 0.45,
            "showcountries": True, "countrycolor": country_color, "countrywidth": 0.3,
            "showframe": True, "framecolor": border_color, "framewidth": 0.8,
            "bgcolor": "rgba(0,0,0,0)",
            # 110 = simplified Natural Earth geometry; 50 is substantially heavier on phones.
            "resolution": 110,
        },
        meta={"asset_count": valid_count, "skipped_invalid_coordinates": skipped},
    )
    return fig
