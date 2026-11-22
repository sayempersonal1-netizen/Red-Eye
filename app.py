from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from red_eye.assets import ASSET_TYPES, discover_assets, get_asset, list_assets, resolve_place_bbox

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

tabs = st.tabs(["01  Overview", "02  Markets", "03  Maritime", "04  Assets", "05  Evidence", "06  Archive"])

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
        status = "Available to collector" if name in ("EIA","FRED","NASA FIRMS","Alpha Vantage","AISstream") and ready else ("Detected; adapter not enabled" if ready else "Not configured")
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

st.markdown("---")
st.markdown('<div class="small-note">RED EYE is an evidence-led intelligence workspace. Source timestamps and collection status are shown separately. A missing observation is not treated as zero, and a satellite thermal detection is not automatically classified as an oil-sector event.</div>', unsafe_allow_html=True)
