"""Bounded orthographic globe for RED EYE asset locations."""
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


def build_globe_figure(assets, center_lat=18, center_lon=0):
    """Create a rotatable, finite orthographic globe with all valid assets in its traces.

    Orthographic projection intentionally shows one hemisphere at a time. The complete
    asset set remains in the figure and users rotate the globe to inspect the far side.
    """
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
    for sector in sorted(groups):
        entries = groups[sector]
        fig.add_trace(go.Scattergeo(
            lat=[entry[1] for entry in entries],
            lon=[entry[2] for entry in entries],
            text=[
                f"<b>{entry[0].get('name', 'Unnamed asset')}</b><br>"
                f"{sector} · {entry[0].get('asset_type', 'Unspecified')}<br>"
                f"{entry[0].get('location', 'Location unavailable')}<br>"
                f"{entry[1]:.4f}, {entry[2]:.4f}"
                for entry in entries
            ],
            mode="markers",
            name=sector,
            marker={
                "size": 8, "color": SECTOR_COLORS.get(sector, SECTOR_COLORS["Unclassified"]),
                "opacity": 0.95, "line": {"width": 0.8, "color": "#07111d"},
            },
            hovertemplate="%{text}<extra></extra>",
        ))

    valid_count = sum(len(items) for items in groups.values())
    fig.update_layout(
        height=650,
        margin={"l": 0, "r": 0, "t": 12, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#eaf2fa", "family": "Arial"},
        legend={
            "orientation": "h", "yanchor": "bottom", "y": -0.02,
            "xanchor": "center", "x": 0.5, "font": {"size": 10},
            "bgcolor": "rgba(8,18,31,0.72)",
        },
        geo={
            "domain": {"x": [0.02, 0.98], "y": [0.02, 0.98]},
            "projection": {
                "type": "orthographic", "scale": 0.98,
                "rotation": {"lat": float(center_lat), "lon": float(center_lon), "roll": 0},
            },
            "showland": True, "landcolor": "#24384a",
            "showocean": True, "oceancolor": "#071b2d",
            "showlakes": True, "lakecolor": "#0b263b",
            "showcoastlines": True, "coastlinecolor": "#68849a", "coastlinewidth": 0.55,
            "showcountries": True, "countrycolor": "#3c5267", "countrywidth": 0.35,
            "showframe": True, "framecolor": "#456078", "framewidth": 1,
            "bgcolor": "rgba(0,0,0,0)",
            "resolution": 50,
        },
        meta={"asset_count": valid_count, "skipped_invalid_coordinates": skipped},
    )
    fig.update_geos(fitbounds=False)
    return fig
