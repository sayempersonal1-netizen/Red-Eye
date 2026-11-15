"""Focused, automatic oil-sector intelligence workspace for RED EYE."""
from datetime import date, timedelta
from io import BytesIO
import math

import numpy as np
import pandas as pd
import requests
import streamlit as st
from PIL import Image

import redeye_data as data
import redeye_imagery as imagery
import redeye_oil_intelligence as oil_engine
import redeye_secrets as secrets_manager

OIL_TARGETS = [
    ("Ras Tanura Export Terminal", "Oil terminal", "Ras Tanura, Saudi Arabia", 26.64, 50.16),
    ("Abqaiq Processing Complex", "Oil processing", "Eastern Province, Saudi Arabia", 25.94, 49.68),
    ("Jamnagar Refinery Complex", "Refinery", "Gujarat, India", 22.34, 69.91),
    ("Rotterdam Pernis Refinery Area", "Refinery", "Rotterdam, Netherlands", 51.88, 4.36),
    ("Houston Ship Channel Refinery Zone", "Refinery and storage", "Texas, USA", 29.73, -95.05),
    ("Singapore Jurong Island Energy Zone", "Refinery and storage", "Singapore", 1.27, 103.70),
]
OIL_LANES = [
    ("Persian Gulf", [48.0, 23.0, 56.0, 29.0]),
    ("Strait of Hormuz", [55.0, 24.0, 57.5, 27.5]),
    ("Suez and Red Sea", [31.0, 12.0, 36.0, 30.0]),
    ("Singapore Strait", [103.0, 0.0, 105.5, 2.5]),
    ("US Gulf Coast", [-97.0, 24.0, -89.0, 30.0]),
]

def ensure_oil_targets(storage):
    """Create internal default monitoring targets; no user asset setup is required."""
    existing = storage.list_assets()
    known = {str(x.get("name", "")).casefold() for x in existing}
    for name, kind, location, lat, lon in OIL_TARGETS:
        if name.casefold() not in known:
            storage.add_asset({
                "name": name, "sector": "Oil & energy", "asset_type": kind,
                "location": location, "latitude": lat, "longitude": lon,
                "monitoring_objective": "Automatic oil-sector satellite and market monitoring. Approximate reference point, not a surveyed facility boundary.",
            })
    return [x for x in storage.list_assets()
            if str(x.get("sector", "")).casefold() == "oil & energy"
            or any(k in str(x.get("asset_type", "")).casefold() for k in ("refinery", "oil terminal", "oil storage", "fuel depot"))]

@st.cache_data(ttl=1800, show_spinner=False)
def _market_snapshot(alpha_keys, fred_keys):
    wti, brent, status = [], [], []
    for key in alpha_keys:
        try:
            a = data.fetch_alpha_vantage_commodity(key, "WTI", "daily")
            b = data.fetch_alpha_vantage_commodity(key, "BRENT", "daily")
            wti.extend(a.get("rows", [])); brent.extend(b.get("rows", []))
            status.append("Alpha Vantage: WTI and Brent retrieved")
            break
        except Exception as exc:
            status.append(f"Alpha Vantage unavailable: {type(exc).__name__}")
    for key in fred_keys:
        try:
            a = data.fetch_fred_observations(key, "DCOILWTICO", date.today()-timedelta(days=365), date.today())
            b = data.fetch_fred_observations(key, "DCOILBRENTEU", date.today()-timedelta(days=365), date.today())
            wti.extend(a.get("rows", [])); brent.extend(b.get("rows", []))
            status.append("FRED: WTI and Brent retrieved")
            break
        except Exception as exc:
            status.append(f"FRED unavailable: {type(exc).__name__}")
    return oil_engine.build_oil_market_brief(wti, brent), wti, brent, status

@st.cache_data(ttl=900, show_spinner=False)
def _vessel_snapshot(api_keys, lane_index):
    if not api_keys:
        return {"rows": [], "lane": OIL_LANES[lane_index][0], "error": "AISstream key is not configured"}
    lane, bbox = OIL_LANES[lane_index]
    failures = []
    for key in api_keys:
        try:
            return {**data.fetch_aisstream_snapshot(key, bbox, capture_seconds=8, max_messages=500),
                    "lane": lane, "error": None}
        except Exception as exc:
            failures.append(type(exc).__name__)
    return {"rows": [], "lane": lane, "error": ", ".join(failures) or "No usable AISstream credential"}

@st.cache_data(ttl=21600, show_spinner=False)
def _satellite_pair(lat, lon, radius_km=4):
    end = date.today()
    found = imagery.search_catalogue(lat, lon, radius_km, end-timedelta(days=365), end,
                                     collection="sentinel-2-l2a", max_cloud=35, limit=100)
    items = sorted(found.get("items", []),
                   key=lambda x: (x.get("properties") or {}).get("datetime") or "")
    if len(items) < 2:
        return {"error": "Fewer than two usable Sentinel-2 scenes were found in the last year."}
    def preview(item):
        assets = item.get("assets") or {}
        for key in ("visual", "thumbnail", "rendered_preview"):
            href = (assets.get(key) or {}).get("href")
            if href:
                response = requests.get(href, timeout=45)
                response.raise_for_status()
                return Image.open(BytesIO(response.content)).convert("RGB")
        raise RuntimeError("The satellite catalogue did not provide a visual preview.")
    older, newer = items[0], items[-1]
    old_image, new_image = preview(older), preview(newer)
    new_image = new_image.resize(old_image.size)
    a = np.asarray(old_image, dtype=np.float32)
    b = np.asarray(new_image, dtype=np.float32)
    delta = np.abs(a-b).mean(axis=2)
    changed = delta >= 22
    return {
        "older": old_image, "newer": new_image,
        "older_date": (older.get("properties") or {}).get("datetime", "")[:10],
        "newer_date": (newer.get("properties") or {}).get("datetime", "")[:10],
        "changed_percent": float(changed.mean()*100),
        "mean_difference": float(delta.mean()),
        "scene_ids": [older.get("id"), newer.get("id")],
        "warning": "Visual preview comparison only. Resizing previews does not georegister pixels; the changed-pixel percentage is not facility area or proof of operational change.",
    }

def render_oil_workspace(storage, oil_assets):
    st.title("Oil Intelligence")
    st.caption("AUTOMATIC OIL INFRASTRUCTURE MONITORING · SATELLITE CHANGE · MARKET ANALYSIS · MARITIME ACTIVITY")
    st.info("Oil targets are populated automatically. The workspace does not require manual asset registration or manual collection runs.")

    alpha = tuple(secrets_manager.get_secret_values("ALPHAVANTAGE_API_KEY"))
    fred = tuple(secrets_manager.get_secret_values("FRED_API_KEY"))
    ais = tuple(secrets_manager.get_secret_values("AISSTREAM_API_KEY"))

    # Market data refreshes automatically when the cache expires.
    with st.spinner("Updating oil benchmarks from configured public-data providers…"):
        brief, wti_rows, brent_rows, market_status = _market_snapshot(alpha, fred)
    wti, brent = brief["wti"], brief["brent"]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("WTI crude", f"${wti['latest']:.2f}/bbl" if wti["latest"] is not None else "Unavailable",
              f"{wti['change_7']:+.2f}% · 7 obs" if wti["change_7"] is not None else None)
    k2.metric("Brent crude", f"${brent['latest']:.2f}/bbl" if brent["latest"] is not None else "Unavailable",
              f"{brent['change_7']:+.2f}% · 7 obs" if brent["change_7"] is not None else None)
    k3.metric("Brent − WTI", f"${brief['brent_minus_wti']:.2f}/bbl" if brief["brent_minus_wti"] is not None else "—")
    k4.metric("Oil monitoring targets", f"{len(oil_assets):,}")
    if market_status:
        st.caption(" · ".join(market_status))
    chart_frames = []
    for label, series in (("WTI", wti), ("Brent", brent)):
        if series["points"]:
            frame = pd.DataFrame(series["points"]).rename(columns={"date":"Date","value":label})
            frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
            chart_frames.append(frame.set_index("Date")[[label]])
    if chart_frames:
        st.markdown("### Crude benchmark history")
        st.line_chart(pd.concat(chart_frames, axis=1).sort_index(), height=280)
    st.caption(brief["price_signal"] + " · " + brief["physical_market_assessment"])

    st.divider()
    st.markdown("## Satellite image comparison")
    st.caption("Automatic latest-versus-earlier Sentinel-2 visual previews for a rotating oil facility. Images and calculations appear when the public archive has suitable scenes.")
    if oil_assets:
        # Rotate the displayed facility by UTC day so the user never has to select an asset.
        target = oil_assets[date.today().toordinal() % len(oil_assets)]
        st.markdown(f"**{target['name']}** · {target.get('location','')}")
        try:
            pair = _satellite_pair(float(target["latitude"]), float(target["longitude"]))
            if pair.get("error"):
                st.warning(pair["error"])
            else:
                old_col, new_col = st.columns(2)
                old_col.image(pair["older"], caption=f"Earlier · {pair['older_date']}", use_container_width=True)
                new_col.image(pair["newer"], caption=f"Latest · {pair['newer_date']}", use_container_width=True)
                m1, m2, m3 = st.columns(3)
                m1.metric("Pixels flagged as changed", f"{pair['changed_percent']:.2f}%")
                m2.metric("Mean pixel difference", f"{pair['mean_difference']:.1f}/255")
                m3.metric("Scenes compared", "2")
                st.caption(pair["warning"])
        except Exception as exc:
            st.warning(f"Satellite comparison unavailable: {type(exc).__name__}. The imagery catalogue may not have suitable scenes.")
    else:
        st.warning("No automatically populated oil facilities are available.")

    st.divider()
    st.markdown("## Live oil-shipping corridors")
    st.caption("AIS position reports enriched with static vessel identity data. Only AIS ship types 80–89 (tanker class) are shown; vessels without a reported type are excluded.")
    from datetime import datetime, timezone
    lane_index = (int(datetime.now(timezone.utc).timestamp()) // 900) % len(OIL_LANES)
    vessel_data = _vessel_snapshot(ais, lane_index)
    all_rows = vessel_data.get("rows", [])
    rows = []
    for row in all_rows:
        meta = row.get("metadata") or {}
        try:
            ship_type = int(meta.get("ship_type"))
        except (TypeError, ValueError):
            continue
        if 80 <= ship_type <= 89:
            rows.append(row)
    if rows:
        points = []
        for row in rows:
            meta = row.get("metadata") or {}
            try:
                points.append({"Name": meta.get("ship_name") or f"MMSI {meta.get('mmsi')}",
                               "Latitude": float(meta["latitude"]), "Longitude": float(meta["longitude"]),
                               "Vessel type": meta.get("ship_type"), "Destination": meta.get("destination"),
                               "Speed (knots)": meta.get("speed_over_ground"),
                               "Course": meta.get("course_over_ground"), "Reported (UTC)": row.get("observed_at"),
                               "MMSI": meta.get("mmsi")})
            except (KeyError, TypeError, ValueError):
                continue
        if points:
            import plotly.express as px
            frame = pd.DataFrame(points)
            fig = px.scatter_geo(frame, lat="Latitude", lon="Longitude", hover_name="Name",
                                 hover_data=["MMSI","Speed (knots)","Course","Reported (UTC)"],
                                 projection="natural earth")
            fig.update_layout(height=430, margin={"l":0,"r":0,"t":0,"b":0},
                              paper_bgcolor="#0b0f14", font_color="#e8edf3",
                              geo={"showland":True,"landcolor":"#17232e","showocean":True,
                                   "oceancolor":"#081521","showcoastlines":True,
                                   "coastlinecolor":"#405366"})
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar":False})
            st.dataframe(frame, use_container_width=True, hide_index=True)
        else:
            st.info("AISstream returned no valid vessel positions in this sample.")
    else:
        st.info(f"No classified oil tankers returned for {vessel_data.get('lane')}. {vessel_data.get('error') or 'The corridor may be quiet, or AIS static vessel-type data was not broadcast during this sample.'}")
    st.caption(f"Corridor sampled: {vessel_data.get('lane')} · Snapshot window: 8 seconds · Cache: 15 minutes. This is not continuous global AIS coverage.")

    st.divider()
    st.markdown("## Mathematical oil signals")
    math_rows = []
    for name, series in (("WTI", wti), ("Brent", brent)):
        values = [float(x["value"]) for x in series.get("points", []) if x.get("value") is not None]
        if len(values) >= 2:
            latest, previous = values[-1], values[-2]
            math_rows.append({"Benchmark":name,"Latest":latest,"Previous":previous,
                              "Daily change":latest-previous,
                              "Daily change (%)":((latest-previous)/previous*100) if previous else None,
                              "30-observation change (%)":series.get("change_30"),
                              "Observations":len(values)})
    if math_rows:
        st.dataframe(pd.DataFrame(math_rows), use_container_width=True, hide_index=True)
    else:
        st.info("Mathematical signals will populate when at least two valid price observations are available.")
    st.caption("Calculations are performed on provider observations. Price momentum is descriptive, not a production estimate, supply forecast or trading recommendation.")
