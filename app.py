from __future__ import annotations

import json
from datetime import date, timedelta
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from red_eye.assets import ASSET_TYPES, discover_assets, get_asset, list_assets, resolve_place_bbox
from red_eye import core, intelligence, research, planet, gleif

from red_eye.core import (
    credentials_status, get_active_session, get_latest_session, init_db,
    observations, provider_runs, session_progress, start_scheduler, start_session,
    thermal_detections, vessel_positions,
)

st.set_page_config(
    page_title="RED EYE — Oil Intelligence",
    page_icon="R",
    layout="wide",
    initial_sidebar_state="auto",
)

# Direction: a precise, investigative operations room for analysts tracking physical oil flows.
# World: night-shift instruments, shipping lanes, industrial infrastructure and satellite observation.
# Signature: every figure carries its source and observation time; unknown stays unknown.
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap');
:root { color-scheme: dark; --bg:#090c10; --panel:#11161d; --raised:#171e27; --line:#27313c; --text:#edf1f5; --muted:#9aa6b2; --quiet:#71808e; --red:#df554e; --cyan:#70b9c8; --green:#70b68b; }
html, body, [data-testid="stAppViewContainer"] { background:var(--bg); color:var(--text); font-family:'IBM Plex Sans',sans-serif; }
[data-testid="stHeader"] { background:rgba(9,12,16,.92); }
[data-testid="stSidebar"] { background:#0d1117; border-right:1px solid var(--line); }
[data-testid="stSidebar"] > div { padding-top:1.2rem; }
.block-container { max-width:1680px; padding-top:1.2rem; padding-bottom:3rem; }
h1,h2,h3 { font-family:'IBM Plex Sans',sans-serif; letter-spacing:-.025em; font-weight:500; color:var(--text); }
h1 { font-size:clamp(1.8rem,3vw,2.45rem); }
h2 { font-size:1.2rem; }
p, label, [data-testid="stCaptionContainer"] { color:var(--muted); }
code, .mono, [data-testid="stMetricValue"], [data-testid="stMetricLabel"] { font-family:'DM Mono',monospace !important; }
[data-testid="stMetric"] { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:15px 16px; min-height:112px; }
[data-testid="stMetricLabel"] { color:var(--muted); font-size:.75rem; letter-spacing:.02em; }
[data-testid="stMetricValue"] { font-size:1.65rem; color:var(--text); }
[data-testid="stMetricDelta"] { font-size:.72rem; }
div[data-testid="stVerticalBlockBorderWrapper"] { background:var(--panel); border:1px solid var(--line); border-radius:12px; }
.stButton > button { border-radius:8px; min-height:42px; border:1px solid #36424f; background:#1a222c; color:var(--text); font-weight:500; transition:background .16s ease,border-color .16s ease; }
.stButton > button:hover { border-color:#657381; background:#232d38; color:white; }
.stButton > button[kind="primary"] { background:#df554e; border-color:#df554e; color:#fff; }
.stButton > button[kind="primary"]:hover { background:#c74741; border-color:#c74741; }
div[data-baseweb="tab-list"] { gap:8px; border-bottom:1px solid var(--line); }
button[data-baseweb="tab"] { color:var(--muted); padding:10px 14px; }
button[data-baseweb="tab"][aria-selected="true"] { color:var(--text); border-bottom-color:var(--red); }
[data-testid="stDataFrame"], [data-testid="stTable"] { border:1px solid var(--line); border-radius:10px; overflow:hidden; }
input, textarea, [data-baseweb="select"] > div { background:#111820 !important; border-color:#34404c !important; }
hr { border-color:var(--line); }
.eyebrow { font:500 11px 'DM Mono',monospace; text-transform:uppercase; letter-spacing:.13em; color:var(--quiet); }
.brand { font:500 20px 'DM Mono',monospace; letter-spacing:.12em; color:#f1f3f5; }
.brand span { color:var(--red); }
.status { display:inline-flex; gap:8px; align-items:center; padding:6px 10px; border:1px solid var(--line); border-radius:7px; color:var(--muted); font:12px 'DM Mono',monospace; }
.dot { width:7px; height:7px; border-radius:50%; background:#64717e; display:inline-block; }
.dot.live { background:var(--green); }
.dot.error { background:var(--red); }
.panel-title { font-size:14px; font-weight:500; color:var(--text); margin-bottom:2px; }
.panel-sub { color:var(--quiet); font:11px 'DM Mono',monospace; }
.kpi-note { color:var(--quiet); font-size:11px; margin-top:4px; }
.section-rule { border-top:1px solid var(--line); margin:18px 0; }
.small-note { font-size:12px; color:var(--muted); line-height:1.55; }
.source-ok { color:var(--green); }
.source-off { color:var(--quiet); }
.source-bad { color:var(--red); }
div[data-testid="stAlert"] { border-radius:9px; }
@media(max-width:760px) {
 .block-container { padding-left:1rem; padding-right:1rem; padding-top:.8rem; }
 [data-testid="stMetric"] { min-height:94px; padding:11px; }
 [data-testid="stMetricValue"] { font-size:1.25rem; }
 h1 { font-size:1.7rem; }
 div[data-baseweb="tab-list"] { overflow-x:auto; flex-wrap:nowrap; }
}
@media(prefers-reduced-motion:reduce) { *,*::before,*::after { transition:none !important; animation:none !important; scroll-behavior:auto !important; } }

/* RED EYE analyst workbench visual system */
:root { --bg:#080b0f; --panel:#0e141b; --raised:#141c25; --line:#26313d; --text:#e8edf2; --muted:#9ba8b5; --quiet:#657483; --red:#d94b48; --cyan:#79b9c5; }
.block-container { max-width:1840px; padding-top:.75rem; }
[data-testid="stSidebar"] { background:#090e14; border-right:1px solid #202b36; }
.brand { font-size:19px; letter-spacing:.17em; }
[data-testid="stTabs"] { border:1px solid #26313d; border-radius:10px; background:#0b1016; padding:5px 7px 0; }
div[data-baseweb="tab-list"] { gap:3px; border:0; background:transparent; }
button[data-baseweb="tab"] { border-radius:6px 6px 0 0; padding:11px 15px; font:500 12px 'DM Mono',monospace; letter-spacing:.015em; }
button[data-baseweb="tab"][aria-selected="true"] { background:#17212b; border-bottom:2px solid var(--red); color:#f1f4f7; }
[data-testid="stMetric"] { background:linear-gradient(145deg,#111923,#0d131a); border:1px solid #283441; border-radius:7px; min-height:100px; padding:13px 15px; }
[data-testid="stMetricLabel"] { text-transform:uppercase; letter-spacing:.075em; font-size:10px; }
[data-testid="stMetricValue"] { font-size:1.55rem; letter-spacing:-.035em; }
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius:7px; background:#0e141b; border-color:#26313d; }
[data-testid="stDataFrame"] { border:1px solid #283441; border-radius:7px; }
.stButton > button, .stDownloadButton > button, [data-testid="stLinkButton"] a { border-radius:5px; font:500 11px 'DM Mono',monospace; letter-spacing:.04em; min-height:38px; }
.stButton > button[kind="primary"] { background:#b93f3c; border-color:#d6534e; }
.stButton > button[kind="primary"]:hover { background:#d14a45; }
.eyebrow { letter-spacing:.16em; font-size:10px; color:#8b9aa8; }
.workspace-head { display:flex; justify-content:space-between; align-items:flex-end; gap:18px; padding:12px 0 17px; border-bottom:1px solid #27313c; margin-bottom:16px; }
.workspace-kicker { font:500 10px 'DM Mono',monospace; color:#8a98a6; letter-spacing:.16em; text-transform:uppercase; }
.workspace-title { font:500 clamp(24px,3vw,34px) 'IBM Plex Sans',sans-serif; color:#f1f4f7; letter-spacing:-.045em; margin-top:5px; }
.workspace-sub { font:12px 'IBM Plex Sans',sans-serif; color:#93a0ad; margin-top:5px; }
.workspace-meta { text-align:right; color:#91a0ad; font:10px 'DM Mono',monospace; line-height:1.9; white-space:nowrap; }
@media(max-width:760px) { .workspace-head { align-items:flex-start; flex-direction:column; gap:7px; } .workspace-meta { text-align:left; } button[data-baseweb="tab"] { padding:9px 10px; font-size:10px; } }

</style>
""", unsafe_allow_html=True)

init_db()
try:
    APP_SECRETS = st.secrets
except Exception:
    APP_SECRETS = {}
start_scheduler(APP_SECRETS)

with st.sidebar:
    st.markdown('<div class="brand">RED<span> / </span>EYE</div>', unsafe_allow_html=True)
    st.caption("GLOBAL INTELLIGENCE SYSTEM")
    st.markdown("---")
    st.markdown('<div class="eyebrow">Sector workspace</div>', unsafe_allow_html=True)
    st.markdown("**Oil & crude oil**")
    st.caption("Commercial · Economic · Materials — planned")
    st.markdown("---")
    st.markdown('<div class="eyebrow">Collection sources</div>', unsafe_allow_html=True)
    configured = credentials_status(APP_SECRETS)
    for provider, ready in configured.items():
        mark = "●" if ready else "○"
        state = "Configured" if ready else "Not configured"
        st.markdown(f'<div style="display:flex;justify-content:space-between;font-size:12px;padding:5px 0;color:#9aa6b2"><span>{provider}</span><span style="font-family:DM Mono;color:{"#70b68b" if ready else "#71808e"}">{mark} {state}</span></div>', unsafe_allow_html=True)
    st.markdown("---")
    st.caption("No collection runs on page load")
    st.caption("Session length · 60 minutes")
    st.caption("Collection interval · 5 minutes")

if not any(configured.get(name) for name in ("EIA","FRED","Alpha Vantage","NASA FIRMS","AISstream")):
    st.warning("No enabled oil data-source credentials were detected. GO LIVE will start the session timer, but providers will return no live observations until a supported source is configured.")

def fmt_time(seconds: int) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"

def money(value):
    if value is None:
        return "—"
    return f"${float(value):,.2f}"

def metric_row(session_id: str | None):
    if not session_id:
        return [None, None, None, None]
    rows = {}
    for metric in ("BRENT", "WTI", "US_CRUDE_STOCKS", "US_CRUDE_PRODUCTION"):
        found = observations(metric, 1, session_id=session_id)
        rows[metric] = found[0] if found else None
    return [rows["BRENT"], rows["WTI"], rows["US_CRUDE_STOCKS"], rows["US_CRUDE_PRODUCTION"]]

def render_globe(session_id: str | None):
    points = thermal_detections(session_id=session_id, limit=5000) if session_id else []
    vessels = vessel_positions(session_id=session_id, limit=3000) if session_id else []
    fig = go.Figure()
    if points:
        df = pd.DataFrame(points)
        fig.add_trace(go.Scattergeo(
            lon=df["longitude"], lat=df["latitude"], mode="markers",
            marker=dict(size=5, color=df["frp"].clip(lower=0.1), colorscale=[[0,"#e5a15b"],[1,"#df554e"]],
                        opacity=.78, sizemode="area", sizeref=max(float(df["frp"].max()),1)/36,
                        line=dict(width=.3,color="#f4c6a4")),
            customdata=df[["confidence","frp","acquired_at","satellite"]].fillna("").values,
            hovertemplate="<b>NASA FIRMS thermal observation</b><br>%{lat:.3f}, %{lon:.3f}<br>Confidence: %{customdata[0]}<br>FRP: %{customdata[1]} MW<br>Acquired: %{customdata[2]}<br>Satellite: %{customdata[3]}<extra></extra>",
            name="NASA FIRMS thermal detections",
        ))
    if vessels:
        latest = pd.DataFrame(vessels).sort_values("retrieved_at").drop_duplicates("mmsi", keep="last")
        tankers = latest[latest["ship_type"].between(80,89, inclusive="both")] if "ship_type" in latest else latest.iloc[0:0]
        other = latest.drop(tankers.index)
        if not other.empty:
            fig.add_trace(go.Scattergeo(
                lon=other["longitude"],lat=other["latitude"],mode="markers",
                marker=dict(size=5,color="#70b9c8",opacity=.8,line=dict(width=.4,color="#d5edf1")),
                customdata=other[["mmsi","ship_name","sog","destination"]].fillna("").values,
                hovertemplate="<b>Vessel</b><br>%{customdata[1]} · MMSI %{customdata[0]}<br>%{lat:.3f}, %{lon:.3f}<br>Speed: %{customdata[2]} kn<br>Destination: %{customdata[3]}<extra></extra>",
                name="AISstream vessels",
            ))
        if not tankers.empty:
            fig.add_trace(go.Scattergeo(
                lon=tankers["longitude"],lat=tankers["latitude"],mode="markers",
                marker=dict(size=7,color="#df554e",opacity=.9,line=dict(width=.5,color="#f3c3bf")),
                customdata=tankers[["mmsi","ship_name","sog","destination"]].fillna("").values,
                hovertemplate="<b>Tanker-class vessel · AIS type 80–89</b><br>%{customdata[1]} · MMSI %{customdata[0]}<br>%{lat:.3f}, %{lon:.3f}<br>Speed: %{customdata[2]} kn<br>Destination: %{customdata[3]}<extra></extra>",
                name="AIS type 80–89",
            ))
    fig.update_layout(
        height=520, margin=dict(l=0,r=0,t=4,b=0), paper_bgcolor="#11161d", plot_bgcolor="#11161d",
        font=dict(family="IBM Plex Sans",color="#a9b5c0",size=11),
        geo=dict(
            projection=dict(type="orthographic", rotation=dict(lon=12,lat=18)),
            showland=True, landcolor="#27323b", showocean=True, oceancolor="#0b1721",
            showcountries=True, countrycolor="#3d4a55", showcoastlines=True, coastlinecolor="#61717d",
            showlakes=True, lakecolor="#0b1721", bgcolor="#11161d",
            lonaxis=dict(showgrid=True,gridcolor="#24333e",gridwidth=.4),
            lataxis=dict(showgrid=True,gridcolor="#24333e",gridwidth=.4),
        ),
        legend=dict(orientation="h",y=1.02,x=0.02),
    )
    return fig, len(points) + len(vessels), points, vessels

def source_freshness(session_id: str | None):
    if not session_id:
        return []
    rows = [r for r in provider_runs(100) if r["session_id"] == session_id]
    latest = {}
    for row in rows:
        latest.setdefault(row["provider"], row)
    return list(latest.values())

active_session_at_header = get_active_session()
header_state = "COLLECTION ACTIVE" if active_session_at_header else "STANDBY · COLLECTION OFF"
header_cycle = f"CYCLE {session_progress(active_session_at_header)['completed']}/12" if active_session_at_header else "NO LIVE REQUESTS"
st.markdown(f"""<div class="workspace-head"><div><div class="workspace-kicker">RED EYE / GLOBAL INTELLIGENCE SYSTEM / OIL SECTOR</div><div class="workspace-title">Intelligence workspace</div><div class="workspace-sub">Investigate assets, follow evidence and examine the physical oil system.</div></div><div class="workspace-meta">WORKSPACE&nbsp; OIL-01<br>{header_state}<br>{header_cycle}</div></div>""", unsafe_allow_html=True)

@st.fragment(run_every="15s")
def live_controls():
    session = get_active_session()
    last = get_latest_session()
    left, right = st.columns([1.35, 1])
    with left:
        if session:
            st.markdown('<span class="status"><span class="dot live"></span> COLLECTION SESSION ACTIVE</span>', unsafe_allow_html=True)
        elif last and last.get("status") == "completed":
            st.markdown('<span class="status"><span class="dot"></span> LAST SESSION COMPLETE</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span class="status"><span class="dot"></span> STANDBY · NO LIVE DATA REQUESTED</span>', unsafe_allow_html=True)
    with right:
        if not session:
            if st.button("GO LIVE  ·  60 MIN", type="primary", use_container_width=True):
                start_session()
                st.rerun()
        else:
            st.button("GO LIVE  ·  SESSION RUNNING", disabled=True, use_container_width=True)
    if not session:
        st.caption("Live figures are intentionally blank until you start a collection session. Historical records remain available in the history view.")
        return
    progress = session_progress(session)
    st.progress(min(progress["completed"] / 12, 1.0), text=f"Collection cycle {min(progress['completed'],12)} of 12  ·  {fmt_time(progress['remaining'])} remaining")
    st.caption(f"Started {session['started_at'].replace('T',' ').replace('+00:00',' UTC')}  ·  Ends {session['ends_at'].replace('T',' ').replace('+00:00',' UTC')}  ·  Next scheduled check every 5 minutes")

live_controls()

tabs = st.tabs(["01 Overview", "02 Markets", "03 Maritime", "04 Assets", "05 Evidence", "06 Archive", "07 Network", "08 Cases", "09 Research", "10 Alerts", "11 Reports"])

with tabs[0]:
    session = get_active_session()
    sid = session["id"] if session else None
    brent, wti, stocks, production = metric_row(sid)
    thermal = thermal_detections(session_id=sid, limit=5000) if sid else []
    cols = st.columns(4)
    cols[0].metric("Brent spot", money(brent["value"]) if brent else "—", help="USD per barrel · latest provider observation in this live session")
    cols[1].metric("WTI spot", money(wti["value"]) if wti else "—", help="USD per barrel · latest provider observation in this live session")
    cols[2].metric("U.S. commercial crude stocks", f"{stocks['value']:,.0f} kb" if stocks else "—", help="EIA WCESTUS1 · thousand barrels · excludes SPR")
    cols[3].metric("U.S. crude production", f"{production['value']:,.0f} kb/d" if production else "—", help="EIA WCRFPUS2 · thousand barrels per day")
    for label, record in (("Brent", brent), ("WTI", wti), ("Stocks", stocks), ("Production", production)):
        if record:
            st.caption(f"{label}: {record['provider']} · observed {record['observed_at']} · retrieved {record['retrieved_at']} UTC")
    world_prod = observations("WORLD_LIQUIDS_PRODUCTION", 1, session_id=sid)[0] if sid and observations("WORLD_LIQUIDS_PRODUCTION", 1, session_id=sid) else None
    world_cons = observations("WORLD_LIQUIDS_CONSUMPTION", 1, session_id=sid)[0] if sid and observations("WORLD_LIQUIDS_CONSUMPTION", 1, session_id=sid) else None
    st.markdown("#### Global liquids balance · EIA STEO")
    world_cols = st.columns(2)
    world_cols[0].metric("World liquids production", f"{world_prod['value']:,.1f} mb/d" if world_prod else "—")
    world_cols[1].metric("World liquids consumption", f"{world_cons['value']:,.1f} mb/d" if world_cons else "—")
    if world_prod or world_cons:
        st.caption("EIA STEO periods: " + " · ".join(f"{r['metric']}: {r['observed_at']} (retrieved {r['retrieved_at']})" for r in (world_prod,world_cons) if r))
    st.caption("Monthly EIA Short-Term Energy Outlook series. These are model estimates/forecasts, not live physical-flow measurements.")
    runs = source_freshness(sid)
    successful = sum(1 for r in runs if r["status"] == "success")
    st.markdown("#### Global observation globe")
    st.caption("Rotate and inspect the Earth. Thermal detections are satellite fire/heat observations, not proof of an oil facility incident.")
    globe, npoints, globe_rows, vessel_rows = render_globe(sid)
    selected = st.plotly_chart(globe, use_container_width=True, key="oil-observation-globe",
                               config={"displayModeBar": True, "scrollZoom": True},
                               on_select="rerun", selection_mode="points",
                               alt="Interactive orthographic globe showing NASA FIRMS thermal observations")
    try:
        chosen = selected["selection"]["points"]
        if chosen:
            index = int(chosen[0]["point_index"])
            curve = int(chosen[0]["curve_number"])
            layer_name = globe.data[curve].name if curve < len(globe.data) else ""
            if layer_name == "NASA FIRMS thermal detections" and 0 <= index < len(globe_rows):
                record = globe_rows[index]
                st.markdown("**Selected thermal observation**")
                detail_cols = st.columns(4)
                detail_cols[0].metric("Latitude", f"{record['latitude']:.4f}")
                detail_cols[1].metric("Longitude", f"{record['longitude']:.4f}")
                detail_cols[2].metric("FRP", f"{record['frp'] or 0:.2f} MW")
                detail_cols[3].metric("Confidence", str(record['confidence'] or "Unknown"))
                st.caption(f"Acquired {record['acquired_at']} · {record['satellite'] or 'Satellite unknown'} · This is a thermal detection, not a confirmed oil incident")
            elif layer_name in ("AISstream vessels", "AIS type 80–89"):
                st.caption("Select a vessel in the Shipping tab for its latest received identity, position and voyage fields")
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    if sid and npoints:
        st.caption(f"{len(globe_rows):,} NASA FIRMS thermal observations · {len(vessel_rows):,} AIS position/static messages in this session")
    elif sid:
        st.info("No thermal observations have been returned in this session yet. Check the NASA FIRMS source status below.")
    else:
        st.markdown('<div style="padding:22px;border:1px dashed #34404c;border-radius:10px;color:#9aa6b2">The globe is ready. Start GO LIVE to request current observations. No sample markers or invented asset locations are displayed.</div>', unsafe_allow_html=True)
    st.markdown("#### Latest source checks")
    if sid and runs:
        run_df = pd.DataFrame([{"Source":r["provider"],"Result":r["status"].replace("_"," ").title(),"Last check":r["finished_at"],"Details":r["detail"]} for r in runs])
        st.dataframe(run_df, hide_index=True, use_container_width=True)
    elif sid:
        st.caption("Waiting for the first collection cycle")
    else:
        st.caption("No source checks have been made")

with tabs[1]:
    session = get_active_session()
    sid = session["id"] if session else None
    st.markdown("#### Crude benchmark history")
    st.caption("EIA and FRED publish observed benchmark records on their own schedules. A five-minute check does not mean the market data itself updates every five minutes.")
    if not sid:
        st.info("Brent and WTI values are blank until GO LIVE. Stored observations are available under History.")
    else:
        series = {}
        for metric in ("BRENT","WTI"):
            rows = observations(metric, 300, session_id=sid)
            if rows:
                df = pd.DataFrame(rows)
                df["date"] = pd.to_datetime(df["observed_at"], errors="coerce")
                df = df.dropna(subset=["date"]).sort_values("date").drop_duplicates("date", keep="last")
                series[metric] = df
        if series:
            fig = go.Figure()
            for metric, df in series.items():
                fig.add_trace(go.Scatter(x=df["date"],y=df["value"],mode="lines",name=metric,
                    line=dict(width=2.2,color="#df554e" if metric=="BRENT" else "#70b9c8"),
                    hovertemplate="%{x|%d %b %Y}<br>$%{y:.2f}/bbl<extra>"+metric+"</extra>"))
            fig.update_layout(height=360,margin=dict(l=8,r=8,t=16,b=8),paper_bgcolor="#11161d",plot_bgcolor="#11161d",
                font=dict(color="#a9b5c0"),xaxis=dict(gridcolor="#27313c",title=None),yaxis=dict(gridcolor="#27313c",title="USD / barrel"),
                legend=dict(orientation="h",y=1.12,x=0))
            st.plotly_chart(fig,use_container_width=True)
            latest_rows = []
            for metric, df in series.items():
                row=df.iloc[-1]
                latest_rows.append({"Benchmark":metric,"USD / bbl":round(float(row["value"]),2),"Observation date":row["date"].strftime("%Y-%m-%d"),"Provider":row["provider"]})
            st.dataframe(pd.DataFrame(latest_rows),hide_index=True,use_container_width=True)
        else:
            st.warning("No benchmark observations have been returned yet. Review the provider results under Intelligence.")
    st.markdown("#### Global liquids production & consumption")
    if not sid:
        st.caption("World supply/demand series remain blank until GO LIVE.")
    else:
        world_series = {}
        for metric, label in (("WORLD_LIQUIDS_PRODUCTION","Production"),("WORLD_LIQUIDS_CONSUMPTION","Consumption")):
            records = observations(metric, 120, session_id=sid)
            if records:
                wdf = pd.DataFrame(records)
                wdf["month"] = pd.to_datetime(wdf["observed_at"], errors="coerce")
                wdf = wdf.dropna(subset=["month"]).sort_values("month").drop_duplicates("month", keep="last")
                world_series[label] = wdf
        if world_series:
            wfig = go.Figure()
            for label, wdf in world_series.items():
                wfig.add_trace(go.Scatter(x=wdf["month"],y=wdf["value"],mode="lines",name=label,
                    line=dict(width=2.2,color="#df554e" if label=="Production" else "#70b9c8"),
                    hovertemplate="%{x|%b %Y}<br>%{y:.2f} million barrels/day<extra>"+label+"</extra>"))
            wfig.update_layout(height=330,margin=dict(l=8,r=8,t=12,b=8),paper_bgcolor="#11161d",plot_bgcolor="#11161d",
                font=dict(color="#a9b5c0"),xaxis=dict(gridcolor="#27313c",title=None),
                yaxis=dict(gridcolor="#27313c",title="Million barrels/day"),legend=dict(orientation="h",y=1.12,x=0))
            st.plotly_chart(wfig,use_container_width=True)
        else:
            st.caption("No world liquids series returned by EIA in this session.")
    st.caption("Source: EIA Short-Term Energy Outlook. Historical estimates and projections are not a real-time tanker or facility inventory feed.")
    st.markdown("#### Benchmark definitions")
    st.markdown("- **Brent** — international crude benchmark, as reported by the configured source")
    st.markdown("- **WTI** — US light sweet crude benchmark, as reported by the configured source")
    st.caption("These are provider observations, not executable exchange quotes or trading signals.")

with tabs[2]:
    st.markdown("#### Tankers & shipping")
    session = get_active_session()
    sid = session["id"] if session else None
    if not sid:
        st.info("Vessel positions remain blank until GO LIVE.")
    else:
        vessel_records = vessel_positions(session_id=sid, limit=3000)
        if vessel_records:
            vessel_df = pd.DataFrame(vessel_records).sort_values("retrieved_at")
            latest_vessels = vessel_df.drop_duplicates("mmsi", keep="last").copy()
            latest_vessels["vessel_class"] = latest_vessels["ship_type"].apply(
                lambda value: "Tanker-class (AIS 80–89)" if pd.notna(value) and 80 <= int(value) <= 89
                else ("Not reported" if pd.isna(value) else "Other AIS type")
            )
            tanker_count = int(latest_vessels["vessel_class"].eq("Tanker-class (AIS 80–89)").sum())
            summary = st.columns(3)
            summary[0].metric("Unique MMSIs observed", f"{len(latest_vessels):,}")
            summary[1].metric("Tanker-class vessels", f"{tanker_count:,}")
            summary[2].metric("Position messages stored", f"{len(vessel_records):,}")
            st.caption("AIS type codes 80–89 identify tanker-class vessel categories, not confirmed crude-oil cargo. A missing type is not assumed to be a tanker.")
            vessel_fig = go.Figure()
            for label, subset, color in (
                ("Tanker-class vessels", latest_vessels[latest_vessels["vessel_class"]=="Tanker-class (AIS 80–89)"], "#df554e"),
                ("Other / unknown AIS types", latest_vessels[latest_vessels["vessel_class"]!="Tanker-class (AIS 80–89)"], "#70b9c8"),
            ):
                if not subset.empty:
                    vessel_fig.add_trace(go.Scattergeo(
                        lon=subset["longitude"],lat=subset["latitude"],mode="markers",
                        marker=dict(size=6,color=color,opacity=.85),
                        customdata=subset[["mmsi","ship_name","sog","destination"]].fillna("").values,
                        hovertemplate="<b>"+label+"</b><br>%{customdata[1]}<br>MMSI %{customdata[0]}<br>%{lat:.3f}, %{lon:.3f}<br>Speed %{customdata[2]} kn<br>Destination %{customdata[3]}<extra></extra>",
                        name=label,
                    ))
            vessel_fig.update_layout(height=430,margin=dict(l=0,r=0,t=8,b=0),paper_bgcolor="#11161d",plot_bgcolor="#11161d",
                font=dict(color="#a9b5c0",size=11),geo=dict(projection=dict(type="orthographic"),
                showland=True,landcolor="#27323b",showocean=True,oceancolor="#0b1721",showcoastlines=True,
                coastlinecolor="#61717d",showcountries=True,countrycolor="#3d4a55",bgcolor="#11161d"),
                legend=dict(orientation="h",y=1.02,x=0))
            st.plotly_chart(vessel_fig,use_container_width=True,alt="AISstream vessel positions on an interactive globe")
            display = latest_vessels[["ship_name","mmsi","vessel_class","ship_type","latitude","longitude","sog","cog","destination","observed_at"]].copy()
            display.columns = ["Vessel","MMSI","AIS classification","AIS type","Latitude","Longitude","Speed kn","Course °","Destination","Observed at"]
            st.dataframe(display,hide_index=True,use_container_width=True)
            choices = latest_vessels["mmsi"].astype(str).tolist()
            names = {str(row["mmsi"]): (str(row["ship_name"]).strip() if pd.notna(row["ship_name"]) and str(row["ship_name"]).strip() else "Name not received") for _,row in latest_vessels.iterrows()}
            selected_mmsi = st.selectbox("Inspect vessel",choices,format_func=lambda value:f"{names[value]} · {value}")
            profile = latest_vessels[latest_vessels["mmsi"].astype(str)==selected_mmsi].iloc[-1]
            st.markdown("#### Vessel profile")
            p1,p2,p3,p4 = st.columns(4)
            p1.metric("Name",names[selected_mmsi])
            p2.metric("MMSI",selected_mmsi)
            p3.metric("AIS type",str(profile["ship_type"]) if pd.notna(profile["ship_type"]) else "Not reported")
            p4.metric("Classification",str(profile["vessel_class"]))
            p5,p6,p7,p8 = st.columns(4)
            p5.metric("Latitude",f"{profile['latitude']:.4f}")
            p6.metric("Longitude",f"{profile['longitude']:.4f}")
            p7.metric("Speed",f"{profile['sog']:.1f} kn" if pd.notna(profile["sog"]) else "—")
            p8.metric("Course",f"{profile['cog']:.1f}°" if pd.notna(profile["cog"]) else "—")
            st.caption(f"Destination: {profile['destination'] if pd.notna(profile['destination']) and profile['destination'] else 'Not reported'} · IMO: {profile['imo'] if pd.notna(profile['imo']) and profile['imo'] else 'Not reported'} · Call sign: {profile['call_sign'] if pd.notna(profile['call_sign']) and profile['call_sign'] else 'Not reported'}")
            st.caption(f"Last received {profile['retrieved_at']} UTC · observation time {profile['observed_at']}")
            trail = vessel_df[vessel_df["mmsi"].astype(str)==selected_mmsi].sort_values("retrieved_at").drop_duplicates(["latitude","longitude","observed_at"])
            if len(trail) > 1:
                trail_fig = go.Figure(go.Scattergeo(lon=trail["longitude"],lat=trail["latitude"],mode="lines+markers",
                    line=dict(color="#70b9c8",width=2),marker=dict(size=5,color="#df554e"),
                    hovertemplate="%{lat:.4f}, %{lon:.4f}<extra>Observed position</extra>"))
                trail_fig.update_layout(height=300,margin=dict(l=0,r=0,t=8,b=0),paper_bgcolor="#11161d",
                    geo=dict(projection=dict(type="orthographic"),showland=True,landcolor="#27323b",
                    showocean=True,oceancolor="#0b1721",showcoastlines=True,coastlinecolor="#61717d",bgcolor="#11161d"))
                st.markdown("**Observed position trail**")
                st.plotly_chart(trail_fig,use_container_width=True,alt="Sampled AIS position trail for selected vessel")
                st.caption("This line connects received AIS observations only. It is not a complete or continuously tracked voyage route.")
            else:
                st.caption("A route trail will appear if later collection cycles receive additional positions for this MMSI.")
            st.info("Cargo, load quantity, ETA and port-call intent are not provided by this position record. RED EYE does not infer them from the vessel's location.")
        elif configured["AISstream"]:
            st.info("No AIS position messages have been received in this session yet. Check the AISstream result under Intelligence.")
        else:
            st.warning("AISstream is not configured. Add AISSTREAM_API_KEY in Streamlit secrets to enable vessel collection.")
    st.caption("Sampling design: one bounded 8-second global WebSocket sample per 5-minute collection cycle, capped at 500 messages. AIS is event-driven and coverage is not complete or continuous; missed messages are not replayed by AISstream.")

with tabs[3]:
    st.markdown("#### Storage, terminals and infrastructure")
    st.markdown("##### Discover individual oil assets")
    st.caption("Search OpenStreetMap by place name. This is an explicit lookup; it does not run when RED EYE opens. Results are mapped records, not proof that a facility is currently operating.")
    with st.form("osm_oil_asset_search", clear_on_submit=False):
        place_query = st.text_input(
            "Place, port or industrial area",
            placeholder="e.g. Ras Tanura, Saudi Arabia",
            help="Use a city, port, refinery area or smaller region. Very large areas must be narrowed.",
        )
        search_assets_clicked = st.form_submit_button("SEARCH OIL ASSETS", type="primary", use_container_width=True)
    if search_assets_clicked:
        try:
            with st.spinner("Resolving location and querying mapped oil infrastructure…"):
                resolved_place, search_bbox = resolve_place_bbox(place_query)
                search_result = discover_assets(search_bbox)
            st.session_state["red_eye_asset_search"] = {
                "place": resolved_place,
                "bbox": search_bbox,
                "searched_at": search_result["searched_at"],
                "count": search_result["count"],
            }
            st.success(f"Found {search_result['count']:,} mapped oil-sector assets in the selected area.")
        except Exception as exc:
            st.error(str(exc))
    search_meta = st.session_state.get("red_eye_asset_search")
    if search_meta:
        st.caption(f"Last lookup: {search_meta['place']} · {search_meta['searched_at']} UTC · {search_meta['count']:,} mapped assets returned")
    saved_assets = list_assets(limit=5000)
    if saved_assets:
        type_options = ["All asset types", *ASSET_TYPES]
        chosen_type = st.selectbox("Filter asset catalogue", type_options, key="red_eye_asset_type_filter")
        visible_assets = [a for a in saved_assets if chosen_type == "All asset types" or a["asset_type"] == chosen_type]
        st.caption(f"{len(visible_assets):,} matching records · {len(saved_assets):,} saved mapped assets")
        if visible_assets:
            asset_df = pd.DataFrame([{
                "Asset": a["name"],
                "Type": a["asset_type"],
                "Latitude": round(a["latitude"], 5),
                "Longitude": round(a["longitude"], 5),
                "OSM updated": a["source_updated_at"] or "Not supplied",
                "Last checked": a["last_seen_at"],
            } for a in visible_assets])
            st.dataframe(asset_df, hide_index=True, use_container_width=True)
            asset_choices = [a["asset_id"] for a in visible_assets]
            asset_names = {a["asset_id"]: f"{a['name']} · {a['asset_type']}" for a in visible_assets}
            chosen_asset_id = st.selectbox(
                "Open asset profile",
                asset_choices,
                format_func=lambda value: asset_names[value],
                key="red_eye_asset_profile_select",
            )
            selected_asset = get_asset(chosen_asset_id)
            if selected_asset:
                st.markdown("**Asset profile**")
                profile_cols = st.columns(4)
                profile_cols[0].metric("Classification", selected_asset["asset_type"])
                profile_cols[1].metric("Latitude", f"{selected_asset['latitude']:.5f}")
                profile_cols[2].metric("Longitude", f"{selected_asset['longitude']:.5f}")
                profile_cols[3].metric("OSM object", f"{selected_asset['osm_type']} / {selected_asset['osm_id']}")
                st.caption(f"Source: {selected_asset['source']} · Map record last edited: {selected_asset['source_updated_at'] or 'Not supplied'} · First seen by RED EYE: {selected_asset['first_seen_at']} · Last checked: {selected_asset['last_seen_at']}")
                st.link_button("Open original OpenStreetMap record", selected_asset["source_url"])
                st.markdown("**Source tags / raw mapped attributes**")
                st.json(selected_asset["tags"], expanded=False)
            asset_fig = go.Figure(go.Scattergeo(
                lon=[a["longitude"] for a in visible_assets],
                lat=[a["latitude"] for a in visible_assets],
                text=[a["name"] for a in visible_assets],
                customdata=[a["asset_type"] for a in visible_assets],
                mode="markers",
                marker=dict(size=8, color="#df554e", opacity=.82, line=dict(width=.6, color="#f0c0bc")),
                hovertemplate="<b>%{text}</b><br>%{customdata}<br>%{lat:.4f}, %{lon:.4f}<extra></extra>",
                name="Mapped oil assets",
            ))
            asset_fig.update_layout(
                height=390, margin=dict(l=0, r=0, t=8, b=0),
                paper_bgcolor="#11161d", plot_bgcolor="#11161d",
                font=dict(color="#a9b5c0", size=11),
                geo=dict(
                    projection=dict(type="equirectangular"), fitbounds="locations",
                    showland=True, landcolor="#27323b", showocean=True, oceancolor="#0b1721",
                    showcoastlines=True, coastlinecolor="#61717d",
                    showcountries=True, countrycolor="#3d4a55", bgcolor="#11161d",
                ),
            )
            st.plotly_chart(asset_fig, use_container_width=True, alt="Mapped oil-sector assets discovered from OpenStreetMap")
        else:
            st.info("No saved assets match this filter.")
    else:
        st.info("No oil-sector asset records have been discovered yet. Search a port, industrial area or city above to begin building the asset catalogue.")
    st.caption("Coverage is limited to what OpenStreetMap contributors have mapped. A missing record does not mean an asset does not exist. Names, capacities, ownership and operating status are not inferred when the source does not provide them.")
    session = get_active_session()
    sid = session["id"] if session else None
    if not sid:
        st.info("Live inventory figures remain blank until GO LIVE.")
    else:
        stock_rows = observations("US_CRUDE_STOCKS", 120, session_id=sid)
        production_rows = observations("US_CRUDE_PRODUCTION", 120, session_id=sid)
        if stock_rows:
            sdf = pd.DataFrame(stock_rows)
            sdf["week"] = pd.to_datetime(sdf["observed_at"], errors="coerce")
            sdf = sdf.dropna(subset=["week"]).sort_values("week").drop_duplicates("week", keep="last")
            fig = go.Figure(go.Scatter(x=sdf["week"], y=sdf["value"], mode="lines", name="U.S. commercial crude stocks",
                line=dict(color="#70b9c8", width=2.2), fill="tozeroy", fillcolor="rgba(112,185,200,.08)",
                hovertemplate="%{x|%d %b %Y}<br>%{y:,.0f} thousand barrels<extra></extra>"))
            fig.update_layout(height=330, margin=dict(l=8,r=8,t=12,b=8), paper_bgcolor="#11161d", plot_bgcolor="#11161d",
                font=dict(color="#a9b5c0"), xaxis=dict(gridcolor="#27313c",title=None),
                yaxis=dict(gridcolor="#27313c",title="Thousand barrels"))
            st.markdown("**U.S. commercial crude stocks (excluding SPR)**")
            st.plotly_chart(fig,use_container_width=True)
            latest_stock = sdf.iloc[-1]
            st.caption(f"EIA WCESTUS1 · {latest_stock['week'].date()} · {latest_stock['value']:,.0f} thousand barrels · weekly series")
        else:
            st.caption("No EIA weekly stock observations returned in this session")
        if production_rows:
            pdf = pd.DataFrame(production_rows)
            pdf["week"] = pd.to_datetime(pdf["observed_at"], errors="coerce")
            pdf = pdf.dropna(subset=["week"]).sort_values("week").drop_duplicates("week", keep="last")
            if not pdf.empty:
                last = pdf.iloc[-1]
                st.metric("U.S. field production", f"{last['value']:,.0f} thousand barrels/day")
                st.caption(f"EIA WCRFPUS2 · week {last['week'].date()} · weekly estimate")
    st.markdown("#### U.S. crude trade & refinery activity")
    if sid:
        flow_specs = [
            ("US_CRUDE_IMPORTS","Crude imports","kb/d"),
            ("US_CRUDE_EXPORTS","Crude exports","kb/d"),
            ("US_REFINERY_CRUDE_INPUT","Refinery crude input","kb/d"),
            ("US_REFINERY_UTILIZATION","Refinery utilization","%"),
        ]
        flow_cols = st.columns(4)
        for col, (metric,label,unit) in zip(flow_cols,flow_specs):
            records = observations(metric,1,session_id=sid)
            value = records[0]["value"] if records else None
            col.metric(label, f"{value:,.1f} {unit}" if value is not None else "—")
            if records:
                col.caption(f"EIA · week {records[0]['observed_at']}")
    else:
        st.caption("U.S. crude trade and refinery indicators remain blank until GO LIVE.")
    st.markdown("---")
    st.markdown("**Important scope distinction**")
    st.info("These are U.S. national inventory and production series. They are not measurements of individual tanks, terminals or global storage. Facility discovery and tank-level estimation are not enabled yet.")
    st.markdown("The asset layer will resolve individual tanks, terminals, ports, refineries, pipelines and operators. Satellite-derived fill estimates will be labelled as estimates and include observation date, method and uncertainty.")

with tabs[4]:
    st.markdown("#### Evidence & source health")
    session = get_active_session()
    sid = session["id"] if session else None
    if sid:
        runs = [r for r in provider_runs(200) if r["session_id"] == sid]
        if runs:
            df = pd.DataFrame([{"Cycle":r["cycle_number"],"Provider":r["provider"],"Status":r["status"],"Started":r["started_at"],"Finished":r["finished_at"],"Result detail":r["detail"]} for r in runs])
            st.dataframe(df,hide_index=True,use_container_width=True)
        else:
            st.caption("No provider responses recorded yet")
    else:
        st.caption("Source checks are only performed during a live session")
    st.markdown("#### Provider coverage")
    rows=[]
    for name,ready in configured.items():
        state = "Credential detected" if ready else "Credential missing"
        if name in ("EIA","FRED","NASA FIRMS","Alpha Vantage","AISstream") and ready:
            status = "Available to live collector"
        elif name in ("OpenWeather","Planet","OPIE","OpenAI") and ready:
            status = "Available on demand"
        else:
            status = "Detected; adapter not enabled" if ready else "Not configured"
        rows.append({"Provider":name,"Credential":state,"Integration status":status})
    st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    st.caption("A detected credential is not proof of successful authentication. A successful provider check is recorded only after a real request succeeds.")

with tabs[5]:
    latest_session = get_latest_session()
    st.markdown("#### Stored observations")
    st.caption("Historical records are retained separately from the live workspace. Values below are actual provider returns, with source and observation date.")
    history = observations(limit=1000)
    if history:
        hist = pd.DataFrame(history)
        hist = hist[["metric","value","unit","provider","observed_at","retrieved_at","cycle_number"]]
        hist.columns = ["Metric","Value","Unit","Source","Observed at","Retrieved at","Cycle"]
        st.dataframe(hist,hide_index=True,use_container_width=True)
        csv_data = hist.to_csv(index=False).encode("utf-8")
        st.download_button("Export observations CSV",csv_data,"red-eye-observations.csv","text/csv")
    else:
        st.caption("No stored observations yet")
    vessel_history = vessel_positions(limit=1000)
    if vessel_history:
        st.markdown("#### Historical vessel observations")
        vh = pd.DataFrame(vessel_history)[["ship_name","mmsi","ship_type","latitude","longitude","sog","cog","destination","observed_at","retrieved_at"]]
        vh.columns = ["Vessel","MMSI","AIS type","Latitude","Longitude","Speed kn","Course °","Destination","Observed at","Retrieved at"]
        st.dataframe(vh,hide_index=True,use_container_width=True)
        st.download_button("Export vessel history CSV",vh.to_csv(index=False).encode("utf-8"),"red-eye-vessel-history.csv","text/csv")
    if latest_session:
        st.markdown("#### Last collection session")
        st.json({k:latest_session.get(k) for k in ("started_at","ends_at","status","completed_cycles","last_cycle_at")})


with tabs[6]:
    st.markdown("#### Entity network")
    st.caption("A connected intelligence graph. Only relationships supported by an imported source or explicitly entered by an analyst are shown. Opening this workspace never calls external providers.")
    if st.button("INDEX STORED ASSETS, VESSELS & OBSERVATIONS", type="primary", key="intel_sync"):
        with st.spinner("Indexing records already stored in RED EYE…"):
            indexed = intelligence.sync_existing_records()
        st.success(f"Indexed {indexed['assets_indexed']} mapped assets, {indexed['vessel_records_indexed']} vessel records and {indexed['observations_indexed']} observations.")
    entities = intelligence.list_entities(limit=2000)
    if not entities:
        st.info("The intelligence index is empty. Search and save assets in the Assets section, collect AIS observations with GO LIVE, then index the stored records here.")
    else:
        entity_types = ["All"] + sorted({e["entity_type"] for e in entities})
        f1, f2 = st.columns([1, 1.4])
        with f1:
            entity_type_filter = st.selectbox("Entity class", entity_types, key="intel_type_filter")
        with f2:
            entity_query = st.text_input("Find an entity", placeholder="Name, MMSI or source ID", key="intel_entity_query")
        filtered_entities = intelligence.list_entities(entity_type=entity_type_filter, query=entity_query, limit=1000)
        st.caption(f"{len(filtered_entities):,} matching entities · {len(intelligence.list_relationships(limit=5000)):,} recorded relationships")
        if filtered_entities:
            entity_labels = {e["entity_id"]: f"{e['name']} · {e['entity_type']} · {e['entity_id']}" for e in filtered_entities}
            selected_entity_id = st.selectbox("Inspect entity", list(entity_labels), format_func=lambda x: entity_labels[x], key="intel_selected_entity")
            selected_entity = intelligence.get_entity(selected_entity_id)
            if selected_entity:
                pcols = st.columns(4)
                pcols[0].metric("Entity type", selected_entity["entity_type"])
                pcols[1].metric("Status", selected_entity["status"])
                pcols[2].metric("Country", selected_entity.get("country") or "Not reported")
                pcols[3].metric("Coordinates", f"{selected_entity['latitude']:.4f}, {selected_entity['longitude']:.4f}" if selected_entity.get("latitude") is not None and selected_entity.get("longitude") is not None else "Not reported")
                st.caption(f"Entity ID: {selected_entity['entity_id']} · Source: {selected_entity['source']} · Last indexed: {selected_entity['last_seen_at']}")
                brief=intelligence.entity_brief(selected_entity_id)
                with st.expander("AUTOMATED EVIDENCE BRIEF · RECORDED FACTS & GAPS",expanded=True):
                    bc=st.columns(4)
                    bc[0].metric("Evidence records",brief["evidence_count"])
                    bc[1].metric("Distinct sources",brief["source_count"])
                    bc[2].metric("Recorded links",brief["relationship_count"])
                    bc[3].metric("Evidence coverage",brief["evidence_coverage"].upper())
                    st.caption("Sources: "+(", ".join(brief["sources"]) if brief["sources"] else "None recorded"))
                    if brief["gaps"]:
                        st.markdown("**Information gaps**")
                        for gap in brief["gaps"]:
                            st.markdown("- "+gap)
                    else:
                        st.caption("No gaps detected by the current basic completeness checks.")
                    st.caption(brief["disclaimer"])
                if selected_entity.get("source_url"):
                    st.link_button("OPEN SOURCE RECORD", selected_entity["source_url"])
                watched_ids={item["entity_id"] for item in intelligence.list_watchlist()}
                if selected_entity_id in watched_ids:
                    if st.button("REMOVE FROM WATCHLIST",key="unwatch_selected_entity"):
                        intelligence.unwatch_entity(selected_entity_id)
                        st.rerun()
                else:
                    with st.form("watch_selected_entity_form"):
                        watch_priority=st.selectbox("Watch priority",["normal","high","critical","low"])
                        watch_note=st.text_input("Watch reason")
                        watch_submit=st.form_submit_button("ADD TO WATCHLIST")
                    if watch_submit:
                        intelligence.watch_entity(selected_entity_id,watch_priority,watch_note)
                        st.success("Entity added to the watchlist.")
                        st.rerun()
                if selected_entity.get("latitude") is not None and selected_entity.get("longitude") is not None and configured.get("OpenWeather"):
                    if st.button("FETCH OPERATIONAL WEATHER AT THIS ENTITY",key="fetch_entity_weather"):
                        try:
                            weather=research.operational_weather(selected_entity["latitude"],selected_entity["longitude"],
                                core.secret("OPENWEATHER_API_KEY",APP_SECRETS))
                            st.session_state["red_eye_weather_"+selected_entity_id]=weather
                        except Exception as exc:
                            st.error(str(exc))
                    weather=st.session_state.get("red_eye_weather_"+selected_entity_id)
                    if weather:
                        st.markdown("**Local weather context · OpenWeather**")
                        wc=st.columns(4)
                        wc[0].metric("Temperature",f"{weather['temperature_c']} °C" if weather.get("temperature_c") is not None else "—")
                        wc[1].metric("Wind",f"{weather['wind_speed_mps']} m/s" if weather.get("wind_speed_mps") is not None else "—")
                        wc[2].metric("Humidity",f"{weather['humidity_pct']}%" if weather.get("humidity_pct") is not None else "—")
                        wc[3].metric("Conditions",weather.get("conditions") or "—")
                        st.caption(f"{weather['location']} · {weather.get('country') or ''} · OpenWeather current conditions · observation epoch {weather.get('observed_at')}")
                st.markdown("**Attributes / source fields**")
                st.json(selected_entity.get("attributes") or {}, expanded=False)
                rels = intelligence.list_relationships(selected_entity_id, limit=250)
                if rels:
                    related_ids = {selected_entity_id}
                    for rel in rels:
                        related_ids.add(rel["from_entity_id"])
                        related_ids.add(rel["to_entity_id"])
                    graph_nodes = [intelligence.get_entity(eid) for eid in related_ids]
                    graph_nodes = [node for node in graph_nodes if node]
                    count = len(graph_nodes)
                    positions = {node["entity_id"]: (float(__import__("math").cos(2*__import__("math").pi*i/max(count,1))), float(__import__("math").sin(2*__import__("math").pi*i/max(count,1)))) for i,node in enumerate(graph_nodes)}
                    gx, gy, gt = [], [], []
                    for rel in rels:
                        x0,y0=positions[rel["from_entity_id"]]; x1,y1=positions[rel["to_entity_id"]]
                        gx.extend([x0,x1,None]); gy.extend([y0,y1,None])
                        gt.append(f"{rel['relationship_type']} · {rel['relationship_status']}")
                    fig_graph = go.Figure()
                    fig_graph.add_trace(go.Scatter(x=gx,y=gy,mode="lines",line=dict(width=1.3,color="#657483"),hoverinfo="none",name="Relationships"))
                    fig_graph.add_trace(go.Scatter(
                        x=[positions[n["entity_id"]][0] for n in graph_nodes],
                        y=[positions[n["entity_id"]][1] for n in graph_nodes],
                        mode="markers+text",text=[n["name"][:30] for n in graph_nodes],textposition="bottom center",
                        marker=dict(size=[22 if n["entity_id"]==selected_entity_id else 15 for n in graph_nodes],
                                    color=["#d94b48" if n["entity_id"]==selected_entity_id else "#79b9c5" for n in graph_nodes],
                                    line=dict(width=1,color="#dce4ea")),
                        customdata=[[n["entity_type"],n["entity_id"]] for n in graph_nodes],
                        hovertemplate="<b>%{text}</b><br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>",name="Entities"))
                    fig_graph.update_layout(height=470,showlegend=False,margin=dict(l=10,r=10,t=20,b=55),
                        paper_bgcolor="#0e141b",plot_bgcolor="#0e141b",font=dict(color="#cbd4dc",size=10),
                        xaxis=dict(visible=False,range=[-1.35,1.35]),yaxis=dict(visible=False,range=[-1.35,1.35],scaleanchor="x"))
                    st.plotly_chart(fig_graph,use_container_width=True)
                    st.dataframe(pd.DataFrame([{"From":r["from_entity_id"],"Relationship":r["relationship_type"],"To":r["to_entity_id"],"Status":r["relationship_status"],"Confidence":r["confidence"],"Source":r["source"],"Evidence URL":r["source_url"]} for r in rels]),hide_index=True,use_container_width=True)
                else:
                    st.info("No verified or analyst-recorded links exist for this entity yet. Add a relationship below; RED EYE will not guess ownership, cargo, destination or operator links.")
                ev = intelligence.list_evidence(selected_entity_id, limit=100)
                st.markdown("**Entity evidence**")
                if ev:
                    st.dataframe(pd.DataFrame([{"Evidence":e["title"],"Type":e["evidence_type"],"Source":e["source"],"Observed":e["observed_at"],"Retrieved":e["retrieved_at"],"Confidence":e["confidence"],"URL":e["source_url"]} for e in ev]),hide_index=True,use_container_width=True)
                else:
                    st.caption("No entity-specific evidence has been attached.")
                openai_key=core.secret("OPENAI_API_KEY",APP_SECRETS)
                openai_model=core.secret("OPENAI_MODEL",APP_SECRETS) or "gpt-6.2-astra"
                if openai_key:
                    if st.button("GENERATE AI INTELLIGENCE ASSESSMENT",key="ai_entity_"+selected_entity_id):
                        try:
                            dossier=intelligence.entity_dossier(selected_entity_id)
                            compact={
                                "entity":dossier["entity"],
                                "relationships":dossier["relationships"][:60],
                                "related_entities":[{"entity_id":e["entity_id"],"name":e["name"],"entity_type":e["entity_type"],"status":e["status"],"source":e["source"]} for e in dossier["related_entities"][:40]],
                                "evidence":[{k:e.get(k) for k in ("evidence_id","evidence_type","title","detail","source","source_url","observed_at","retrieved_at","confidence")} for e in dossier["evidence"][:80]],
                                "evidence_brief":dossier["evidence_brief"],
                            }
                            with st.spinner("Analyzing only the recorded entity evidence…"):
                                ai_result=research.openai_intelligence_assessment(json.dumps(compact,ensure_ascii=False,default=str)[:28000],
                                    openai_key,model=openai_model)
                            saved=intelligence.save_assessment(content=ai_result["text"],model=ai_result["model"],
                                entity_id=selected_entity_id,response_id=ai_result.get("response_id"),
                                evidence_ids=[e["evidence_id"] for e in dossier["evidence"][:80]])
                            st.session_state["red_eye_latest_entity_assessment"]=saved["assessment_id"]
                        except Exception as exc:
                            st.error(str(exc))
                else:
                    st.caption("Optional AI assessment is not configured. Add OPENAI_API_KEY to Streamlit secrets; no model request is made without pressing the assessment button.")
                prior_assessments=intelligence.list_assessments(entity_id=selected_entity_id,limit=10)
                if prior_assessments:
                    with st.expander("SAVED AI ASSESSMENTS",expanded=True):
                        for assessment in prior_assessments:
                            st.caption(f"{assessment['created_at']} · {assessment['model']} · {len(assessment['evidence_ids'])} evidence references")
                            st.markdown(assessment["content"])
                            st.divider()
        st.markdown("---")
        st.markdown("#### Record a relationship")
        if len(entities) >= 2:
            entity_labels_all = {e["entity_id"]: f"{e['name']} · {e['entity_type']}" for e in entities}
            with st.form("intel_relationship_form"):
                left = st.selectbox("From entity", list(entity_labels_all), format_func=lambda x:entity_labels_all[x])
                right = st.selectbox("To entity", list(entity_labels_all), index=1, format_func=lambda x:entity_labels_all[x])
                rel_type = st.selectbox("Relationship", ["operates","owns","located_at","supplies","receives_from","transports_to","connected_by_pipeline","observed_near","associated_with","other"])
                rel_status = st.selectbox("Evidence status", ["analyst_confirmed","observed","inferred","disputed"])
                rel_confidence = st.slider("Confidence",0.0,1.0,0.5,0.05)
                rel_description = st.text_area("What supports this relationship?", placeholder="Describe the evidence. Do not enter an assumption as a fact.")
                rel_source = st.text_input("Source / attribution", value="Analyst entry")
                rel_url = st.text_input("Evidence URL (optional)")
                submitted = st.form_submit_button("SAVE RELATIONSHIP")
            if submitted:
                try:
                    intelligence.create_relationship(left,right,rel_type,relationship_status=rel_status,
                        confidence=rel_confidence,description=rel_description,source=rel_source,source_url=rel_url or None)
                    st.success("Relationship saved with its evidence status and attribution.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
        else:
            st.caption("At least two indexed entities are required to create a relationship.")

with tabs[7]:
    st.markdown("#### Investigations")
    st.caption("Create a case workspace, define its objective and attach the entities relevant to the inquiry.")
    with st.form("new_investigation_form"):
        case_title = st.text_input("Investigation title", placeholder="e.g. Ras Tanura export terminal review")
        case_objective = st.text_area("Objective / question", placeholder="What are you trying to establish?")
        make_case = st.form_submit_button("CREATE INVESTIGATION", type="primary")
    if make_case:
        try:
            intelligence.create_investigation(case_title,case_objective)
            st.success("Investigation created.")
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
    cases = intelligence.list_investigations()
    entities = intelligence.list_entities(limit=2000)
    if cases:
        case_labels = {c["investigation_id"]:c["title"] for c in cases}
        chosen_case_id = st.selectbox("Open investigation",list(case_labels),format_func=lambda x:case_labels[x],key="open_case")
        case = intelligence.get_investigation(chosen_case_id)
        if case:
            st.markdown(f"**{case['title']}**")
            st.caption(f"Status: {case['status']} · Created: {case['created_at']} · Updated: {case['updated_at']}")
            st.write(case.get("objective") or "No objective recorded.")
            if entities:
                labels={e["entity_id"]:f"{e['name']} · {e['entity_type']}" for e in entities}
                with st.form("attach_case_entity_form"):
                    entity_to_attach=st.selectbox("Attach entity",list(labels),format_func=lambda x:labels[x])
                    analyst_note=st.text_input("Analyst note")
                    attach=st.form_submit_button("ADD TO INVESTIGATION")
                if attach:
                    try:
                        intelligence.attach_entity(chosen_case_id,entity_to_attach,analyst_note)
                        st.success("Entity attached.")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))
            case_entities=intelligence.investigation_entities(chosen_case_id)
            st.markdown("**Entities in this investigation**")
            if case_entities:
                st.dataframe(pd.DataFrame([{"Entity":e["name"],"Type":e["entity_type"],"Added":e["added_at"],"Note":e["note"]} for e in case_entities]),hide_index=True,use_container_width=True)
            else:
                st.caption("No entities attached yet.")
            openai_case_key=core.secret("OPENAI_API_KEY",APP_SECRETS)
            openai_case_model=core.secret("OPENAI_MODEL",APP_SECRETS) or "gpt-6.2-astra"
            if openai_case_key and case_entities:
                if st.button("GENERATE AI CASE ASSESSMENT",key="ai_case_"+chosen_case_id):
                    try:
                        case_evidence=[]
                        case_relationships=[]
                        for item in case_entities[:20]:
                            dossier=intelligence.entity_dossier(item["entity_id"])
                            case_evidence.extend(dossier["evidence"][:20])
                            case_relationships.extend(dossier["relationships"][:40])
                        unique_evidence={e["evidence_id"]:e for e in case_evidence}
                        pack={"investigation":case,
                            "entities":[{"entity_id":e["entity_id"],"name":e["name"],"entity_type":e["entity_type"],
                                "status":e["status"],"source":e["source"],"note":e.get("note")} for e in case_entities[:20]],
                            "relationships":case_relationships[:100],
                            "evidence":[{k:e.get(k) for k in ("evidence_id","evidence_type","title","detail","source","source_url","observed_at","retrieved_at","confidence")} for e in list(unique_evidence.values())[:120]]}
                        with st.spinner("Analyzing the investigation's recorded evidence…"):
                            ai_case=research.openai_intelligence_assessment(json.dumps(pack,ensure_ascii=False,default=str)[:28000],
                                openai_case_key,model=openai_case_model)
                        intelligence.save_assessment(content=ai_case["text"],model=ai_case["model"],
                            investigation_id=chosen_case_id,response_id=ai_case.get("response_id"),
                            evidence_ids=list(unique_evidence)[:120])
                        st.success("AI case assessment saved.")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))
            elif not openai_case_key:
                st.caption("Optional AI case assessment requires OPENAI_API_KEY. No model request runs automatically.")
            saved_case_assessments=intelligence.list_assessments(investigation_id=chosen_case_id,limit=10)
            if saved_case_assessments:
                with st.expander("SAVED AI CASE ASSESSMENTS"):
                    for assessment in saved_case_assessments:
                        st.caption(f"{assessment['created_at']} · {assessment['model']} · {len(assessment['evidence_ids'])} evidence references")
                        st.markdown(assessment["content"])
                        st.divider()
    else:
        st.info("No investigations have been created.")

with tabs[8]:
    st.markdown("#### Open-source research")
    st.caption("On-demand public research. Searches run only when you submit them; results are attributed to the source and do not automatically become verified facts.")
    st.markdown("##### Global news search · GDELT")
    with st.form("gdelt_research_form"):
        news_query=st.text_input("Search phrase",placeholder='e.g. "Saudi Aramco" refinery OR export')
        news_window=st.selectbox("Coverage window",["1d","7d","30d","90d"],index=2)
        news_go=st.form_submit_button("SEARCH GLOBAL NEWS",type="primary")
    if news_go:
        try:
            with st.spinner("Searching GDELT's monitored news coverage…"):
                st.session_state["red_eye_gdelt_results"]=research.search_global_news(news_query,timespan=news_window)
        except Exception as exc:
            st.error(str(exc))
    news_data=st.session_state.get("red_eye_gdelt_results")
    if news_data:
        st.caption(f"{news_data['count']} articles · {news_data['query']} · {news_data['timespan']} · Retrieved {news_data['retrieved_at']} · GDELT DOC 2.0")
        if news_data["articles"]:
            st.dataframe(pd.DataFrame([{"Headline":a["title"],"Publisher":a["domain"],"Published":a["published_at"],"Country":a["source_country"],"URL":a["url"]} for a in news_data["articles"]]),hide_index=True,use_container_width=True)
            if entities:
                labels={e["entity_id"]:f"{e['name']} · {e['entity_type']}" for e in entities}
                article_idx=st.selectbox("Select article to attach as evidence",range(len(news_data["articles"])),format_func=lambda i:news_data["articles"][i]["title"][:100])
                evidence_entity=st.selectbox("Attach article to entity",list(labels),format_func=lambda x:labels[x],key="gdelt_entity")
                article=news_data["articles"][article_idx]
                if st.button("SAVE ARTICLE AS ENTITY EVIDENCE"):
                    intelligence.add_evidence(entity_id=evidence_entity,evidence_type="news_article",title=article["title"],
                        detail=f"Publisher: {article.get('domain')} · Published: {article.get('published_at')}",
                        source="GDELT DOC 2.0",source_url=article["url"],observed_at=article.get("published_at"),confidence=None)
                    st.success("Article saved as attributed evidence. Its claims are not automatically treated as verified.")
        else:
            st.info("GDELT returned no matching articles for this query and period.")
        st.caption("GDELT monitors online news coverage; coverage volume is not proof of an event and may reflect duplication, reporting bias or syndication. Source: https://www.gdeltproject.org/")
    st.markdown("---")
    st.markdown("##### Country economic context · World Bank")
    with st.form("world_bank_form"):
        wb_code=st.text_input("Country code (ISO alpha-2 or alpha-3)",placeholder="SAU, USA, BGD")
        wb_go=st.form_submit_button("FETCH COUNTRY INDICATORS")
    if wb_go:
        try:
            with st.spinner("Retrieving latest available World Bank observations…"):
                st.session_state["red_eye_wb_results"]=research.world_bank_country_indicators(wb_code)
        except Exception as exc:
            st.error(str(exc))
    wb_data=st.session_state.get("red_eye_wb_results")
    if wb_data:
        st.caption(f"{wb_data['country']} · Retrieved {wb_data['retrieved_at']} · World Bank Indicators API v2")
        if wb_data["results"]:
            st.dataframe(pd.DataFrame([{"Indicator":r["indicator_name"],"Value":r["value"],"Unit":r["unit"],"Year":r["year"],"Source":r["source"],"URL":r["source_url"]} for r in wb_data["results"]]),hide_index=True,use_container_width=True)
        else:
            st.info("No observations returned for this country and indicator set.")


    st.markdown("---")
    st.markdown("##### Satellite imagery catalogue · Planet")
    st.caption("Search Planet scenes intersecting a selected entity's coordinates. This uses the documented Data API catalog search and thumbnail preview only; it does not activate assets, place orders or download full-resolution imagery.")
    planet_key=core.secret("PLANET_API_KEY",APP_SECRETS) or core.secret("PL_API_KEY",APP_SECRETS)
    planet_entities=[e for e in intelligence.list_entities(limit=2000)
        if e.get("latitude") is not None and e.get("longitude") is not None]
    if not planet_key:
        st.warning("Planet API key not detected. Add PLANET_API_KEY to Streamlit secrets to enable catalog search.")
    elif not planet_entities:
        st.info("Index or discover a geolocated asset first, then search imagery over its coordinates.")
    else:
        planet_labels={e["entity_id"]:f"{e['name']} · {e['entity_type']}" for e in planet_entities}
        with st.form("planet_catalog_search_form"):
            planet_entity_id=st.selectbox("Area of interest entity",list(planet_labels),format_func=lambda x:planet_labels[x])
            planet_type=st.selectbox("Planet item type",["PSScene","SkySatScene","SkySatCollect","TanagerMethane","TanagerScene","PelicanScene"])
            default_range=(date.today()-timedelta(days=30),date.today())
            planet_dates=st.date_input("Acquisition date range",value=default_range,max_value=date.today())
            max_cloud=st.slider("Maximum cloud cover",0,100,60,5)
            planet_search_go=st.form_submit_button("SEARCH PLANET CATALOG",type="primary")
        if planet_search_go:
            try:
                selected_aoi=next(e for e in planet_entities if e["entity_id"]==planet_entity_id)
                if not isinstance(planet_dates,(tuple,list)) or len(planet_dates)!=2:
                    raise ValueError("Choose both a start and end date.")
                with st.spinner("Searching Planet's imagery catalog…"):
                    st.session_state["red_eye_planet_results"]=planet.planet_catalog_search(
                        selected_aoi["latitude"],selected_aoi["longitude"],planet_key,
                        start_date=planet_dates[0].isoformat(),end_date=planet_dates[1].isoformat(),
                        item_type=planet_type,cloud_cover_max=max_cloud/100,limit=50)
                st.session_state["red_eye_planet_entity"]=planet_entity_id
                st.session_state["red_eye_planet_preview"]=None
                st.session_state["red_eye_planet_preview_scene"]=None
            except Exception as exc:
                st.error(str(exc))
        planet_results=st.session_state.get("red_eye_planet_results")
        if planet_results:
            st.caption(f"{planet_results['count']} catalog scenes · {planet_results['query']['item_type']} · {planet_results['query']['start_date']} to {planet_results['query']['end_date']} · Planet Data API")
            if planet_results["features"]:
                st.dataframe(pd.DataFrame([{"Scene ID":s["id"],"Item type":s["item_type"],"Acquired":s["acquired"],
                    "Cloud cover":s["cloud_cover"],"Quality":s["quality_category"],"GSD m":s["gsd"],
                    "Satellite":s["satellite_id"],"Permissions":", ".join(s["permissions"] if isinstance(s["permissions"],list) else [])}
                    for s in planet_results["features"]]),hide_index=True,use_container_width=True)
                scene_idx=st.selectbox("Inspect Planet scene",range(len(planet_results["features"])),
                    format_func=lambda i:f"{planet_results['features'][i]['id']} · {planet_results['features'][i]['acquired']}",
                    key="planet_scene_select")
                scene=planet_results["features"][scene_idx]
                if scene.get("item_url"):
                    st.link_button("OPEN PLANET ITEM METADATA",scene["item_url"])
                st.markdown("**Scene metadata & access**")
                st.json({"item_id":scene["id"],"item_type":scene["item_type"],"acquired":scene["acquired"],
                    "published":scene["published"],"cloud_cover":scene["cloud_cover"],"quality_category":scene["quality_category"],
                    "gsd":scene["gsd"],"satellite_id":scene["satellite_id"],"permissions":scene["permissions"],
                    "published_assets":list(scene["assets"].keys()) if isinstance(scene["assets"],dict) else scene["assets"]},expanded=False)
                if scene.get("thumbnail_url") and st.button("FETCH SCENE THUMBNAIL PREVIEW",key="planet_preview"):
                    try:
                        st.session_state["red_eye_planet_preview"]=planet.planet_fetch_preview(scene["thumbnail_url"],planet_key)
                        st.session_state["red_eye_planet_preview_scene"]=scene["id"]
                    except Exception as exc:
                        st.error(str(exc))
                if st.session_state.get("red_eye_planet_preview") and st.session_state.get("red_eye_planet_preview_scene")==scene["id"]:
                    st.image(st.session_state["red_eye_planet_preview"],caption=f"Planet preview · {scene['id']}",use_container_width=True)
                if st.button("SAVE SCENE AS ENTITY EVIDENCE",key="planet_save_evidence"):
                    target_id=st.session_state.get("red_eye_planet_entity")
                    intelligence.add_evidence(entity_id=target_id,evidence_type="satellite_scene_catalog_record",
                        title=f"Planet scene {scene['id']}",
                        detail=f"Item type: {scene['item_type']}; acquired: {scene['acquired']}; cloud cover: {scene['cloud_cover']}; GSD: {scene['gsd']}; published asset availability and permissions are recorded in the catalog result.",
                        source="Planet Data API",source_url=scene.get("item_url"),observed_at=scene.get("acquired"),
                        metadata={"item_id":scene["id"],"item_type":scene["item_type"],"cloud_cover":scene["cloud_cover"],
                                  "quality_category":scene["quality_category"],"permissions":scene["permissions"],
                                  "assets":scene["assets"]})
                    st.success("Scene catalog record saved as evidence. This does not mean the image was downloaded or the asset activated.")
            else:
                st.info("No Planet catalog scenes matched this location, item type and date range.")
            if planet_results.get("next_page"):
                st.caption("Additional catalog pages are available from Planet; this interface currently shows the first bounded page.")
    st.markdown("---")
    st.markdown("##### Corporate identity & reported group structure · GLEIF")
    st.caption("Search the Global LEI Index for registered legal entities, then import the record and retrieve reported direct/ultimate accounting-consolidation parents and direct children. These records are not a complete ownership or beneficial-owner database.")
    with st.form("gleif_company_search_form"):
        gleif_query=st.text_input("Company legal name",placeholder="e.g. Saudi Arabian Oil Company")
        gleif_search_go=st.form_submit_button("SEARCH GLOBAL LEI INDEX")
    if gleif_search_go:
        try:
            with st.spinner("Searching GLEIF legal entity records…"):
                st.session_state["red_eye_gleif_search"]=gleif.search_companies(gleif_query,limit=15)
        except Exception as exc:
            st.error(str(exc))
    gleif_results=st.session_state.get("red_eye_gleif_search")
    if gleif_results:
        st.caption(f"{gleif_results['count']} candidate records · {gleif_results.get('total') or 'Total not supplied'} matching records · Golden Copy {gleif_results.get('publish_date') or 'date not supplied'}")
        if gleif_results["records"]:
            st.dataframe(pd.DataFrame([{"Legal name":r["name"],"LEI":r["lei"],"Country":r["country"],
                "Entity status":r["entity_status"],"LEI status":r["registration_status"],"Last update":r["last_update_date"]}
                for r in gleif_results["records"]]),hide_index=True,use_container_width=True)
            gleif_idx=st.selectbox("Select legal entity",range(len(gleif_results["records"])),
                format_func=lambda i:f"{gleif_results['records'][i]['name']} · {gleif_results['records'][i]['country']} · {gleif_results['records'][i]['lei']}",
                key="gleif_candidate")
            company=gleif_results["records"][gleif_idx]
            st.json({"LEI":company["lei"],"legal_name":company["name"],"country":company["country"],
                "legal_address":company["legal_address"],"headquarters_address":company["headquarters_address"],
                "entity_status":company["entity_status"],"registration_status":company["registration_status"],
                "last_update_date":company["last_update_date"]},expanded=False)
            company_entity_id="company:lei:"+company["lei"]
            if st.button("IMPORT COMPANY INTO RED EYE",key="gleif_import_company"):
                intelligence.upsert_entity(company_entity_id,"company",company["name"],country=company["country"],
                    status=company["registration_status"] or company["entity_status"] or "unverified",
                    attributes={"lei":company["lei"],"legal_address":company["legal_address"],
                        "headquarters_address":company["headquarters_address"],"entity_status":company["entity_status"],
                        "registration_status":company["registration_status"],"last_update_date":company["last_update_date"],
                        "legal_form":company["legal_form"]},
                    source="GLEIF Global LEI Index",source_url=company["source_url"],source_updated_at=company["last_update_date"])
                intelligence.add_evidence(evidence_id="gleif-entity:"+company["lei"],entity_id=company_entity_id,
                    evidence_type="legal_entity_registry_record",title=company["name"],
                    detail=f"LEI {company['lei']} · entity status {company['entity_status']} · registration status {company['registration_status']}.",
                    source="GLEIF Global LEI Index",source_url=company["source_url"],observed_at=company["last_update_date"],
                    metadata={"country":company["country"],"legal_address":company["legal_address"],
                              "headquarters_address":company["headquarters_address"]})
                st.success("Company entity and registry evidence imported.")
            if st.button("FETCH REPORTED CORPORATE STRUCTURE",key="gleif_fetch_ownership"):
                try:
                    intelligence.upsert_entity(company_entity_id,"company",company["name"],country=company["country"],
                        status=company["registration_status"] or company["entity_status"] or "unverified",
                        attributes={"lei":company["lei"],"legal_address":company["legal_address"],
                            "headquarters_address":company["headquarters_address"],"entity_status":company["entity_status"],
                            "registration_status":company["registration_status"],"last_update_date":company["last_update_date"]},
                        source="GLEIF Global LEI Index",source_url=company["source_url"],source_updated_at=company["last_update_date"])
                    with st.spinner("Retrieving GLEIF reported parent and child records…"):
                        structure=gleif.ownership_links(company["lei"])
                    for linked in structure["links"]:
                        if not linked.get("lei"): continue
                        linked_id="company:lei:"+linked["lei"]
                        intelligence.upsert_entity(linked_id,"company",linked["name"],country=linked["country"],
                            status=linked["registration_status"] or linked["entity_status"] or "unverified",
                            attributes={"lei":linked["lei"],"legal_address":linked["legal_address"],
                                "entity_status":linked["entity_status"],"registration_status":linked["registration_status"]},
                            source="GLEIF Global LEI Index",source_url=linked["source_url"],
                            source_updated_at=linked["last_update_date"])
                        intelligence.add_evidence(evidence_id="gleif-entity:"+linked["lei"],entity_id=linked_id,
                            evidence_type="legal_entity_registry_record",title=linked["name"],
                            detail=f"LEI {linked['lei']} · registry status {linked['registration_status']}.",
                            source="GLEIF Global LEI Index",source_url=linked["source_url"],
                            observed_at=linked["last_update_date"])
                        if linked["relationship_type"]=="direct-children":
                            from_id,to_id,rel_type=company_entity_id,linked_id,"reported_direct_accounting_parent_of"
                        elif linked["relationship_type"]=="ultimate-parent":
                            from_id,to_id,rel_type=linked_id,company_entity_id,"reported_ultimate_accounting_parent_of"
                        else:
                            from_id,to_id,rel_type=linked_id,company_entity_id,"reported_direct_accounting_parent_of"
                        intelligence.create_relationship(from_id,to_id,rel_type,relationship_status="observed",
                            confidence=1.0,description="GLEIF Level 2 reports an accounting-consolidation relationship. This does not establish equity percentage, beneficial ownership or control.",
                            source="GLEIF Global LEI Index",source_url=linked.get("relationship_url"))
                    st.session_state["red_eye_gleif_structure"]=structure
                    st.success(f"Imported {len(structure['links'])} reported parent/child links.")
                except Exception as exc:
                    st.error(str(exc))
            structure=st.session_state.get("red_eye_gleif_structure")
            if structure and structure.get("lei")==company["lei"]:
                if structure["links"]:
                    st.dataframe(pd.DataFrame([{"Relationship":r["relationship_type"],"Entity":r["name"],
                        "LEI":r["lei"],"Country":r["country"],"LEI status":r["registration_status"],
                        "Source":r["relationship_url"]} for r in structure["links"]]),hide_index=True,use_container_width=True)
                if structure["unavailable"]:
                    st.caption("Unavailable or unreported relationships: "+ "; ".join(f"{x['relationship']}: {x['reason']}" for x in structure["unavailable"]))
                st.caption("GLEIF Level 2 relationships describe reported accounting consolidation. A missing parent response does not prove that no ownership relationship exists.")
        else:
            st.info("No GLEIF records matched this company name. A missing LEI record does not mean the company does not exist.")
    st.markdown("---")
    st.markdown("##### OPIE Earth data connection")
    st.caption("OPIE's published quick-start documents an authentication ping. RED EYE can verify that connection, but the API reference's data operations are not sufficiently exposed in the public documentation parser to safely implement more routes.")
    opie_key=core.secret("OPIE_API_KEY",APP_SECRETS) or core.secret("OPIE_KEY",APP_SECRETS)
    if not opie_key:
        st.caption("OPIE API key not detected in Streamlit secrets.")
    elif st.button("VERIFY OPIE AUTHENTICATION",key="opie_auth_check"):
        try:
            with st.spinner("Checking OPIE API authentication…"):
                opie_result=research.opie_auth_check(opie_key)
            st.session_state["red_eye_opie_auth"]=opie_result
            st.success("OPIE authentication endpoint responded successfully.")
        except Exception as exc:
            st.error(str(exc))
    opie_status=st.session_state.get("red_eye_opie_auth")
    if opie_status:
        st.json({"authenticated":opie_status["authenticated"],"source":opie_status["source"],
                 "endpoint":opie_status["endpoint"],"response":opie_status["response"]},expanded=False)
with tabs[9]:
    st.markdown("#### Alerts & watchlist")
    st.caption("Evidence added to watched entities creates an informational alert. These are workflow notifications, not claims that an incident has been verified.")
    watchlist=intelligence.list_watchlist()
    if watchlist:
        st.dataframe(pd.DataFrame([{"Entity":w["name"],"Type":w["entity_type"],"Priority":w["priority"],"Status":w["entity_status"],"Reason":w["note"],"Added":w["added_at"]} for w in watchlist]),hide_index=True,use_container_width=True)
    else:
        st.info("Your watchlist is empty. Add entities from the Network workspace.")
    alert_filter=st.selectbox("Alert status",["open","acknowledged","resolved","All"],key="alert_filter")
    alerts=intelligence.list_alerts(alert_filter,limit=500)
    if alerts:
        st.dataframe(pd.DataFrame([{"Alert":a["title"],"Severity":a["severity"],"Status":a["status"],"Entity":a["entity_id"],"Source":a["source"],"Created":a["created_at"],"Evidence":a["source_url"]} for a in alerts]),hide_index=True,use_container_width=True)
        alert_labels={a["alert_id"]:f"{a['severity'].upper()} · {a['title']}" for a in alerts}
        chosen_alert=st.selectbox("Update alert",list(alert_labels),format_func=lambda x:alert_labels[x])
        chosen_status=st.selectbox("Set status",["acknowledged","resolved","open"],key="alert_new_status")
        if st.button("UPDATE ALERT STATUS"):
            intelligence.update_alert_status(chosen_alert,chosen_status)
            st.success("Alert status updated.")
            st.rerun()
        chosen=next(a for a in alerts if a["alert_id"]==chosen_alert)
        st.markdown("**Alert detail**")
        st.write(chosen.get("detail") or "No detail.")
        if chosen.get("source_url"):
            st.link_button("OPEN ALERT SOURCE",chosen["source_url"])
    else:
        st.caption("No alerts match this status filter.")

with tabs[10]:
    st.markdown("#### Investigation reports")
    st.caption("Generate an export from recorded case data, preserving source references and clearly stating limitations. This is a structured evidence report, not an AI-generated conclusion.")
    cases=intelligence.list_investigations()
    if cases:
        case_options={c["investigation_id"]:c["title"] for c in cases}
        report_case=st.selectbox("Select investigation",list(case_options),format_func=lambda x:case_options[x],key="report_case")
        report_text=intelligence.investigation_report(report_case)
        st.download_button("EXPORT INVESTIGATION REPORT · MARKDOWN",report_text.encode("utf-8"),
            file_name="red-eye-investigation-report.md",mime="text/markdown",use_container_width=True)
        st.text_area("Report preview",report_text,height=420)
    else:
        st.info("Create an investigation and attach entities before exporting a report.")
    st.markdown("#### Data exports")
    export_entities=intelligence.list_entities(limit=5000)
    export_relationships=intelligence.list_relationships(limit=5000)
    if export_entities:
        entity_export=pd.DataFrame([{"entity_id":e["entity_id"],"entity_type":e["entity_type"],"name":e["name"],
            "status":e["status"],"country":e["country"],"latitude":e["latitude"],"longitude":e["longitude"],
            "source":e["source"],"source_url":e["source_url"],"last_seen_at":e["last_seen_at"],
            "attributes":json.dumps(e["attributes"],ensure_ascii=False)} for e in export_entities])
        st.download_button("EXPORT ENTITY CATALOGUE · CSV",entity_export.to_csv(index=False).encode("utf-8"),
            file_name="red-eye-entities.csv",mime="text/csv")
    if export_relationships:
        rel_export=pd.DataFrame(export_relationships)
        st.download_button("EXPORT RELATIONSHIP GRAPH · CSV",rel_export.to_csv(index=False).encode("utf-8"),
            file_name="red-eye-relationships.csv",mime="text/csv")
    export_evidence=intelligence.list_evidence(limit=3000)
    if export_evidence:
        evidence_export=pd.DataFrame(export_evidence)
        st.download_button("EXPORT EVIDENCE REGISTER · CSV",evidence_export.to_csv(index=False).encode("utf-8"),
            file_name="red-eye-evidence.csv",mime="text/csv")
    export_alerts=intelligence.list_alerts(limit=2000)
    if export_alerts:
        st.download_button("EXPORT ALERT REGISTER · CSV",pd.DataFrame(export_alerts).to_csv(index=False).encode("utf-8"),
            file_name="red-eye-alerts.csv",mime="text/csv")

st.markdown("---")
st.markdown('<div class="small-note">RED EYE is an evidence-led intelligence workspace. Source timestamps and collection status are shown separately. A missing observation is not treated as zero, and a satellite thermal detection is not automatically classified as an oil-sector event.</div>', unsafe_allow_html=True)
