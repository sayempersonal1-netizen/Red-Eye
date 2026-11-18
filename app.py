from datetime import date, timedelta
from io import BytesIO
import json

from PIL import Image

import pandas as pd
import numpy as np
import streamlit as st

from redeye_globe import build_globe_figure
from redeye_command import render_command_centre

import redeye_imagery as imagery
import redeye_storage as storage
import importlib
from concurrent.futures import ThreadPoolExecutor
from apscheduler.schedulers.background import BackgroundScheduler

# Streamlit Cloud can hot-pull app.py while retaining an already-imported helper module.
# Reload storage from the checked-out repository so newly added storage APIs are available.
storage = importlib.reload(storage)
import redeye_secrets as secrets_manager
import redeye_opie
import redeye_sentinelhub as sentinelhub


@st.cache_resource
def global_collection_executor():
    """Keep one lightweight background collector for the Streamlit process."""
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix="redeye-global")


def queue_global_collection(force=False):
    """Schedule provider I/O without blocking the dashboard render."""
    import redeye_global as global_engine
    future = st.session_state.get("global_collection_future")
    if future is None or future.done():
        future = global_collection_executor().submit(global_engine.run_global_cycle, force=force)
        st.session_state["global_collection_future"] = future
    return future


def _embedded_heartbeat():
    """Heartbeat for the app-hosted scheduler; it is not a separate container."""
    storage.update_worker_status("running", detail="Embedded Streamlit scheduler active; background jobs share the app database")


def _embedded_global_collection():
    import redeye_global as global_engine
    result = global_engine.run_global_cycle()
    promoted_ids = result.get("promoted_asset_ids") or []
    if promoted_ids:
        import redeye_worker
        result["new_target_collection"] = redeye_worker.run_cycle(asset_ids=promoted_ids)
        result["new_target_raster"] = redeye_worker.run_raster_cycle(asset_ids=promoted_ids)
    storage.update_worker_status("running", detail="Embedded scheduler active · global discovery cycle complete")
    return result


def _embedded_asset_collection():
    import redeye_worker
    return redeye_worker.run_cycle(
        lookback_days=int(__import__("os").getenv("REDEYE_MONITOR_LOOKBACK_DAYS", "30"))
    )


def _embedded_raster_collection():
    import redeye_worker
    return redeye_worker.run_raster_cycle()


@st.cache_resource
def start_embedded_scheduler():
    """Start one in-process scheduler for Streamlit deployments without a worker service."""
    import os
    enabled = str(os.getenv("REDEYE_EMBEDDED_SCHEDULER", "true")).lower() not in {"0", "false", "no", "off"}
    if not enabled:
        return None
    existing = storage.get_worker_status() or {}
    detail = str(existing.get("detail") or "")
    heartbeat_at = pd.to_datetime(existing.get("heartbeat_at"), utc=True, errors="coerce")
    heartbeat_age = (pd.Timestamp.now(tz="UTC") - heartbeat_at).total_seconds() if not pd.isna(heartbeat_at) else None
    # A healthy external worker owns collection; avoid running duplicate jobs.
    if heartbeat_age is not None and heartbeat_age < 180 and "Embedded Streamlit scheduler" not in detail and "Embedded scheduler" not in detail:
        return None
    scheduler = BackgroundScheduler(timezone="UTC", daemon=True)
    scheduler.add_job(_embedded_heartbeat, "interval", minutes=2, id="redeye_app_heartbeat", max_instances=1, coalesce=True)
    scheduler.add_job(_embedded_global_collection, "interval", minutes=60, id="redeye_app_global_discovery", max_instances=1, coalesce=True)
    scheduler.add_job(_embedded_asset_collection, "interval", hours=24, id="redeye_app_asset_collection", max_instances=1, coalesce=True)
    scheduler.add_job(_embedded_raster_collection, "interval", hours=24, id="redeye_app_raster_collection", max_instances=1, coalesce=True)
    scheduler.start()
    storage.update_worker_status("running", detail="Embedded Streamlit scheduler active; scheduled global, asset and satellite jobs enabled")
    # Trigger first global collection asynchronously; do not block page rendering.
    scheduler.add_job(_embedded_global_collection, "date", run_date=pd.Timestamp.now(tz="UTC").to_pydatetime() + pd.Timedelta(seconds=8), id="redeye_app_global_initial")
    return scheduler

st.set_page_config(page_title="RED EYE | Global Intelligence", page_icon="🌐", layout="wide")
storage.init_db()
storage.seed_starter_assets()
start_embedded_scheduler()

# Appearance is a per-session preference and survives normal Streamlit reruns.
with st.sidebar:
    st.toggle("DAY MODE", key="redeye_day_mode", help="Switch RED EYE between its dark night interface and a bright day interface.")

st.markdown("""
<style>
:root {
  color-scheme: dark;
  --re-bg: #0b0f14;
  --re-surface: #111821;
  --re-surface-2: #151f2a;
  --re-surface-3: #1a2632;
  --re-line: #263342;
  --re-line-soft: #1d2935;
  --re-text: #e8edf3;
  --re-muted: #93a1b2;
  --re-subtle: #6f7e90;
  --re-red: #d84a4a;
  --re-red-soft: rgba(216,74,74,.13);
  --re-green: #48b58b;
  --re-amber: #d6a653;
}
html, body, [data-testid="stAppViewContainer"], .stApp {
  background: var(--re-bg) !important;
  color: var(--re-text) !important;
}
.stApp { background-image: radial-gradient(ellipse at 50% -18%, rgba(52,72,94,.20), transparent 48%) !important; }
.block-container { max-width: 1780px; padding-top: 1.55rem; padding-bottom: 3.5rem; }
[data-testid="stHeader"] { background: rgba(11,15,20,.88); border-bottom: 1px solid rgba(38,51,66,.55); }
[data-testid="stToolbar"] { right: 1.5rem; }
[data-testid="stDecoration"] { background: var(--re-red); }
h1,h2,h3,h4,h5,h6 { color: var(--re-text) !important; letter-spacing: -.035em; }
h1 { font-size: 2.15rem !important; font-weight: 760 !important; letter-spacing: -.055em !important; }
h2 { font-size: 1.38rem !important; font-weight: 700 !important; }
h3 { font-size: 1.04rem !important; font-weight: 680 !important; }
p,li,label,[data-testid="stMarkdownContainer"],[data-testid="stCaptionContainer"] { color: #c2ccd7; }
[data-testid="stCaptionContainer"], .stCaption { color: var(--re-muted) !important; }
a { color: #e17a7a !important; text-decoration-color: rgba(225,122,122,.45) !important; }
a:hover { color: #ff9999 !important; }
hr { border-color: var(--re-line) !important; margin: 1.25rem 0 !important; }
section[data-testid="stSidebar"] {
  background: #0e141b !important;
  border-right: 1px solid var(--re-line) !important;
}
section[data-testid="stSidebar"] > div { background: #0e141b !important; }
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { color: var(--re-muted) !important; }
section[data-testid="stSidebar"] h2 { color: #f2f5f8 !important; letter-spacing: .08em !important; font-size: 1.02rem !important; }
section[data-testid="stSidebar"] [data-testid="stRadio"] > label,
section[data-testid="stSidebar"] [data-testid="stSelectbox"] > label { color: var(--re-muted) !important; }
section[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] { gap: .25rem; }
section[data-testid="stSidebar"] [data-testid="stRadio"] label {
  border: 1px solid transparent; border-radius: 9px; padding: .48rem .62rem;
  transition: background .15s ease, border-color .15s ease;
}
section[data-testid="stSidebar"] [data-testid="stRadio"] label:hover {
  background: #17212c; border-color: #2a3949;
}
section[data-testid="stSidebar"] [data-testid="stRadio"] label p { color: #d6dee7 !important; font-weight: 620; }
section[data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) {
  background: var(--re-red-soft); border-color: rgba(216,74,74,.32);
}
section[data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) p { color: #fff !important; }
[data-testid="stMetric"] {
  background: linear-gradient(145deg, #151f29, #111821) !important;
  border: 1px solid var(--re-line) !important;
  border-radius: 12px !important; padding: 17px 18px !important;
  box-shadow: 0 8px 22px rgba(0,0,0,.12) !important;
}
[data-testid="stMetricLabel"] { color: var(--re-muted) !important; font-size: .69rem !important; letter-spacing: .105em !important; text-transform: uppercase; }
div[data-testid="stMetricValue"] { color: #f2f5f8 !important; font-size: 1.75rem !important; font-weight: 740 !important; letter-spacing: -.045em; }
div[data-testid="stMetricDelta"] { font-size: .76rem !important; }
[data-testid="stDataFrame"],[data-testid="stTable"] {
  border: 1px solid var(--re-line) !important; border-radius: 10px !important; overflow: hidden;
  background: var(--re-surface) !important;
}
[data-testid="stPlotlyChart"],[data-testid="stVegaLiteChart"],[data-testid="stPyplot"] {
  background: var(--re-surface) !important; border: 1px solid var(--re-line) !important;
  border-radius: 11px !important; padding: 7px !important;
}
div.stButton > button {
  min-height: 2.55rem; border-radius: 9px !important; border: 1px solid #344456 !important;
  background: #17212c !important; color: #e7edf4 !important; font-weight: 650 !important;
  transition: all .16s ease;
}
div.stButton > button:hover { border-color: #b84c4c !important; color: #fff !important; background: #202a35 !important; transform: translateY(-1px); }
div.stButton > button[kind="primary"] {
  background: #b83e42 !important; border-color: #c64a4d !important; color: #fff !important;
  box-shadow: 0 5px 16px rgba(184,62,66,.18);
}
div.stButton > button[kind="primary"]:hover { background: #ce4d51 !important; border-color: #e06a6d !important; }
[data-testid="stTabs"] button { color: var(--re-muted) !important; font-weight: 650 !important; }
[data-testid="stTabs"] button[aria-selected="true"] { color: #fff !important; border-bottom-color: var(--re-red) !important; }
div[data-testid="stExpander"] {
  background: var(--re-surface) !important; border: 1px solid var(--re-line) !important;
  border-radius: 11px !important;
}
div[data-testid="stExpander"] summary { color: var(--re-text) !important; }
div[data-testid="stAlert"] { background: #151f29 !important; border: 1px solid var(--re-line) !important; border-radius: 10px !important; color: var(--re-text) !important; }
[data-testid="stAlert"] p { color: #d6dee7 !important; }
input,textarea,[data-baseweb="select"] > div,[data-baseweb="input"] > div {
  background: #111a23 !important; color: var(--re-text) !important;
  border-color: #344456 !important; border-radius: 8px !important;
}
[data-baseweb="popover"],[data-baseweb="menu"],[role="listbox"] { background: #17212c !important; border-color: var(--re-line) !important; }
[data-baseweb="menu"] *,[role="option"] { color: var(--re-text) !important; }
[data-testid="stProgressBar"] > div > div { background: var(--re-red) !important; }
[data-testid="stStatusWidget"] { background: #111821 !important; border-color: var(--re-line) !important; }
[data-testid="stMarkdownContainer"] code { background: #202b37; color: #f0b1b1; border-radius: 4px; padding: .12rem .3rem; }
[data-testid="stVerticalBlockBorderWrapper"] { border-color: var(--re-line) !important; background: rgba(17,24,33,.62) !important; border-radius: 12px !important; }
@media (max-width: 900px) {
  .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 1rem; }
  h1 { font-size: 1.75rem !important; }
  [data-testid="stMetric"] { padding: 13px !important; }
}
</style>
""", unsafe_allow_html=True)

if st.session_state.get("redeye_day_mode", False):
    st.markdown("""
    <style>
    :root {
      color-scheme: light;
      --re-bg: #f3f6fa; --re-surface: #ffffff; --re-surface-2: #edf2f7;
      --re-surface-3: #e3eaf1; --re-line: #cbd5df; --re-line-soft: #dce4ec;
      --re-text: #172331; --re-muted: #526273; --re-subtle: #718096;
      --re-red: #c83d48; --re-red-soft: rgba(200,61,72,.10);
    }
    html, body, [data-testid="stAppViewContainer"], .stApp { background:var(--re-bg)!important; color:var(--re-text)!important; }
    .stApp { background-image:radial-gradient(ellipse at 50% -18%,rgba(95,125,155,.10),transparent 52%)!important; }
    [data-testid="stHeader"] { background:rgba(243,246,250,.94)!important; border-bottom:1px solid var(--re-line)!important; }
    section[data-testid="stSidebar"],section[data-testid="stSidebar"]>div { background:#e9eef4!important; border-right:1px solid #d2dce6!important; }
    section[data-testid="stSidebar"] * { color:#263546!important; }
    h1,h2,h3,h4,h5,h6,p,li,label,[data-testid="stMarkdownContainer"],[data-testid="stCaptionContainer"] { color:var(--re-text)!important; }
    [data-testid="stCaptionContainer"],.stCaption { color:var(--re-muted)!important; }
    a { color:#a82e3a!important; }
    [data-testid="stMetric"] { background:#fff!important; border:1px solid var(--re-line)!important; box-shadow:0 2px 8px rgba(25,45,65,.04)!important; }
    [data-testid="stMetricLabel"],[data-testid="stMetricValue"],[data-testid="stMetricDelta"] { color:var(--re-text)!important; }
    [data-testid="stVerticalBlockBorderWrapper"],[data-testid="stExpander"],[data-testid="stTabs"] [data-baseweb="tab-panel"] { background:#fff!important; border-color:var(--re-line)!important; }
    [data-testid="stDataFrame"],[data-testid="stTable"] { background:#fff!important; }
    [data-testid="stAlert"] { background:#fff!important; border:1px solid var(--re-line)!important; }
    [data-testid="stAlert"] p { color:#263546!important; }
    input,textarea,[data-baseweb="select"]>div,[data-baseweb="input"]>div { background:#fff!important; color:#172331!important; border-color:#bdc9d5!important; }
    [data-baseweb="popover"],[data-baseweb="menu"],[role="listbox"] { background:#fff!important; border-color:var(--re-line)!important; }
    [data-baseweb="menu"] *,[role="option"] { color:#172331!important; }
    button[kind], [data-testid="stDownloadButton"] button { border-color:#bdc9d5!important; }
    [data-testid="stMarkdownContainer"] code { background:#e8edf3!important; color:#9d2935!important; }
    .re-command-hero { background:linear-gradient(110deg,#fff 0%,#edf3f8 68%,#f8eeee 100%)!important; border-color:#cbd7e2!important; box-shadow:0 4px 18px rgba(30,50,70,.06); }
    .re-brand,.re-hero-right b { color:#172331!important; }
    .re-sub,.re-hero-right,.re-section-kicker { color:#596d80!important; }
    .re-signal { background:#fff!important; border-color:#d2dce6!important; }
    .re-signal small { color:#607184!important; }
    .re-signal strong { color:#172331!important; }
    .re-chip { color:#40576d!important; border-color:#cbd5df!important; }
    div[data-testid="stPlotlyChart"] { background:#fff!important; border-color:#d2dce6!important; }
    </style>
    """, unsafe_allow_html=True)

SECTORS = [
    "Oil & energy", "Commercial & retail", "Maritime & shipping",
    "Mining & raw materials", "Agriculture & food", "Manufacturing & industry",
    "Transportation & logistics", "Infrastructure & environment",
]
ASSET_TYPES = {
    "Oil & energy": ["Refinery", "Oil storage terminal", "Fuel depot", "LNG facility", "Power plant", "Pipeline corridor"],
    "Commercial & retail": ["Retail store", "Shopping mall", "Distribution center", "Fulfillment center", "Warehouse"],
    "Maritime & shipping": ["Seaport", "Container terminal", "Shipyard", "Canal / chokepoint", "Offshore facility"],
    "Mining & raw materials": ["Open-pit mine", "Underground mine", "Processing plant", "Stockpile site"],
    "Agriculture & food": ["Farmland", "Plantation", "Grain storage", "Food processing facility"],
    "Manufacturing & industry": ["Factory", "Steel plant", "Cement plant", "Chemical facility", "Semiconductor plant"],
    "Transportation & logistics": ["Airport", "Rail freight yard", "Truck terminal", "Logistics hub"],
    "Infrastructure & environment": ["Dam / reservoir", "Construction site", "Urban area", "Forest / protected area"],
}
GIBS_LAYERS = {
    "VIIRS corrected reflectance": "VIIRS_SNPP_CorrectedReflectance_TrueColor",
    "MODIS Terra corrected reflectance": "MODIS_Terra_CorrectedReflectance_TrueColor",
    "MODIS Aqua corrected reflectance": "MODIS_Aqua_CorrectedReflectance_TrueColor",
}


@st.cache_data(ttl=300, show_spinner=False)
def cached_opie_check(api_key):
    return redeye_opie.ping(api_key)


@st.cache_data(ttl=3300, show_spinner=False)
def cached_sentinelhub_token(client_id, client_secret):
    return sentinelhub.access_token(client_id, client_secret)

def try_provider_credentials(keys, operation):
    """Try configured provider credentials in order without exposing key values."""
    failures = []
    for slot, key in enumerate(keys, start=1):
        try:
            return operation(key), slot
        except Exception as exc:
            failures.append(f"slot {slot}: {type(exc).__name__}")
    raise RuntimeError("No configured credential succeeded (" + "; ".join(failures) + ").")



def asset_label(asset):
    return f"{asset['name']} · {asset['sector']} · {asset['location']}"


@st.cache_data(ttl=300, show_spinner=False)
def render_asset_map(assets, center_lat=18, center_lon=0):
    """Cache the globe figure so ordinary Streamlit reruns do not rebuild it."""
    return build_globe_figure(assets, center_lat=center_lat, center_lon=center_lon)


st.markdown("""
<div style="display:flex;align-items:center;gap:12px;margin:0 0 1.15rem 0;padding:0 0 .9rem 0;border-bottom:1px solid #263342;">
  <div style="width:34px;height:34px;display:grid;place-items:center;border:1px solid rgba(216,74,74,.55);border-radius:9px;color:#e36a6a;font-size:19px;font-weight:800;">R</div>
  <div>
    <div style="font-size:1.02rem;line-height:1.15;font-weight:800;letter-spacing:.16em;color:#f1f4f7;">RED EYE</div>
    <div style="font-size:.64rem;line-height:1.5;letter-spacing:.17em;color:#8795a5;">GLOBAL INTELLIGENCE PLATFORM</div>
  </div>
  <div style="margin-left:auto;font-size:.66rem;letter-spacing:.12em;color:#7f8d9d;border:1px solid #263342;border-radius:6px;padding:6px 9px;">LIVE WORKSPACE</div>
</div>
""", unsafe_allow_html=True)

assets = storage.list_assets()
observations = storage.list_observations()
scenes = storage.list_scenes()

with st.sidebar:
    st.markdown("## RED EYE")
    st.caption("GLOBAL INTELLIGENCE SYSTEM")
    navigation = {
        "COMMAND CENTRE": "Global overview",
        "DEEP INVESTIGATION": "Asset intelligence",
        "DISCOVERY ENGINE": "Global discovery",
        "SATELLITE INTELLIGENCE": "Satellite intelligence",
        "IMAGE COMPARISON": "Image comparison",
        "ASSET REGISTRY": "Asset registry",
        "EVIDENCE & OBSERVATIONS": "Evidence & observations",
        "CROSS-SOURCE INTELLIGENCE": "Cross-source data",
        "PORTFOLIO INTELLIGENCE": "Portfolio intelligence",
        "OIL INTELLIGENCE": "Oil market intelligence",
        "INTELLIGENCE BRIEFINGS": "Intelligence reports",
        "ALERT CENTRE": "Alert centre",
        "TELEMETRY & SOURCES": "API & integrations",
        "PLATFORM ROADMAP": "Platform roadmap",
    }
    requested_workspace = st.session_state.pop("requested_workspace", None)
    requested_section = st.session_state.pop("requested_section", None)
    requested_page = (
        "Global overview" if requested_workspace == "Overview"
        else requested_section if requested_workspace in {"Monitor", "Intelligence"}
        else requested_workspace
    )
    if requested_page in navigation.values():
        st.session_state["redeye_primary_nav"] = next(
            label for label, target in navigation.items() if target == requested_page
        )
    if st.session_state.pop("show_platform_roadmap", False):
        st.session_state["redeye_primary_nav"] = "PLATFORM ROADMAP"
    selected_navigation = st.radio(
        "OPERATIONS & INTELLIGENCE",
        list(navigation.keys()),
        key="redeye_primary_nav",
        label_visibility="collapsed",
    )
    page = navigation[selected_navigation]
    st.divider()
    st.caption(f"{len(assets)} assets · {len(scenes)} scenes · {len(observations)} evidence records")

if page == "Global overview":
    render_command_centre(storage, assets, observations, scenes, queue_global_collection)
    st.stop()

if page == "Legacy overview":
    # Start due global collection in the background so provider timeouts never
    # hold the entire dashboard at its introductory header.
    try:
        collection_future = queue_global_collection(force=False)
        if collection_future.done():
            try:
                st.session_state["global_discovery_result"] = collection_future.result()
            except Exception as exc:
                st.session_state["global_collection_error"] = f"{type(exc).__name__}: {exc}"
        else:
            st.info("Global API collection is running in the background. The dashboard remains available while providers respond.")
    except Exception as exc:
        st.warning(f"Global collection could not be scheduled: {type(exc).__name__}: {exc}")
    external_records = storage.list_external_observations(limit=5000)
    alerts = storage.list_alerts(limit=1000)
    raster_products = storage.list_raster_products(limit=500)
    open_alerts = [item for item in alerts if str(item.get("status", "OPEN")).upper() == "OPEN"]
    latest_external = max((str(x.get("observed_at") or "") for x in external_records), default="")
    latest_scene = max((str(x.get("acquired_at") or "") for x in scenes), default="")
    latest_raster = max((str(x.get("observed_at") or "") for x in raster_products), default="")
    evidence_total = len(observations) + len(external_records)

    st.title("Global intelligence command")
    st.caption("GLOBAL ASSET MONITORING  /  EVIDENCE COVERAGE  /  CHANGE INTELLIGENCE")
    metrics = st.columns(5)
    metrics[0].metric("Tracked assets", f"{len(assets):,}")
    metrics[1].metric("Open alerts", f"{len(open_alerts):,}")
    metrics[2].metric("Satellite scenes", f"{len(scenes):,}")
    metrics[3].metric("Measurements", f"{len(external_records):,}")
    metrics[4].metric("Raster analyses", f"{len(raster_products):,}")
    global_discovery_count = len(storage.list_global_discoveries(limit=100000))
    global_observation_count = len(storage.list_global_observations(limit=100000))
    global_metrics = st.columns(3)
    global_metrics[0].metric("API-discovered locations / vessels", f"{global_discovery_count:,}")
    global_metrics[1].metric("Asset-independent market observations", f"{global_observation_count:,}")
    global_metrics[2].metric("Global discovery scan", storage.get_global_scan_state("global_last_cycle", "Not started")[:19].replace("T", " "))

    st.markdown("### Intelligence workspaces")
    st.caption("Open the actual intelligence products directly. These are not setup steps.")
    quick = st.columns(5, gap="medium")
    quick_items = [
        ("Global API discovery", "Discover places · vessels · markets", "Intelligence", "Global discovery"),
        ("Portfolio intelligence", "All sectors · cross-asset signals", "Intelligence", "Portfolio intelligence"),
        ("Satellite change analysis", "Expansion · contraction · land-use change", "Monitor", "Satellite intelligence"),
        ("Global event intelligence", "Evidence feed · alerts · emerging changes", "Intelligence", "Evidence & observations"),
        ("Intelligence search & reports", "Investigate findings · export briefings", "Intelligence", "Intelligence reports"),
    ]
    for column, item in zip(quick, quick_items):
        with column:
            st.markdown(f"**{item[0]}**")
            st.caption(item[1])
            if st.button("Open workspace →", key="quick_" + item[3], use_container_width=True):
                st.session_state["requested_workspace"] = item[2]
                st.session_state["requested_section"] = item[3]
                st.rerun()

    worker_status = storage.get_worker_status() or {}
    st.divider()
    st.subheader("Autonomous monitoring engine")
    heartbeat = pd.to_datetime(worker_status.get("heartbeat_at"), utc=True, errors="coerce")
    age_minutes = ((pd.Timestamp.now(tz="UTC") - heartbeat).total_seconds() / 60) if not pd.isna(heartbeat) else None
    detail = str(worker_status.get("detail") or "")
    is_embedded = "Embedded" in detail
    if age_minutes is not None and age_minutes <= 10 and worker_status.get("status") == "running":
        st.success(("In-app scheduler active" if is_embedded else "Background worker online") + f" · heartbeat {heartbeat.strftime('%Y-%m-%d %H:%M UTC')}")
        if is_embedded:
            st.caption("Scheduled jobs run in the Streamlit app process and use the app's configured database and API credentials. They run while this app process is awake; this is not a guaranteed always-on external worker.")
    else:
        st.warning(f"No fresh scheduler heartbeat detected · last seen {worker_status.get('heartbeat_at') or 'never'}.")
        st.caption("The app-hosted scheduler starts automatically when the app process starts. For guaranteed 24/7 collection, deploy the separate worker with persistent shared storage.")
    st.caption(f"Last cross-source collection: {worker_status.get('last_collection_at') or 'Not recorded'} · Last satellite raster cycle: {worker_status.get('last_raster_at') or 'Not recorded'}")

    st.divider()
    st.subheader("On-demand collection")
    st.caption("This is a manual catch-up action, not the autonomous monitoring engine. Once the background worker is deployed, it should collect and screen assets on its own schedule.")

    st.caption("Run the configured connectors against registered assets. Successful provider records are saved with timestamps and source metadata; each provider is isolated so one failure does not stop the rest.")
    if assets:
        asset_labels = [asset_label(item) for item in assets]
        selected_collection_labels = st.multiselect(
            "Assets for this collection run", asset_labels, default=asset_labels,
            key="global_collection_assets",
        )
        lookback = st.select_slider("Historical collection window", options=[7, 14, 30, 60, 90], value=30, key="global_collection_lookback")
        run_col, info_col = st.columns([1, 2])
        with run_col:
            run_global_collection = st.button(
                "Run intelligence sweep", type="primary",
                disabled=not selected_collection_labels, use_container_width=True,
            )
        with info_col:
            st.caption(f"{len(selected_collection_labels)} asset(s) selected · public and configured sources · {lookback}-day lookback")
        if run_global_collection:
            import redeye_pipeline
            selected_assets = [item for item in assets if asset_label(item) in selected_collection_labels]
            run_results = []
            progress = st.progress(0, text="Starting collection…")
            status_area = st.empty()
            for index, target_asset in enumerate(selected_assets, start=1):
                status_area.write(f"Collecting {target_asset['name']} ({index}/{len(selected_assets)})…")
                try:
                    result = redeye_pipeline.collect_asset(
                        target_asset, storage, secrets_manager,
                        lookback_days=int(lookback), radius_km=5,
                    )
                    run_results.append({
                        "Asset": target_asset["name"],
                        "Successful providers": result["successful"],
                        "Unavailable providers": result["unavailable"],
                        "Not configured / not applicable": result["skipped"],
                        "Provider results": result["results"],
                    })
                except Exception as exc:
                    run_results.append({
                        "Asset": target_asset["name"], "Successful providers": 0,
                        "Unavailable providers": 1, "Not configured / not applicable": 0,
                        "Provider results": [{"provider": "Pipeline", "status": "unavailable", "details": f"{type(exc).__name__}: {exc}"}],
                    })
                progress.progress(index / len(selected_assets), text=f"Completed {index} of {len(selected_assets)} assets")
            st.session_state["global_collection_results"] = run_results
            st.session_state["global_collection_asset_ids"] = [item["id"] for item in selected_assets]
            status_area.success("Collection sweep finished. Refreshing the intelligence feed…")
            st.rerun()
        previous_runs = st.session_state.get("global_collection_results")
        if previous_runs:
            with st.expander("Latest collection run · provider-by-provider results", expanded=True):
                summary_rows = [{
                    "Asset": row["Asset"],
                    "Successful": row["Successful providers"],
                    "Unavailable": row["Unavailable providers"],
                    "Skipped": row["Not configured / not applicable"],
                } for row in previous_runs]
                st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)
                for row in previous_runs:
                    with st.expander(row["Asset"]):
                        st.dataframe(pd.DataFrame(row["Provider results"]), use_container_width=True, hide_index=True)
    else:
        st.info("Register at least one asset to run a collection sweep.")

    st.divider()
    feed_col, health_col = st.columns([1.7, 1], gap="large")
    with feed_col:
        st.subheader("Latest intelligence feed")
        if external_records or scenes or raster_products or open_alerts:
            feed_rows = []
            for item in external_records:
                feed_rows.append({
                    "Observed (UTC)": item.get("observed_at"),
                    "Asset": item.get("asset_name") or item.get("asset_id"),
                    "Provider": item.get("source"),
                    "Record type": "Provider observation",
                    "Signal": item.get("metric"),
                    "Value": item.get("value"),
                    "Unit": item.get("unit"),
                    "Reference": (item.get("metadata") or {}).get("source_url", ""),
                })
            for item in scenes:
                feed_rows.append({
                    "Observed (UTC)": item.get("acquired_at"),
                    "Asset": item.get("asset_name") or item.get("asset_id"),
                    "Provider": item.get("collection") or "Satellite catalogue",
                    "Record type": "Satellite scene",
                    "Signal": "scene_cloud_cover",
                    "Value": item.get("cloud_cover"),
                    "Unit": "% cloud cover",
                    "Reference": item.get("item_url", ""),
                })
            for item in raster_products:
                feed_rows.append({
                    "Observed (UTC)": item.get("observed_at"),
                    "Asset": item.get("asset_name") or item.get("asset_id"),
                    "Provider": "RED EYE raster engine",
                    "Record type": "Raster analysis",
                    "Signal": item.get("product_type"),
                    "Value": None,
                    "Unit": "stored analysis product",
                    "Reference": item.get("id", ""),
                })
            for item in open_alerts:
                feed_rows.append({
                    "Observed (UTC)": item.get("created_at"),
                    "Asset": item.get("asset_name") or item.get("asset_id"),
                    "Provider": "RED EYE anomaly screening",
                    "Record type": "Candidate alert",
                    "Signal": item.get("metric"),
                    "Value": item.get("current_value"),
                    "Unit": item.get("unit", ""),
                    "Reference": item.get("id", ""),
                })
            feed_df = pd.DataFrame(feed_rows).sort_values("Observed (UTC)", ascending=False, na_position="last").head(250)
            provider_values = sorted(feed_df["Provider"].dropna().unique().tolist())
            selected_providers = st.multiselect("Filter intelligence providers", provider_values, default=provider_values, key="overview_feed_providers")
            visible_feed = feed_df[feed_df["Provider"].isin(selected_providers)]
            st.dataframe(visible_feed, use_container_width=True, hide_index=True, height=390)
            st.download_button("Export intelligence feed CSV", visible_feed.to_csv(index=False).encode("utf-8"), "red-eye-intelligence-feed.csv", "text/csv")
        else:
            st.info("No provider observations have been collected yet. Select assets above and run the intelligence sweep to retrieve NASA POWER climate and solar context, weather, infrastructure, economic, commodity, maritime and satellite-catalogue context.")
    with health_col:
        st.subheader("Collection and evidence health")
        health = [
            {"Data stream": "Satellite catalogue", "Latest record": latest_scene or "No scenes", "Records": len(scenes)},
            {"Data stream": "Cross-source measurements", "Latest record": latest_external or "No measurements", "Records": len(external_records)},
            {"Data stream": "Raster analysis", "Latest record": latest_raster or "No analyses", "Records": len(raster_products)},
            {"Data stream": "Analyst evidence", "Latest record": max((str(x.get("observed_at") or "") for x in observations), default="No evidence"), "Records": len(observations)},
        ]
        st.dataframe(pd.DataFrame(health), use_container_width=True, hide_index=True, height=230)
        source_health = []
        if external_records:
            source_frame = pd.DataFrame(external_records)
            for source, group in source_frame.groupby("source", dropna=False):
                source_health.append({
                    "Provider": source or "Unknown",
                    "Records": len(group),
                    "Latest observation": max((str(value or "") for value in group["observed_at"]), default=""),
                })
        if source_health:
            st.markdown("**Provider coverage**")
            st.dataframe(pd.DataFrame(source_health).sort_values("Records", ascending=False), use_container_width=True, hide_index=True, height=250)
        if open_alerts:
            st.error(f"{len(open_alerts)} candidate alert(s) need analyst review.")
        if assets and not external_records:
            st.warning("Assets exist, but no cross-source provider observations have been stored yet.")

    if external_records:
        st.divider()
        st.subheader("Signal explorer")
        numeric_records = []
        for item in external_records:
            try:
                numeric_records.append({
                    "Observed": pd.to_datetime(item.get("observed_at"), errors="coerce", utc=True),
                    "Provider": item.get("source"), "Signal": item.get("metric"),
                    "Value": float(item.get("value")), "Unit": item.get("unit"),
                    "Asset": item.get("asset_name") or item.get("asset_id"),
                })
            except (TypeError, ValueError):
                continue
        if numeric_records:
            signal_df = pd.DataFrame(numeric_records).dropna(subset=["Observed", "Value"])
            signal_options = sorted(signal_df["Signal"].dropna().unique().tolist())
            selected_signal = st.selectbox("Numeric signal", signal_options, key="overview_signal_metric")
            series = signal_df[signal_df["Signal"] == selected_signal].sort_values("Observed")
            st.line_chart(series.set_index("Observed")["Value"], use_container_width=True)
            st.dataframe(series.tail(30).sort_values("Observed", ascending=False), use_container_width=True, hide_index=True)
        else:
            st.caption("No numeric observations are available for charting yet.")

    st.markdown("### Global asset globe")
    st.caption("A bounded, rotatable globe. Every registered asset is included; drag to rotate and inspect the far side.")
    sectors_filter = st.multiselect(
        "Filter globe by sector",
        sorted({str(x.get("sector", "Unclassified")) for x in assets}),
        default=[], key="overview_sector_filter",
    ) if assets else []
    mapped = [x for x in assets if not sectors_filter or x.get("sector") in sectors_filter]
    if mapped:
        st.caption(f"Displaying {len(mapped):,} of {len(assets):,} registered assets · orthographic globe")
        st.plotly_chart(
            render_asset_map(mapped), use_container_width=True,
            config={"displayModeBar": False, "scrollZoom": False, "displaylogo": False, "responsive": True},
            key="overview_asset_globe",
        )
    else:
        st.info("No assets match the selected sector filters.")

    st.divider()
    st.subheader("API-discovered global intelligence")
    global_places = storage.list_global_discoveries(limit=3000)
    global_market = storage.list_global_observations(limit=3000)
    api_map_col, api_feed_col = st.columns([1.5, 1], gap="large")
    with api_map_col:
        st.markdown("#### Places and vessels found by connected APIs")
        if global_places:
            import plotly.graph_objects as go
            api_fig = go.Figure()
            for source_name, group in pd.DataFrame(global_places).groupby("source"):
                api_fig.add_trace(go.Scattergeo(
                    lon=group["longitude"], lat=group["latitude"],
                    text=group["name"].astype(str) + "<br>" + group["category"].astype(str),
                    name=source_name, mode="markers",
                    marker={"size": 5 if "AISstream" in source_name else 7, "opacity": 0.72},
                    hovertemplate="%{text}<extra></extra>",
                ))
            api_fig.update_layout(
                height=390, margin={"l": 0, "r": 0, "t": 8, "b": 0},
                paper_bgcolor="#0c1a28", font={"color": "#edf3fb"},
                geo={"projection": {"type": "natural earth"},
                     "showland": True, "landcolor": "#1b2a3c",
                     "showocean": True, "oceancolor": "#091522",
                     "showcountries": True, "countrycolor": "#35485d"},
                legend={"orientation": "h", "y": -0.08},
            )
            st.plotly_chart(api_fig, use_container_width=True, config={"displayModeBar": False}, key="overview_api_discovery_map")
            st.caption(f"{len(global_places):,} API-discovered records · independent of the registered asset directory")
        else:
            st.info("The global API scan is starting. Discovered locations and vessel positions will appear here automatically; no asset registration is required.")
    with api_feed_col:
        st.markdown("#### Economic and commodity feed")
        if global_market:
            market_recent = pd.DataFrame([{
                "Date": item.get("observed_at"), "Provider": item.get("source"),
                "Series": item.get("metric"), "Value": item.get("value"),
                "Unit": item.get("unit"), "Region": item.get("region"),
            } for item in global_market]).head(35)
            st.dataframe(market_recent, use_container_width=True, hide_index=True, height=390)
        else:
            st.info("FRED and Alpha Vantage market observations will populate automatically after successful provider requests.")
    if st.button("Open full global discovery workspace", use_container_width=True, key="overview_global_discovery"):
        st.session_state["requested_workspace"] = "Intelligence"
        st.session_state["requested_section"] = "Global discovery"
        st.rerun()

    st.divider()
    st.subheader("Analyst work queue")
    q1, q2, q3 = st.columns(3)
    with q1:
        st.markdown("**Review candidate alerts**")
        st.write(f"{len(open_alerts)} open")
        st.caption("Statistical screening signals require independent verification.")
        if st.button("Open alert centre", use_container_width=True):
            st.session_state["overview_route"] = "Alert centre"
            st.rerun()
    with q2:
        st.markdown("**Collect asset intelligence**")
        st.write(f"{len(assets)} assets available")
        st.caption("Retrieve satellite, weather, infrastructure and economic context.")
        if st.button("Open cross-source collection", use_container_width=True):
            st.session_state["overview_route"] = "Cross-source data"
            st.rerun()
    with q3:
        st.markdown("**Build an evidence report**")
        st.write(f"{evidence_total:,} records available")
        st.caption("Review provenance, data quality and anomalies by asset.")
        if st.button("Open intelligence reports", use_container_width=True):
            st.session_state["overview_route"] = "Intelligence reports"
            st.rerun()
    route = st.session_state.pop("overview_route", None)
    if route:
        st.session_state["requested_workspace"] = "Intelligence"
        st.session_state["requested_section"] = route
        st.rerun()

    st.divider()
    st.subheader("Open an asset intelligence profile")
    if assets:
        profile_asset_label = st.selectbox(
            "Select a facility or location",
            [asset_label(item) for item in assets],
            key="overview_profile_asset",
        )
        if st.button("Open full asset profile", type="primary", key="overview_open_profile"):
            st.session_state["requested_workspace"] = "Monitor"
            st.session_state["requested_section"] = "Asset intelligence"
            st.session_state["profile_asset_label"] = profile_asset_label
            st.rerun()
    else:
        st.caption("Register a location to create its intelligence profile.")

    st.divider()
    tab_assets, tab_alerts, tab_activity, tab_sectors = st.tabs(["Asset register", "Open alerts", "Recent collection", "Sector coverage"])
    with tab_assets:
        if assets:
            rows = []
            for asset in assets:
                aid = asset["id"]
                rows.append({
                    "Asset": asset["name"], "Sector": asset["sector"], "Type": asset["asset_type"],
                    "Location": asset["location"], "Coordinates": f"{float(asset['latitude']):.4f}, {float(asset['longitude']):.4f}",
                    "Scenes": sum(1 for x in scenes if x.get("asset_id") == aid),
                    "Measurements": sum(1 for x in external_records if x.get("asset_id") == aid),
                    "Open alerts": sum(1 for x in open_alerts if x.get("asset_id") == aid),
                })
            inventory_df = pd.DataFrame(rows)
            filter_a, filter_b, filter_c = st.columns([1.2, 1.4, 1])
            with filter_a:
                inventory_search = st.text_input("Search assets", placeholder="Name or location", key="overview_inventory_search")
            with filter_b:
                inventory_sectors = st.multiselect("Sector filter", sorted(inventory_df["Sector"].unique()), key="overview_inventory_sectors")
            with filter_c:
                alerts_only = st.checkbox("Open alerts only", key="overview_inventory_alerts_only")
            filtered_inventory = inventory_df.copy()
            if inventory_search.strip():
                search_mask = filtered_inventory.astype(str).apply(
                    lambda column: column.str.contains(inventory_search.strip(), case=False, na=False)
                ).any(axis=1)
                filtered_inventory = filtered_inventory[search_mask]
            if inventory_sectors:
                filtered_inventory = filtered_inventory[filtered_inventory["Sector"].isin(inventory_sectors)]
            if alerts_only:
                filtered_inventory = filtered_inventory[filtered_inventory["Open alerts"] > 0]
            st.caption(f"Showing {len(filtered_inventory)} of {len(inventory_df)} registered assets")
            st.dataframe(filtered_inventory, use_container_width=True, hide_index=True)
            st.download_button("Export filtered operational inventory", filtered_inventory.to_csv(index=False).encode("utf-8"), "red-eye-operational-inventory.csv", "text/csv")
        else:
            st.info("Register assets to populate the inventory.")
    with tab_alerts:
        if open_alerts:
            rows = [{"Asset": x.get("asset_name", x.get("asset_id", "Unknown")), "Severity": x.get("severity", "UNRATED"), "Metric": x.get("metric", ""), "Latest value": x.get("current_value"), "Baseline median": x.get("baseline_value"), "Robust Z": x.get("robust_z_score"), "Detected": x.get("created_at", "")} for x in open_alerts]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            st.caption("Candidate statistical deviations are not confirmed incidents.")
        else:
            st.success("No open candidate alerts.")
    with tab_activity:
        activity = []
        for x in scenes[:100]:
            activity.append({"Time": x.get("acquired_at"), "Asset": x.get("asset_name"), "Type": "Satellite scene", "Source": x.get("collection"), "Detail": f"Cloud {x.get('cloud_cover', 'unknown')}%"})
        for x in external_records[:150]:
            activity.append({"Time": x.get("observed_at"), "Asset": x.get("asset_name", x.get("asset_id")), "Type": "Measurement", "Source": x.get("source"), "Detail": f"{x.get('metric')}: {x.get('value')} {x.get('unit', '')}"})
        if activity:
            activity.sort(key=lambda x: str(x.get("Time") or ""), reverse=True)
            st.dataframe(pd.DataFrame(activity[:30]), use_container_width=True, hide_index=True)
        else:
            st.info("No collection activity recorded yet.")
    with tab_sectors:
        if assets:
            sector_data = pd.Series([x["sector"] for x in assets]).value_counts().rename_axis("Sector").rename("Assets").reset_index()
            st.dataframe(sector_data, use_container_width=True, hide_index=True)
            st.bar_chart(sector_data.set_index("Sector"))
        else:
            st.info("Sector coverage appears after assets are registered.")

elif page == "Global discovery":
    import redeye_global as global_engine
    import plotly.graph_objects as go

    st.title("Global discovery & open intelligence")
    st.caption("ASSET-INDEPENDENT COLLECTION · AUTOMATIC DISCOVERY · GLOBAL ECONOMIC & MARITIME SIGNALS")
    st.write("This workspace collects directly from connected APIs without requiring a saved asset. OpenStreetMap discovers mapped facilities and infrastructure; AISstream samples major shipping corridors; FRED and Alpha Vantage supply macroeconomic and commodity histories.")

    if st.button("Run global collection now", type="primary", use_container_width=True):
        future = queue_global_collection(force=True)
        st.session_state.pop("global_collection_error", None)
    else:
        future = queue_global_collection(force=False)

    if future.done():
        try:
            st.session_state["global_discovery_result"] = future.result()
            st.session_state.pop("global_collection_error", None)
        except Exception as exc:
            st.session_state["global_collection_error"] = f"{type(exc).__name__}: {exc}"
    else:
        st.info("Collection is running in the background; this page will continue to show saved records without waiting for slow providers.")
    if st.session_state.get("global_collection_error"):
        st.warning("Last collection task reported: " + st.session_state["global_collection_error"])

    global_result = st.session_state.get("global_discovery_result") or {}
    discoveries = storage.list_global_discoveries(limit=10000)
    global_observations = storage.list_global_observations(limit=10000)
    osm_discoveries = [x for x in discoveries if "openstreetmap" in x.get("source", "").lower()]
    ais_discoveries = [x for x in discoveries if "aisstream" in x.get("source", "").lower()]
    metrics = st.columns(5)
    metrics[0].metric("Discovered places", f"{len(osm_discoveries):,}")
    metrics[1].metric("Vessel identities seen", f"{len(ais_discoveries):,}")
    metrics[2].metric("Global economic records", f"{len(global_observations):,}")
    metrics[3].metric("Data providers", "4")
    metrics[4].metric("Registered assets required", "0")

    st.markdown("### Latest global collection status")
    provider_results = global_result.get("results") or []
    if not provider_results:
        try:
            provider_results = json.loads(storage.get_global_scan_state("last_provider_results", "[]"))
        except (TypeError, ValueError):
            provider_results = []
    if provider_results:
        status_rows = [{
            "Provider": item.get("provider"),
            "Status": item.get("status"),
            "New / updated records": item.get("records", item.get("new_or_updated", item.get("vessels_saved", item.get("discovered", 0)))),
            "Scope": item.get("region") or item.get("tile") or item.get("quota_note") or item.get("coverage_note") or "",
            "Details": "; ".join(item.get("errors", [])) or item.get("error", ""),
        } for item in provider_results]
        st.dataframe(pd.DataFrame(status_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No global collection cycle has completed yet. The first cycle starts automatically when this workspace is opened.")

    st.divider()
    st.markdown("### Discovered global locations & live vessel positions")
    if discoveries:
        fig = go.Figure()
        for source_name, group in pd.DataFrame(discoveries).groupby("source"):
            fig.add_trace(go.Scattergeo(
                lon=group["longitude"], lat=group["latitude"],
                text=group["name"].astype(str) + "<br>" + group["category"].astype(str) + "<br>" + group["region"].astype(str),
                name=source_name, mode="markers",
                marker={"size": 5 if "AISstream" in source_name else 7, "opacity": 0.72},
                hovertemplate="%{text}<extra></extra>",
            ))
        fig.update_layout(
            height=540, margin={"l": 0, "r": 0, "t": 12, "b": 0},
            paper_bgcolor="#0c1a28", plot_bgcolor="#0c1a28",
            font={"color": "#edf3fb"},
            geo={"projection": {"type": "natural earth"},
                 "showland": True, "landcolor": "#1b2a3c",
                 "showocean": True, "oceancolor": "#091522",
                 "showcountries": True, "countrycolor": "#35485d",
                 "showcoastlines": True, "coastlinecolor": "#536a80"},
            legend={"orientation": "h", "y": -0.08},
        )
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": True, "scrollZoom": False})
        discovery_frame = pd.DataFrame([{
            "Name": x.get("name"), "Category": x.get("category"),
            "Source": x.get("source"), "Region / scan tile": x.get("region"),
            "Latitude": x.get("latitude"), "Longitude": x.get("longitude"),
            "Last observed": x.get("observed_at"),
            "Source reference": (x.get("metadata") or {}).get("source_url", ""),
            "Verification": (x.get("metadata") or {}).get("verification", "Mapped / provider-reported candidate"),
        } for x in discoveries])
        search = st.text_input("Search discovered entities", placeholder="Port, factory, airport, vessel, country…", key="global_discovery_search")
        if search.strip():
            mask = discovery_frame.astype(str).apply(lambda col: col.str.contains(search.strip(), case=False, na=False)).any(axis=1)
            discovery_frame = discovery_frame[mask]
        st.dataframe(discovery_frame.head(2000), use_container_width=True, hide_index=True, height=420)
        st.download_button("Export global discoveries CSV", discovery_frame.to_csv(index=False).encode("utf-8"), "red-eye-global-discoveries.csv", "text/csv")
    else:
        st.info("The global discovery catalogue is empty until the first successful OpenStreetMap or AISstream scan. No asset registration is required.")

    st.divider()
    st.markdown("### Global economic & commodity intelligence")
    if global_observations:
        market_frame = pd.DataFrame([{
            "Observed": x.get("observed_at"), "Provider": x.get("source"),
            "Series": x.get("metric"), "Value": x.get("value"),
            "Unit": x.get("unit"), "Region": x.get("region"),
            "Description": (x.get("metadata") or {}).get("description", ""),
        } for x in global_observations])
        provider_filter = st.multiselect("Market data providers", sorted(market_frame["Provider"].dropna().unique()), default=sorted(market_frame["Provider"].dropna().unique()), key="global_market_provider_filter")
        visible_market = market_frame[market_frame["Provider"].isin(provider_filter)]
        st.dataframe(visible_market.head(3000), use_container_width=True, hide_index=True, height=420)
        st.download_button("Export global market observations CSV", visible_market.to_csv(index=False).encode("utf-8"), "red-eye-global-market.csv", "text/csv")
        series_names = sorted(visible_market["Series"].dropna().unique().tolist())
        if series_names:
            selected_series = st.selectbox("Market series chart", series_names, key="global_market_series")
            chart = visible_market[visible_market["Series"] == selected_series].copy()
            chart["Observed"] = pd.to_datetime(chart["Observed"], errors="coerce", utc=True)
            chart = chart.dropna(subset=["Observed"]).sort_values("Observed")
            if not chart.empty:
                st.line_chart(chart.set_index("Observed")["Value"], use_container_width=True)
    else:
        st.info("FRED and Alpha Vantage records will appear here automatically after successful API collection.")

    st.divider()
    st.markdown("### Coverage and data limitations")
    st.write("- **OpenStreetMap:** incremental scan of the world in bounded tiles. Discovery speed depends on worker uptime and community mapping completeness; candidates are not independently verified.")
    st.write("- **AISstream:** rotating live samples across major shipping corridors. It is not a complete historical archive or a continuous full-planet feed; vessel reports depend on AIS broadcasts and the API plan.")
    st.write("- **FRED:** a broad selected set of economic and foreign-exchange series, not every series in the FRED catalogue and not facility-level measurements.")
    st.write("- **Alpha Vantage:** rotating commodity series within conservative request limits; provider plan and quota restrictions apply.")
    st.write("- **Autonomous operation:** the scheduled worker must be running with the same database and API secrets. Opening this page can start a due collection cycle, but the dashboard alone cannot run continuously while closed.")

elif page == "Asset registry":
    st.title("Asset directory")
    st.caption("The operational index behind RED EYE. Manually added targets and automatically promoted named facility discoveries appear here together. Automatically discovered sites remain unverified candidates until reviewed.")
    assets = storage.list_assets()
    reg_metrics = st.columns(4)
    reg_metrics[0].metric("Assets on globe", f"{len(assets):,}")
    reg_metrics[1].metric("Sectors represented", f"{len({x.get('sector') for x in assets}):,}")
    reg_metrics[2].metric("Satellite scenes", f"{len(scenes):,}")
    reg_metrics[3].metric("Evidence records", f"{len(observations) + len(storage.list_external_observations(limit=5000)):,}")

    if assets:
        st.plotly_chart(
            render_asset_map(assets), use_container_width=True,
            config={"displayModeBar": True, "scrollZoom": False, "displaylogo": False},
            key="registry_asset_globe",
        )
        st.caption("All directory assets are included in the globe. Rotate it to inspect locations on the far hemisphere; sector filters are available on the global overview.")
        st.dataframe(pd.DataFrame(assets), use_container_width=True, hide_index=True)
        st.download_button(
            "Export asset directory CSV",
            pd.DataFrame(assets).to_csv(index=False).encode("utf-8"),
            "red-eye-assets.csv", "text/csv",
        )
    else:
        st.info("The directory is empty. Assets will appear here as discovery and curation populate the registry.")

    with st.expander("Optional administration · add or remove a target", expanded=False):
        st.caption("You do not need to use this to view RED EYE. It is only for manually adding a known target or removing an incorrect entry.")
        sector = st.selectbox("Sector", SECTORS, key="registry_sector")
        with st.form("asset_form", clear_on_submit=True):
            name = st.text_input("Asset / facility name", placeholder="e.g. Port of Rotterdam")
            asset_type = st.selectbox("Asset type", ASSET_TYPES[sector])
            location = st.text_input("Location", placeholder="City, region, country")
            col_a, col_b = st.columns(2)
            latitude = col_a.number_input("Latitude", min_value=-90.0, max_value=90.0, value=0.0, format="%.6f")
            longitude = col_b.number_input("Longitude", min_value=-180.0, max_value=180.0, value=0.0, format="%.6f")
            objective = st.text_area("Monitoring objective", placeholder="What should RED EYE measure or compare at this site?")
            submitted = st.form_submit_button("Add target to directory", type="primary")
            if submitted:
                if not name.strip() or not location.strip():
                    st.error("Enter an asset name and location.")
                elif any(a["name"].casefold() == name.strip().casefold() and a["location"].casefold() == location.strip().casefold() for a in assets):
                    st.error("An asset with this name and location is already in the directory.")
                else:
                    storage.add_asset({
                        "name": name.strip(), "sector": sector, "asset_type": asset_type,
                        "location": location.strip(), "latitude": latitude,
                        "longitude": longitude, "monitoring_objective": objective.strip(),
                    })
                    st.success(f"Added {name.strip()} to the directory.")
                    st.rerun()

        if assets:
            delete_choice = st.selectbox("Remove an incorrect target", ["— Select —"] + [asset_label(a) for a in assets])
            if delete_choice != "— Select —":
                selected = next(a for a in assets if asset_label(a) == delete_choice)
                st.warning("Removing an asset also deletes its linked scene and observation records.")
                if st.button("Remove selected target", type="secondary"):
                    storage.delete_asset(selected["id"])
                    st.success("Target and linked records removed.")
                    st.rerun()


elif page == "Asset intelligence":
    st.subheader("Asset intelligence workspace")
    st.caption("A consolidated, source-linked record of what RED EYE has collected for one monitored location.")
    if not assets:
        st.info("Register an asset first. Its profile will appear here.")
    else:
        labels = [asset_label(item) for item in assets]
        preferred = st.session_state.get("profile_asset_label")
        default_index = labels.index(preferred) if preferred in labels else 0
        selected_label = st.selectbox("Monitored asset", labels, index=default_index, key="asset_profile_selector")
        selected_asset = next(item for item in assets if asset_label(item) == selected_label)
        asset_id = selected_asset["id"]
        profile_scenes = storage.list_scenes(asset_id=asset_id, limit=1000)
        profile_measurements = storage.list_external_observations(asset_id=asset_id, limit=5000)
        profile_observations = storage.list_observations(asset_id=asset_id)
        profile_rasters = storage.list_raster_products(asset_id=asset_id, limit=500)
        profile_alerts = storage.list_alerts(asset_id=asset_id, limit=500)
        open_profile_alerts = [item for item in profile_alerts if str(item.get("status", "OPEN")).upper() == "OPEN"]

        st.markdown(f"### {selected_asset['name']}")
        st.write(f"{selected_asset['asset_type']} · {selected_asset['sector']} · {selected_asset['location']}")
        if selected_asset.get("monitoring_objective"):
            st.caption(f"Monitoring objective: {selected_asset['monitoring_objective']}")
        meta_left, meta_right = st.columns([1.4, 1])
        with meta_left:
            st.plotly_chart(
                render_asset_map([selected_asset], center_lat=float(selected_asset["latitude"]), center_lon=float(selected_asset["longitude"])),
                use_container_width=True, config={"displayModeBar": False, "scrollZoom": False, "displaylogo": False, "responsive": True},
                key=f"asset_profile_globe_{asset_id}",
            )
        with meta_right:
            st.markdown("**Site reference**")
            st.code(f"{float(selected_asset['latitude']):.6f}, {float(selected_asset['longitude']):.6f}")
            st.markdown(f"**Registry created**  \n{selected_asset.get('created_at') or 'Not recorded'}")
            st.markdown(f"**Asset ID**  \n{asset_id}")
            st.caption("The coordinate is the registered reference point; it is not a verified facility boundary.")

        st.divider()
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Satellite scenes", f"{len(profile_scenes):,}")
        k2.metric("Raster analyses", f"{len(profile_rasters):,}")
        k3.metric("External measurements", f"{len(profile_measurements):,}")
        k4.metric("Analyst observations", f"{len(profile_observations):,}")
        k5.metric("Open candidate alerts", f"{len(open_profile_alerts):,}")

        stream_status = [
            ("Satellite catalogue", bool(profile_scenes), len(profile_scenes)),
            ("Raster change products", bool(profile_rasters), len(profile_rasters)),
            ("Cross-source measurements", bool(profile_measurements), len(profile_measurements)),
            ("Analyst evidence log", bool(profile_observations), len(profile_observations)),
        ]
        covered = sum(1 for _, present, _ in stream_status if present)
        coverage_pct = round(covered / len(stream_status) * 100)
        st.markdown("### Evidence coverage")
        st.progress(coverage_pct / 100, text=f"{covered} of {len(stream_status)} evidence streams contain records · {coverage_pct}% coverage")
        st.caption("This is a simple data-presence checklist, not a measure of site activity, evidence quality, or analytical confidence.")
        st.dataframe(pd.DataFrame([
            {"Evidence stream": name, "Status": "Records present" if present else "No records", "Record count": count}
            for name, present, count in stream_status
        ]), use_container_width=True, hide_index=True)

        st.divider()
        tab_overview, tab_sat, tab_data, tab_notes, tab_alerts = st.tabs([
            "Activity timeline", "Satellite & raster", "External data", "Analyst evidence", "Alerts"
        ])
        timeline = []
        for item in profile_scenes:
            timeline.append({
                "Timestamp": item.get("acquired_at"), "Record type": "Satellite scene",
                "Source": item.get("collection"), "Detail": f"Cloud cover: {item.get('cloud_cover') if item.get('cloud_cover') is not None else 'not reported'}%",
                "Reference": item.get("item_url", ""),
            })
        for item in profile_rasters:
            timeline.append({
                "Timestamp": item.get("observed_at"), "Record type": "Raster analysis",
                "Source": item.get("product_type"), "Detail": f"Reference date: {item.get('reference_at') or 'not recorded'} · Storage: {item.get('backend')}",
                "Reference": item.get("id", ""),
            })
        for item in profile_measurements:
            timeline.append({
                "Timestamp": item.get("observed_at"), "Record type": "External measurement",
                "Source": item.get("source"), "Detail": f"{item.get('metric')}: {item.get('value')} {item.get('unit') or ''}",
                "Reference": "",
            })
        for item in profile_observations:
            timeline.append({
                "Timestamp": item.get("observed_at"), "Record type": "Analyst observation",
                "Source": item.get("source"), "Detail": item.get("finding", ""),
                "Reference": item.get("source_reference", ""),
            })
        timeline.sort(key=lambda item: str(item.get("Timestamp") or ""), reverse=True)
        with tab_overview:
            if timeline:
                timeline_df = pd.DataFrame(timeline)
                record_types = sorted(timeline_df["Record type"].unique())
                type_filter = st.multiselect("Timeline record types", record_types, default=record_types, key="profile_timeline_types")
                filtered_timeline = timeline_df[timeline_df["Record type"].isin(type_filter)]
                st.dataframe(filtered_timeline, use_container_width=True, hide_index=True, height=420)
                st.download_button("Export asset timeline CSV", filtered_timeline.to_csv(index=False).encode("utf-8"), f"redeye-{asset_id}-timeline.csv", "text/csv")
            else:
                st.info("No evidence has been collected for this asset yet. Start with Monitor → Satellite intelligence or Intelligence → Cross-source data.")
        with tab_sat:
            if profile_scenes:
                scene_rows = [{
                    "Acquired (UTC)": item.get("acquired_at"), "Collection": item.get("collection"),
                    "Cloud cover (%)": item.get("cloud_cover"), "Scene ID": item.get("id"),
                    "Catalogue item": item.get("item_url"),
                } for item in profile_scenes]
                st.markdown("**Satellite catalogue history**")
                st.dataframe(pd.DataFrame(scene_rows), use_container_width=True, hide_index=True)
            else:
                st.info("No satellite scenes stored for this asset.")
            if profile_rasters:
                raster_rows = [{
                    "Current date": item.get("observed_at"), "Reference date": item.get("reference_at"),
                    "Product": item.get("product_type"), "Storage backend": item.get("backend"),
                    "Created": item.get("created_at"), "Product ID": item.get("id"),
                } for item in profile_rasters]
                st.markdown("**Raster analysis products**")
                st.dataframe(pd.DataFrame(raster_rows), use_container_width=True, hide_index=True)
                raster_metadata = [{
                    "product_id": item.get("id"), "metadata": item.get("metadata", {}),
                    "object_key": item.get("object_key"), "backend": item.get("backend"),
                } for item in profile_rasters]
                st.download_button("Export raster product manifest (JSON)", json.dumps(raster_metadata, indent=2, default=str).encode("utf-8"), f"redeye-{asset_id}-raster-manifest.json", "application/json")
            else:
                st.info("No saved raster change products for this asset.")
        with tab_data:
            if profile_measurements:
                data_df = pd.DataFrame([{
                    "Observed": item.get("observed_at"), "Source": item.get("source"),
                    "Metric": item.get("metric"), "Value": item.get("value"),
                    "Unit": item.get("unit"), "Ingested": item.get("ingested_at"),
                    "Metadata": json.dumps(item.get("metadata") or {}, default=str),
                } for item in profile_measurements])
                sources = sorted(data_df["Source"].dropna().unique().tolist())
                chosen_sources = st.multiselect("Filter data providers", sources, default=sources, key="profile_data_sources")
                metrics_available = sorted(data_df["Metric"].dropna().unique().tolist())
                chosen_metrics = st.multiselect("Filter measurements", metrics_available, default=metrics_available, key="profile_data_metrics")
                filtered_data = data_df[data_df["Source"].isin(chosen_sources) & data_df["Metric"].isin(chosen_metrics)]
                st.dataframe(filtered_data, use_container_width=True, hide_index=True, height=420)
                st.download_button("Export filtered measurements CSV", filtered_data.to_csv(index=False).encode("utf-8"), f"redeye-{asset_id}-measurements.csv", "text/csv")
            else:
                st.info("No external measurements stored for this asset.")
        with tab_notes:
            if profile_observations:
                notes_df = pd.DataFrame([{
                    "Observed": item.get("observed_at"), "Source": item.get("source"),
                    "Type": item.get("observation_type"), "Finding": item.get("finding"),
                    "Confidence": item.get("confidence"), "Source reference": item.get("source_reference"),
                } for item in profile_observations])
                st.dataframe(notes_df, use_container_width=True, hide_index=True)
                st.download_button("Export analyst evidence CSV", notes_df.to_csv(index=False).encode("utf-8"), f"redeye-{asset_id}-analyst-evidence.csv", "text/csv")
            else:
                st.info("No analyst evidence records stored for this asset.")
        with tab_alerts:
            if profile_alerts:
                alert_df = pd.DataFrame([{
                    "Detected": item.get("detected_at"), "Created": item.get("created_at"),
                    "Status": item.get("status"), "Severity": item.get("severity"),
                    "Source": item.get("source"), "Metric": item.get("metric"),
                    "Current value": item.get("current_value"), "Baseline": item.get("baseline_value"),
                    "Robust Z": item.get("robust_z_score"), "Alert ID": item.get("id"),
                } for item in profile_alerts])
                st.dataframe(alert_df, use_container_width=True, hide_index=True)
                st.caption("Alerts are statistical screening candidates. They are not confirmed incidents or proof of operational change.")
            else:
                st.success("No candidate alerts have been recorded for this asset.")

        report_payload = {
            "report_type": "RED EYE asset evidence dossier",
            "generated_at_utc": pd.Timestamp.utcnow().isoformat(),
            "asset": selected_asset,
            "evidence_stream_coverage": {
                "covered_streams": covered, "total_streams": len(stream_status),
                "coverage_percent": coverage_pct,
                "interpretation": "Data presence only; not an activity or confidence score.",
            },
            "satellite_scenes": profile_scenes,
            "raster_products": profile_rasters,
            "external_measurements": profile_measurements,
            "analyst_observations": profile_observations,
            "candidate_alerts": profile_alerts,
        }
        report_markdown = "\n".join([
            f"# RED EYE Asset Evidence Dossier — {selected_asset['name']}",
            "",
            f"- Sector: {selected_asset['sector']}",
            f"- Type: {selected_asset['asset_type']}",
            f"- Location: {selected_asset['location']}",
            f"- Coordinates: {selected_asset['latitude']}, {selected_asset['longitude']}",
            f"- Generated (UTC): {report_payload['generated_at_utc']}",
            f"- Evidence streams with records: {covered}/{len(stream_status)} ({coverage_pct}%)",
            "",
            "## Monitoring objective",
            selected_asset.get("monitoring_objective") or "Not specified",
            "",
            "## Evidence inventory",
            f"- Satellite scenes: {len(profile_scenes)}",
            f"- Raster analyses: {len(profile_rasters)}",
            f"- External measurements: {len(profile_measurements)}",
            f"- Analyst observations: {len(profile_observations)}",
            f"- Candidate alerts: {len(profile_alerts)} ({len(open_profile_alerts)} open)",
            "",
            "## Interpretation limits",
            "- Catalogue entries confirm scene metadata availability, not facility activity.",
            "- Raster index changes are spectral signals and require contextual review.",
            "- External measurements describe their provider's reported variables and coverage.",
            "- Candidate alerts are statistical deviations, not confirmed incidents.",
            "- Satellite observations are intermittent and may be affected by clouds, shadows, resolution and acquisition geometry.",
        ])
        st.divider()
        st.markdown("### Export complete asset dossier")
        export_a, export_b = st.columns(2)
        with export_a:
            st.download_button("Download full evidence dossier (JSON)", json.dumps(report_payload, indent=2, default=str).encode("utf-8"), f"redeye-{asset_id}-evidence-dossier.json", "application/json", use_container_width=True)
        with export_b:
            st.download_button("Download analyst report (Markdown)", report_markdown.encode("utf-8"), f"redeye-{asset_id}-analyst-report.md", "text/markdown", use_container_width=True)

elif page == "Image comparison":
    import redeye_compare as image_compare

    st.subheader("Automatic historical satellite comparison")
    st.write(
        "RED EYE can retrieve Sentinel-2 imagery directly for a registered asset, "
        "then compare two observation windows using deterministic pixel mathematics. "
        "No manual image upload is required when Sentinel Hub credentials are configured."
    )
    st.warning(
        "Sentinel-2 does not image every location every day. Each selected date searches a "
        "nearby time window and requests the least-cloudy available mosaic. Results remain "
        "sensitive to clouds, shadows, seasonality, water and sensor conditions."
    )

    sentinel_ids = secrets_manager.get_secret_values("SENTINEL_HUB_CLIENT_ID")
    sentinel_secrets = secrets_manager.get_secret_values("SENTINEL_HUB_CLIENT_SECRET")
    if assets and sentinel_ids and sentinel_secrets:
        st.markdown("### Retrieve both images automatically")
        auto_asset_label = st.selectbox(
            "Registered facility", [asset_label(a) for a in assets], key="auto_compare_asset"
        )
        auto_asset = next(a for a in assets if asset_label(a) == auto_asset_label)
        c_old, c_new = st.columns(2)
        with c_old:
            older_date = st.date_input(
                "Older observation target", value=date.today() - timedelta(days=180),
                max_value=date.today() - timedelta(days=1), key="auto_compare_old_date",
            )
        with c_new:
            newer_date = st.date_input(
                "Newer observation target", value=date.today() - timedelta(days=30),
                max_value=date.today(), key="auto_compare_new_date",
            )
        c_radius, c_window, c_cloud = st.columns(3)
        with c_radius:
            auto_radius = st.number_input(
                "Area radius (km)", min_value=0.5, max_value=20.0, value=2.0,
                step=0.5, key="auto_compare_radius",
            )
        with c_window:
            date_window = st.selectbox(
                "Search window around each date", [3, 5, 7, 10, 15], index=2,
                format_func=lambda n: f"±{n} days", key="auto_compare_window",
            )
        with c_cloud:
            auto_cloud = st.slider(
                "Maximum scene cloud cover", 0, 80, 30, key="auto_compare_cloud"
            )
        auto_threshold = st.slider(
            "Pixel-change sensitivity", 5, 100, 30, key="auto_compare_threshold"
        )
        if st.button("Fetch satellite images and compare", type="primary", key="run_auto_compare"):
            if older_date >= newer_date:
                st.error("The newer observation target must be later than the older target.")
            else:
                try:
                    credential_index = 0
                    client_id = sentinel_ids[credential_index]
                    client_secret = sentinel_secrets[min(credential_index, len(sentinel_secrets) - 1)]
                    bbox = imagery.point_buffer_bbox(
                        auto_asset["latitude"], auto_asset["longitude"], auto_radius
                    )
                    with st.spinner("Authenticating and retrieving both satellite observations…"):
                        token = cached_sentinelhub_token(client_id, client_secret)
                        old_image, old_meta = sentinelhub.fetch_rgb(
                            token, bbox, older_date, date_window, auto_cloud
                        )
                        new_image, new_meta = sentinelhub.fetch_rgb(
                            token, bbox, newer_date, date_window, auto_cloud
                        )
                    with st.spinner("Aligning images and calculating measured pixel changes…"):
                        auto_result = image_compare.compare_images(
                            np.asarray(old_image), np.asarray(new_image),
                            auto_threshold, align=True,
                        )
                    st.session_state["image_comparison_result"] = auto_result
                    st.session_state["auto_comparison_provenance"] = {
                        "asset": auto_asset["name"], "older": old_meta, "newer": new_meta,
                        "bbox": bbox, "provider": "Sentinel Hub Process API",
                    }
                    st.success("Satellite imagery retrieved and compared automatically.")
                except Exception as exc:
                    st.error(f"Automatic satellite comparison failed: {exc}")
                    st.caption(
                        "Check Sentinel Hub account access, OAuth credentials, quota and imagery "
                        "availability for the selected location and dates."
                    )
    elif not assets:
        st.info("Register an asset with coordinates before running automatic comparison.")
    else:
        st.info(
            "Automatic Sentinel Hub retrieval is ready in the code but needs "
            "SENTINEL_HUB_CLIENT_ID and SENTINEL_HUB_CLIENT_SECRET configured in Streamlit Secrets. "
            "The public Earth Search catalogue remains available without these credentials."
        )

    with st.expander("Public satellite raster analysis · no API key required", expanded=True):
        st.caption("Search public Sentinel-2 or Landsat scenes, download raster bands automatically, align both dates, apply quality masks and calculate NDVI, NDWI and NDBI changes.")
        if assets:
            raster_asset_label = st.selectbox("Raster analysis asset", [asset_label(item) for item in assets], key="stac_raster_asset")
            raster_asset = next(item for item in assets if asset_label(item) == raster_asset_label)
            c1, c2, c3 = st.columns(3)
            with c1:
                collection_label = st.selectbox("Satellite collection", list(imagery.COLLECTIONS.keys()), key="stac_raster_collection")
            with c2:
                lookback_days = st.selectbox("Archive lookback", [90, 180, 365, 730], index=2, key="stac_raster_lookback")
            with c3:
                cloud_limit = st.slider("Maximum scene cloud cover", 0, 80, 40, key="stac_raster_cloud")
            radius_km = st.number_input("Analysis radius (km)", min_value=0.5, max_value=10.0, value=2.0, step=0.5, key="stac_raster_radius")
            grid_size = st.selectbox("Analysis grid", [256, 512, 768, 1024], index=1, key="stac_raster_resolution")
            if st.button("Find public satellite scenes", type="primary", key="find_stac_raster_scenes"):
                try:
                    end_day = date.today()
                    start_day = end_day - timedelta(days=int(lookback_days))
                    with st.spinner("Searching public satellite archive…"):
                        found = imagery.search_catalogue(raster_asset["latitude"], raster_asset["longitude"], radius_km, start_day, end_day, collection=imagery.COLLECTIONS[collection_label], max_cloud=cloud_limit, limit=100)
                        storage.save_scenes(raster_asset["id"], found["items"])
                    ordered = sorted(found["items"], key=lambda item: (item.get("properties") or {}).get("datetime") or "")
                    st.session_state["stac_raster_search"] = {"asset_id": raster_asset["id"], "bbox": imagery.point_buffer_bbox(raster_asset["latitude"], raster_asset["longitude"], radius_km), "items": ordered, "width": grid_size, "height": grid_size}
                    st.success(f"Found {len(ordered)} catalogue scenes.")
                except Exception as exc:
                    st.error(f"Public satellite search failed: {type(exc).__name__}: {exc}")
            search_state = st.session_state.get("stac_raster_search")
            if search_state and search_state.get("asset_id") == raster_asset["id"]:
                scene_items = search_state["items"]
                if len(scene_items) >= 2:
                    def raster_scene_label(item):
                        props = item.get("properties") or {}
                        cloud = props.get("eo:cloud_cover")
                        cloud_text = f"{float(cloud):.1f}% cloud" if cloud is not None else "cloud unknown"
                        return f"{props.get('datetime') or 'Unknown date'} · {cloud_text} · {item.get('id', '')}"
                    ids = [item.get("id") for item in scene_items]
                    lookup = {item.get("id"): item for item in scene_items}
                    left, right = st.columns(2)
                    with left:
                        old_id = st.selectbox("Reference scene (older)", ids, index=0, format_func=lambda value: raster_scene_label(lookup[value]), key="stac_raster_old_scene")
                    with right:
                        new_id = st.selectbox("Current scene (newer)", ids, index=len(ids)-1, format_func=lambda value: raster_scene_label(lookup[value]), key="stac_raster_new_scene")
                    st.caption("Cloud cover is scene-level metadata. Pixel-level quality masks are applied where available.")
                    threshold = st.slider("Spectral index change threshold", 0.05, 0.50, 0.15, step=0.01, key="stac_raster_threshold")
                    if st.button("Download, align and analyse both scenes", type="primary", key="run_stac_raster_analysis", disabled=(old_id == new_id)):
                        try:
                            import redeye_raster_pipeline as raster_pipeline
                            from redeye_object_store import ObjectStore
                            with st.spinner("Downloading remote raster bands, aligning grids, masking clouds and calculating spectral changes…"):
                                result = raster_pipeline.collect_stac_pair(raster_asset, lookup[old_id], lookup[new_id], search_state["bbox"], storage, object_store=ObjectStore(), width=search_state["width"], height=search_state["height"], threshold=threshold)
                            st.session_state["last_stac_raster_result"] = result
                            st.success("Automatic raster analysis completed and products were saved.")
                        except Exception as exc:
                            st.error(f"Raster analysis failed: {type(exc).__name__}: {exc}")
                            st.caption("Try another scene pair or a smaller analysis grid if source assets are unavailable.")
                elif scene_items:
                    st.info("Only one scene was found. Expand the archive lookback or relax the cloud filter.")
                else:
                    st.info("No matching public scenes were found.")
            result = st.session_state.get("last_stac_raster_result")
            if result and result.get("asset") == raster_asset["name"]:
                st.markdown("### Spectral change results")
                comparison = result["comparison"]
                st.caption(f"Reference: {result['previous'].get('acquisition_timestamp') or result['previous'].get('scene_id')} · Current: {result['current'].get('acquisition_timestamp') or result['current'].get('scene_id')}")
                q1, q2, q3 = st.columns(3)
                q1.metric("Common valid pixels", f"{comparison['comparisons']['NDVI']['valid_pixels']:,}")
                q2.metric("Reference QA mask", "Applied" if result["previous"].get("qa_mask_available") else "Unavailable")
                q3.metric("Current QA mask", "Applied" if result["current"].get("qa_mask_available") else "Unavailable")
                rows = []
                for name, values in comparison["comparisons"].items():
                    rows.append({"Index": name, "Reference mean": comparison["previous_summary"][name]["mean"], "Current mean": comparison["current_summary"][name]["mean"], "Mean change": values["mean_change"], "Changed pixels (%)": values["changed_percent_of_valid_pixels"], "Changed pixels": values["changed_pixels"]})
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
                st.info(comparison["warning"])
                from redeye_object_store import ObjectStore
                try:
                    object_store = ObjectStore()
                    if object_store.backend != "s3":
                        st.warning("Raster artifacts are currently on local disk. For durable shared storage and scheduled processing, run the PostGIS + MinIO Docker deployment.")
                    st.download_button("Download spectral report (JSON)", object_store.get_bytes(result["stored_result"]), "redeye-spectral-analysis.json", "application/json")
                    d1, d2 = st.columns(2)
                    d1.download_button("Download reference GeoTIFF", object_store.get_bytes(result["previous_object"]), "redeye-reference-multispectral.tif", "image/tiff")
                    d2.download_button("Download current GeoTIFF", object_store.get_bytes(result["current_object"]), "redeye-current-multispectral.tif", "image/tiff")
                    st.download_button("Download NDVI / NDWI / NDBI change GeoTIFF", object_store.get_bytes(result["change_object"]), "redeye-spectral-change.tif", "image/tiff")
                except Exception as exc:
                    st.caption(f"Raster products were saved but are unavailable for download in this session: {type(exc).__name__}.")
                st.caption(f"Saved product ID: {result['raster_product_id']} · {result['saved_observations']} metric observations persisted.")
            history = storage.list_raster_products(raster_asset["id"], limit=20)
            if history:
                st.markdown("### Stored raster analysis history")
                st.dataframe(pd.DataFrame([{"Observed": row["observed_at"], "Reference": row["reference_at"], "Product": row["product_type"], "Created": row["created_at"], "Product ID": row["id"]} for row in history]), use_container_width=True, hide_index=True)
        else:
            st.info("Register an asset before running satellite raster analysis.")

    provenance = st.session_state.get("auto_comparison_provenance")
    if provenance:
        st.markdown("**Automatic retrieval provenance**")
        st.write(f"Asset: {provenance['asset']} · Provider: {provenance['provider']}")
        st.json({"older_observation": provenance["older"], "newer_observation": provenance["newer"]})

    st.divider()
    with st.expander("Manual image upload (fallback)", expanded=False):
        st.caption("Use this only when you already have imagery from another provider or need to test the comparison engine.")
        col_old, col_new = st.columns(2)
        with col_old:
            old_file = st.file_uploader("Older image", type=["png", "jpg", "jpeg", "tif", "tiff"], key="compare_old")
        with col_new:
            new_file = st.file_uploader("Newer image", type=["png", "jpg", "jpeg", "tif", "tiff"], key="compare_new")
        manual_threshold = st.slider("Manual comparison sensitivity", 5, 100, 30, key="manual_compare_threshold")
        align_images = st.checkbox("Correct small image shifts", value=True)
        if st.button("Compare uploaded images", disabled=not (old_file and new_file)):
            try:
                old_pixels = image_compare.decode_image(old_file)
                new_pixels = image_compare.decode_image(new_file)
                result = image_compare.compare_images(old_pixels, new_pixels, manual_threshold, align_images)
                st.session_state["image_comparison_result"] = result
                st.session_state.pop("auto_comparison_provenance", None)
                st.success("Image comparison complete.")
            except Exception as exc:
                st.error(f"Could not compare these images: {exc}")

    result = st.session_state.get("image_comparison_result")
    if result:
        m1, m2, m3 = st.columns(3)
        m1.metric("Pixels flagged as changed", f"{result['changed_percent']:.2f}%")
        m2.metric("Changed pixels", f"{result['changed_pixels']:,}")
        m3.metric("Mean pixel difference", f"{result['mean_difference']:.1f} / 255")
        if result["alignment_score"] is not None:
            st.caption(f"Image alignment correlation score: {result['alignment_score']:.3f}")
        else:
            st.caption("Automatic alignment did not converge; comparison used the original framing.")
        st.markdown("**Comparison outputs**")
        v1, v2 = st.columns(2)
        v1.image(result["old"], caption="Older image", use_container_width=True)
        v2.image(result["new_aligned"], caption="Newer image (aligned)", use_container_width=True)
        v3, v4 = st.columns(2)
        v3.image(result["highlight"], caption="Changed pixels highlighted in red", use_container_width=True)
        v4.image(result["difference"], caption="Pixel-difference intensity (contrast enhanced)", use_container_width=True)
        st.image(result["overlay"], caption="50/50 image overlay", use_container_width=True)
        highlight_buffer = BytesIO()
        Image.fromarray(result["highlight"]).save(highlight_buffer, format="PNG")
        st.download_button(
            "Download change-highlight image", data=highlight_buffer.getvalue(),
            file_name="red-eye-change-highlight.png", mime="image/png",
        )
    st.caption(
        "Changed-pixel percentage is not automatically a percentage of real facility land area "
        "or proof of operational change. Ground-area measurement requires georeferenced imagery "
        "and suitable map-projection handling."
    )


elif page == "Satellite intelligence":
    st.subheader("Satellite imagery discovery")
    st.write("Discover public satellite scenes, retrieve Sentinel-2 multispectral mosaics, mask invalid/cloud pixels and calculate reproducible two-date spectral change indicators.")
    if not assets:
        st.info("Register an asset first.")
    else:
        selected_label = st.selectbox("Monitored asset", [asset_label(a) for a in assets])
        selected_asset = next(a for a in assets if asset_label(a) == selected_label)
        collection_label = st.selectbox("Satellite dataset", list(imagery.COLLECTIONS))
        collection_id = imagery.COLLECTIONS[collection_label]
        col_a, col_b, col_c = st.columns(3)
        with col_a:
            start_date = st.date_input("From", value=date.today() - timedelta(days=90), max_value=date.today())
        with col_b:
            end_date = st.date_input("To", value=date.today(), max_value=date.today())
        with col_c:
            radius_km = st.number_input("Search radius (km)", min_value=1, max_value=100, value=5)
        col_d, col_e = st.columns(2)
        with col_d:
            max_cloud = st.slider("Maximum cloud cover (%)", 0, 100, 40)
        with col_e:
            result_limit = st.selectbox("Maximum scenes", [10, 20, 30, 50, 100], index=2)
        search_clicked = st.button("Search Sentinel-2 archive", type="primary")
        if search_clicked:
            if start_date > end_date:
                st.error("The start date must be on or before the end date.")
            else:
                with st.spinner("Searching the public satellite catalogue…"):
                    try:
                        result = imagery.search_catalogue(
                            selected_asset["latitude"], selected_asset["longitude"],
                            radius_km, start_date, end_date, collection_id, max_cloud, result_limit,
                        )
                        saved_ids = storage.save_scenes(selected_asset["id"], result["items"])
                        st.session_state["last_stac_asset"] = selected_asset["id"]
                        st.session_state["last_stac_items"] = result["items"]
                        st.session_state["last_stac_bbox"] = result["bbox"]
                        st.success(
                            f"{collection_label}: catalogue returned {result['returned']} scene(s); "
                            f"{len(result['items'])} met the cloud-cover filter. "
                            f"{len(saved_ids)} scene record(s) saved."
                        )
                    except Exception as exc:
                        st.error(f"Satellite catalogue search failed: {exc}")
                        st.caption("The catalogue is a public best-effort service. Try again later or narrow the date range.")

        if st.session_state.get("last_stac_asset") == selected_asset["id"]:
            items = st.session_state.get("last_stac_items", [])
            if items:
                summaries = [imagery.scene_summary(item) for item in items]
                table = pd.DataFrame(summaries)
                display_cols = [c for c in ["Scene ID", "Acquired (UTC)", "Cloud cover (%)", "Platform", "Instrument", "Processing baseline"] if c in table]
                st.dataframe(table[display_cols], use_container_width=True, hide_index=True)
                for idx, item in enumerate(items):
                    summary = summaries[idx]
                    acquired = summary.get("Acquired (UTC)") or "Acquisition time unavailable"
                    cloud = summary.get("Cloud cover (%)")
                    cloud_text = f"{cloud:.1f}%" if isinstance(cloud, (int, float)) else "not reported"
                    with st.expander(f"{acquired} · cloud {cloud_text} · {item.get('id','')}"):
                        assets_found = item.get("assets") or {}
                        thumbnail = summary.get("Thumbnail")
                        if thumbnail:
                            st.image(thumbnail, caption="Catalogue thumbnail (if provided by source)")
                        st.write("**Scene metadata**")
                        st.json(item.get("properties") or {})
                        links = []
                        for key in ["visual", "red", "green", "blue", "nir", "scl", "thumbnail"]:
                            href = (assets_found.get(key) or {}).get("href")
                            if href:
                                links.append((key, href))
                        for key, href in links:
                            st.markdown(f"- [{key} asset]({href})")
                        self_link = summary.get("STAC item")
                        if self_link:
                            st.markdown(f"[Open STAC item metadata]({self_link})")
                st.caption("Cloud cover is scene-level metadata, not a guarantee that the asset itself is cloud-free. Scene footprints may only partially cover the search area.")
            else:
                st.info("No matching scenes were returned for this asset, date range and cloud threshold.")
        else:
            st.info("Run a catalogue search to discover imagery for this facility.")

    if assets:
        st.divider()
        st.markdown("### Automated multispectral change analysis")
        st.caption("Retrieves multi-band Sentinel-2 imagery from public Earth Search COGs or optional Sentinel Hub mosaics, applies cloud/quality masks, calculates NDVI/NDWI/NDBI and stores georeferenced raster artifacts plus an analysis report.")
        raster_col_a, raster_col_b, raster_col_c = st.columns(3)
        with raster_col_a:
            raster_reference_days = st.selectbox("Reference interval", [15, 30, 60, 90], index=1, key="raster_reference_days")
        with raster_col_b:
            raster_radius = st.number_input("Raster area radius (km)", min_value=0.5, max_value=20.0, value=3.0, step=0.5, key="raster_radius")
        with raster_col_c:
            raster_resolution = st.selectbox("Raster resolution", [256, 512, 768, 1024], index=1, key="raster_resolution")
        hub_ids = secrets_manager.get_secret_values("SENTINEL_HUB_CLIENT_ID")
        hub_secrets = secrets_manager.get_secret_values("SENTINEL_HUB_CLIENT_SECRET")
        if not hub_ids or not hub_secrets:
            st.info("Sentinel Hub is optional. RED EYE can retrieve public Sentinel-2 Cloud-Optimized GeoTIFF bands directly from Earth Search without an API key.")
            if st.button("Automatically compare latest public satellite scenes", type="primary", use_container_width=True):
                try:
                    import redeye_raster_pipeline
                    from redeye_object_store import ObjectStore
                    with st.spinner("Searching public satellite archive, downloading COG bands, masking QA pixels and comparing the latest two dates…"):
                        public_search = imagery.search_catalogue(
                            selected_asset["latitude"], selected_asset["longitude"],
                            raster_radius, date.today() - timedelta(days=365), date.today(),
                            collection="sentinel-2-l2a", max_cloud=max_cloud, limit=100,
                        )
                        public_items = sorted(public_search["items"],
                            key=lambda item: (item.get("properties") or {}).get("datetime") or "")
                        storage.save_scenes(selected_asset["id"], public_items)
                        if len(public_items) < 2:
                            raise RuntimeError("Fewer than two public Sentinel-2 scenes were found for this area.")
                        latest_item = public_items[-1]
                        latest_day = date.fromisoformat((latest_item.get("properties") or {})["datetime"][:10])
                        target_day = latest_day - timedelta(days=raster_reference_days)
                        older_items = []
                        for item in public_items[:-1]:
                            stamp = (item.get("properties") or {}).get("datetime")
                            if stamp:
                                item_day = date.fromisoformat(stamp[:10])
                                if (latest_day - item_day).days >= 7:
                                    older_items.append((item, item_day))
                        if not older_items:
                            raise RuntimeError("No sufficiently separated reference scene was found.")
                        reference_item, reference_day = min(
                            older_items, key=lambda pair: abs((pair[1] - target_day).days))
                        bbox = imagery.point_buffer_bbox(
                            selected_asset["latitude"], selected_asset["longitude"], raster_radius)
                        public_result = redeye_raster_pipeline.collect_stac_pair(
                            selected_asset, reference_item, latest_item, bbox, storage,
                            object_store=ObjectStore(), width=raster_resolution, height=raster_resolution,
                            threshold=0.15,
                        )
                        public_result["reference_date"] = reference_day.isoformat()
                        public_result["current_date"] = latest_day.isoformat()
                        st.session_state["last_raster_result"] = public_result
                        st.success("Public satellite raster comparison completed and artifacts stored.")
                except Exception as exc:
                    st.error(f"Public satellite raster comparison failed: {type(exc).__name__}: {exc}")
        else:
            if st.button("Acquire imagery and calculate spectral change", type="primary", use_container_width=True):
                try:
                    import redeye_raster_pipeline
                    from redeye_object_store import ObjectStore
                    with st.spinner("Authenticating, acquiring two satellite mosaics, masking clouds and calculating spectral indicators…"):
                        raster_result = redeye_raster_pipeline.collect_raster_change(
                            selected_asset, secrets_manager, storage, object_store=ObjectStore(),
                            reference_days=raster_reference_days, radius_km=raster_radius,
                            width=raster_resolution, height=raster_resolution,
                        )
                    st.session_state["last_raster_result"] = raster_result
                    st.success("Multispectral comparison completed and artifacts stored.")
                except Exception as exc:
                    st.error(f"Multispectral acquisition failed: {type(exc).__name__}: {exc}")
                    st.caption("Check Sentinel Hub credentials, account processing entitlement, available imagery and object-storage configuration.")
            latest_raster = st.session_state.get("last_raster_result")
            if latest_raster and latest_raster.get("asset") == selected_asset["name"]:
                st.caption(f"Reference: {latest_raster['reference_date']} · Current: {latest_raster['current_date']}")
                for index_name, label in [("NDVI", "Vegetation"), ("NDWI", "Water"), ("NDBI", "Built-up")]:
                    item = latest_raster["comparison"]["comparisons"][index_name]
                    st.metric(f"{label} pixels changed", f"{item['changed_percent_of_valid_pixels']:.2f}%",
                              help=f"{item['changed_pixels']:,} of {item['valid_pixels']:,} common valid pixels crossed the configured spectral threshold.")
                st.info(latest_raster["comparison"]["warning"])
            raster_history = storage.list_raster_products(selected_asset["id"], limit=20)
            if raster_history:
                st.markdown("**Stored raster analysis history**")
                st.dataframe(pd.DataFrame([{
                    "Current date": item["observed_at"], "Reference date": item["reference_at"],
                    "Product": item["product_type"], "Storage": item["backend"],
                    "Created": item["created_at"], "Product ID": item["id"],
                } for item in raster_history]), use_container_width=True, hide_index=True)
                chosen_product = st.selectbox(
                    "Retrieve stored raster artifacts", raster_history,
                    format_func=lambda item: f"{item['observed_at']} vs {item['reference_at']} · {item['id'][:8]}",
                    key="raster_artifact_choice",
                )
                if st.button("Prepare selected artifact downloads", key="prepare_raster_downloads"):
                    try:
                        from redeye_object_store import ObjectStore
                        artifact_store = ObjectStore()
                        artifact_metadata = chosen_product["metadata"]
                        prepared = {"product_id": chosen_product["id"]}
                        for artifact_key in ("stored_result", "current_object", "reference_object"):
                            artifact_ref = artifact_metadata.get(artifact_key)
                            if artifact_ref:
                                prepared[artifact_key] = artifact_store.get_bytes(artifact_ref)
                        st.session_state["prepared_raster_downloads"] = prepared
                    except Exception as exc:
                        st.warning(f"Stored artifact retrieval unavailable: {type(exc).__name__}: {exc}")
                prepared = st.session_state.get("prepared_raster_downloads", {})
                if prepared.get("product_id") == chosen_product["id"]:
                    if prepared.get("stored_result"):
                        st.download_button("Download multispectral change report (JSON)",
                            prepared["stored_result"],
                            f"redeye-{selected_asset['id']}-{chosen_product['observed_at']}.json",
                            "application/json")
                    col_current, col_reference = st.columns(2)
                    with col_current:
                        if prepared.get("current_object"):
                            st.download_button("Download current multispectral GeoTIFF",
                                prepared["current_object"],
                                f"redeye-{selected_asset['id']}-current.tif", "image/tiff")
                    with col_reference:
                        if prepared.get("reference_object"):
                            st.download_button("Download reference multispectral GeoTIFF",
                                prepared["reference_object"],
                                f"redeye-{selected_asset['id']}-reference.tif", "image/tiff")

    
        st.divider()
    st.markdown("**Historical scene archive**")
    saved_scenes = storage.list_scenes()
    if saved_scenes:
        scene_df = pd.DataFrame(saved_scenes)
        show = [c for c in ["asset_name", "collection", "acquired_at", "cloud_cover", "item_url"] if c in scene_df]
        st.dataframe(scene_df[show], use_container_width=True, hide_index=True)
        st.download_button("Export scene catalogue CSV", scene_df.to_csv(index=False).encode("utf-8"), "red-eye-satellite-scenes.csv", "text/csv")
    else:
        st.caption("No satellite scenes have been catalogued yet.")

elif page == "Evidence & observations":
    st.subheader("Evidence and observation log")
    st.write("Record what was observed, when, from which source, and how confident the assessment is. Keep observable evidence separate from interpretation.")
    if not assets:
        st.info("Register an asset before adding observations.")
    else:
        with st.form("observation_form", clear_on_submit=True):
            chosen = st.selectbox("Asset", [asset_label(a) for a in assets])
            selected = next(a for a in assets if asset_label(a) == chosen)
            observed_on = st.date_input("Observation date", value=date.today())
            source = st.selectbox("Evidence source", ["Satellite imagery", "AIS / vessel data", "Public company / facility data", "Government / statistical dataset", "Other"])
            observation_type = st.selectbox("Observation type", ["Baseline established", "Visible site change", "Activity estimate", "Infrastructure change", "Anomaly for review", "Other"])
            finding = st.text_area("Finding", placeholder="Describe the observable evidence. Do not state an inference as a confirmed fact.")
            confidence = st.select_slider("Assessment confidence", options=["Low", "Medium", "High"])
            source_reference = st.text_input("Source reference / URL", placeholder="Dataset, image ID, timestamp or public URL")
            save = st.form_submit_button("Save evidence record", type="primary")
            if save:
                if not finding.strip():
                    st.error("Enter an observation before saving.")
                else:
                    storage.add_observation({
                        "asset_id": selected["id"], "observed_at": observed_on.isoformat(),
                        "source": source, "observation_type": observation_type,
                        "finding": finding.strip(), "confidence": confidence,
                        "source_reference": source_reference.strip(),
                    })
                    st.success("Evidence record saved.")
                    st.rerun()
    records = storage.list_observations()
    if records:
        df = pd.DataFrame(records)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button("Export evidence log CSV", df.to_csv(index=False).encode("utf-8"), "red-eye-evidence.csv", "text/csv")
    else:
        st.info("No evidence records yet.")
    st.caption("An observation is not automatically a verified operational fact. Every assessment should retain its source, timestamp, uncertainty and review status.")


elif page == "Cross-source data":
    import redeye_data as cross_data

    st.subheader("Cross-source data intelligence")
    st.write("Retrieve and retain real observations from weather, mapped infrastructure, economic datasets and live vessel reports. Every record is stored against the selected registered asset with source and timestamp provenance.")
    if not assets:
        st.info("Register an asset with coordinates before retrieving contextual data.")
    else:
        labels = [asset_label(item) for item in assets]
        selected_label = st.selectbox("Monitored asset", labels, key="cross_data_asset")
        selected_asset = next(item for item in assets if asset_label(item) == selected_label)
        radius_km = st.slider("Nearby infrastructure search radius (km)", 0.5, 25.0, 5.0, 0.5)
        weather_days = st.selectbox("Historical weather period", [7, 30, 90, 180], index=1)

        st.markdown("### One-click multi-source collection")
        st.caption("Runs every currently configured and applicable connector for this asset. Each source is isolated, so one provider failure does not stop the others.")
        pipeline_days = st.selectbox("Collection lookback (days)", [7, 30, 90], index=1, key="pipeline_days")
        if st.button("Run complete collection for this asset", type="primary", use_container_width=True):
            try:
                import redeye_pipeline
                with st.spinner("Collecting satellite catalogue, weather, infrastructure and configured economic data…"):
                    pipeline_result = redeye_pipeline.collect_asset(
                        selected_asset, storage, secrets_manager,
                        lookback_days=pipeline_days, radius_km=radius_km,
                    )
                st.session_state["last_pipeline_result"] = pipeline_result
            except Exception as exc:
                st.error(f"Collection pipeline failed: {type(exc).__name__}: {exc}")
        pipeline_result = st.session_state.get("last_pipeline_result")
        if pipeline_result and pipeline_result.get("asset_id") == selected_asset["id"]:
            pc1, pc2, pc3 = st.columns(3)
            pc1.metric("Successful connectors", pipeline_result["successful"])
            pc2.metric("Unavailable connectors", pipeline_result["unavailable"])
            pc3.metric("Not configured", pipeline_result["skipped"])
            st.dataframe(pd.DataFrame(pipeline_result["results"]), use_container_width=True, hide_index=True)

        st.markdown("### Public data — no provider key required")
        c_weather, c_osm = st.columns(2)
        with c_weather:
            if st.button("Retrieve historical weather", type="primary", use_container_width=True):
                try:
                    from datetime import date as _date, timedelta as _timedelta
                    end_day = _date.today() - _timedelta(days=5)
                    start_day = end_day - _timedelta(days=weather_days - 1)
                    with st.spinner("Retrieving Open-Meteo reanalysis…"):
                        result = cross_data.fetch_historical_weather(
                            selected_asset["latitude"], selected_asset["longitude"],
                            start_day, end_day,
                        )
                    count = storage.save_external_observations(
                        selected_asset["id"], result["source"], result["rows"]
                    )
                    st.success(f"Saved {count} weather observations.")
                except Exception as exc:
                    st.error(f"Weather retrieval failed: {type(exc).__name__}: {exc}")
        with c_osm:
            if st.button("Map nearby industrial & transport sites", use_container_width=True):
                try:
                    with st.spinner("Querying OpenStreetMap Overpass…"):
                        result = cross_data.fetch_osm_context(
                            selected_asset["latitude"], selected_asset["longitude"],
                            radius_km * 1000,
                        )
                    from datetime import date as _date
                    feature_rows = [{
                        "observed_at": _date.today().isoformat(),
                        "metric": "mapped_feature", "value": 1.0,
                        "unit": item["category"],
                        "metadata": item,
                    } for item in result["features"]]
                    saved_features = storage.save_external_observations(
                        selected_asset["id"], result["source"], feature_rows
                    )
                    st.session_state["osm_context_result"] = result
                    st.success(f"Retrieved {len(result['features'])} mapped features; saved {saved_features} records.")
                except Exception as exc:
                    st.error(f"OpenStreetMap retrieval failed: {type(exc).__name__}: {exc}")
        osm_result = st.session_state.get("osm_context_result")
        if osm_result:
            st.markdown("**Nearby mapped infrastructure**")
            if osm_result["features"]:
                osm_frame = pd.DataFrame([{
                    "Name": item["name"], "Category": item["category"],
                    "Latitude": item["latitude"], "Longitude": item["longitude"],
                    "OpenStreetMap": item["source_url"],
                } for item in osm_result["features"]])
                st.dataframe(osm_frame, use_container_width=True, hide_index=True)
            else:
                st.info("No matching mapped features were returned for this radius.")
            st.caption("OpenStreetMap coverage is community-mapped and incomplete; absence from the map is not evidence that a facility does not exist.")
        st.divider()
        st.markdown("### Credentialed data providers")
        fred_keys = secrets_manager.get_secret_values("FRED_API_KEY")
        eia_keys = secrets_manager.get_secret_values("EIA_API_KEY")
        ais_keys = secrets_manager.get_secret_values("AISSTREAM_API_KEY")
        st.caption(f"Connected credentials — FRED: {len(fred_keys)} · AISstream: {len(ais_keys)} · Planet: {len(secrets_manager.get_secret_values('PLANET_API_KEY'))} · NASA Earthdata: {len(secrets_manager.get_secret_values('NASA_EARTHDATA_TOKEN'))} · OpenWeather: {len(secrets_manager.get_secret_values('OPENWEATHER_API_KEY'))}. EIA is not connected; Alpha Vantage credentials are also read from the central vault. Keys are never displayed.")
        openweather_keys = secrets_manager.get_secret_values("OPENWEATHER_API_KEY")
        with st.expander("OpenWeather current conditions & 5-day forecast", expanded=bool(openweather_keys)):
            st.caption("Retrieves current weather observations and a 5-day forecast at the registered asset coordinates. Forecast values are stored separately from observed weather.")
            ow_units = st.selectbox("OpenWeather units", ["metric", "imperial", "standard"], index=0, key="ow_units")
            ow_current, ow_forecast = st.columns(2)
            with ow_current:
                if st.button("Retrieve current weather", disabled=not openweather_keys, use_container_width=True):
                    try:
                        result, key_slot = try_provider_credentials(
                            openweather_keys, lambda key: cross_data.fetch_openweather_current(
                                key, selected_asset["latitude"], selected_asset["longitude"], ow_units,
                            ),
                        )
                        saved = storage.save_external_observations(
                            selected_asset["id"], result["source"], result["rows"]
                        )
                        st.success(f"Retrieved and saved {saved} current weather measurements.")
                        if result["metadata"].get("weather"):
                            st.caption(result["metadata"]["weather"])
                    except Exception as exc:
                        st.error(f"OpenWeather current conditions failed: {type(exc).__name__}: {exc}")
            with ow_forecast:
                if st.button("Retrieve 5-day forecast", disabled=not openweather_keys, use_container_width=True):
                    try:
                        result, key_slot = try_provider_credentials(
                            openweather_keys, lambda key: cross_data.fetch_openweather_forecast(
                                key, selected_asset["latitude"], selected_asset["longitude"], ow_units,
                            ),
                        )
                        saved = storage.save_external_observations(
                            selected_asset["id"], result["source"], result["rows"]
                        )
                        st.success(f"Retrieved {result['metadata']['returned_intervals']} forecast intervals and saved {saved} measurements.")
                    except Exception as exc:
                        st.error(f"OpenWeather forecast failed: {type(exc).__name__}: {exc}")
        alpha_keys = secrets_manager.get_secret_values("ALPHAVANTAGE_API_KEY")
        with st.expander("Global commodity price context (Alpha Vantage)", expanded=bool(alpha_keys)):
            st.caption("Retrieves provider-sourced commodity price series. These are market benchmarks, not measurements of a specific facility's production or inventory.")
            commodity = st.selectbox("Commodity series", ["WTI", "BRENT", "NATURAL_GAS", "COPPER", "ALUMINUM", "WHEAT", "CORN", "COTTON", "SUGAR", "COFFEE"])
            commodity_interval = st.selectbox("Commodity frequency", ["monthly", "weekly", "daily"], index=0)
            if st.button("Retrieve commodity prices", disabled=not alpha_keys):
                try:
                    result, key_slot = try_provider_credentials(
                        alpha_keys, lambda key: cross_data.fetch_alpha_vantage_commodity(
                            key, commodity, commodity_interval,
                        ),
                    )
                    count = storage.save_external_observations(
                        selected_asset["id"], result["source"], result["rows"]
                    )
                    st.success(f"Retrieved and stored {count} {commodity} price observations.")
                except Exception as exc:
                    st.error(f"Alpha Vantage retrieval failed: {type(exc).__name__}: {exc}")
        with st.expander("Federal Reserve economic series (FRED)", expanded=bool(fred_keys)):
            fred_series = st.text_input("FRED series ID", value="DCOILWTICO", help="Default: daily Cushing, Oklahoma WTI spot price; FRED series are context, not local facility measurements.")
            if st.button("Retrieve FRED series", disabled=not fred_keys):
                try:
                    from datetime import date as _date, timedelta as _timedelta
                    result, key_slot = try_provider_credentials(
                        fred_keys, lambda key: cross_data.fetch_fred_observations(
                            key, fred_series,
                            _date.today() - _timedelta(days=365), _date.today(),
                        ),
                    )
                    count = storage.save_external_observations(
                        selected_asset["id"], result["source"], result["rows"]
                    )
                    st.success(f"Retrieved and stored {count} FRED observations for {fred_series.upper()}.")
                except Exception as exc:
                    st.error(f"FRED retrieval failed: {type(exc).__name__}: {exc}")
        with st.expander("EIA energy statistics", expanded=False):
            if not eia_keys:
                st.info("Unavailable — no EIA API key is configured. RED EYE will not request EIA data or count this provider as connected. Other market sources may still provide relevant benchmarks.")
            else:
                st.caption("EIA access is configured. Requests below retrieve US energy statistics; coverage depends on the selected series and provider availability.")
                eia_state = st.text_input("US state code (or US aggregate)", value="US", max_chars=2).upper()
                eia_sector = st.selectbox("Electricity sector", ["IND", "COM", "RES", "ALL"], index=0)
                eia_oil_series = st.selectbox(
                    "Petroleum benchmark series",
                    ["PET.RWTC.D", "PET.RBRTE.D"],
                    format_func=lambda value: "WTI Cushing spot price" if value == "PET.RWTC.D" else "Brent Europe spot price",
                )
                if st.button("Retrieve EIA petroleum benchmark", disabled=not eia_keys):
                    try:
                        result, key_slot = try_provider_credentials(
                            eia_keys, lambda key: cross_data.fetch_eia_series(key, eia_oil_series),
                        )
                        count = storage.save_external_observations(
                            selected_asset["id"], result["source"], result["rows"]
                        )
                        st.success(f"Retrieved and stored {count} EIA petroleum price observations.")
                    except Exception as exc:
                        st.error(f"EIA petroleum retrieval failed: {type(exc).__name__}: {exc}")
                if st.button("Retrieve EIA electricity data", disabled=not eia_keys):
                    try:
                        result, key_slot = try_provider_credentials(
                            eia_keys, lambda key: cross_data.fetch_eia_electricity(key, eia_state, eia_sector),
                        )
                        count = storage.save_external_observations(
                            selected_asset["id"], result["source"], result["rows"]
                        )
                        st.success(f"Retrieved and stored {count} EIA observations.")
                    except Exception as exc:
                        st.error(f"EIA retrieval failed: {type(exc).__name__}: {exc}")
        planet_keys = secrets_manager.get_secret_values("PLANET_API_KEY")
        earthdata_tokens = secrets_manager.get_secret_values("NASA_EARTHDATA_TOKEN")
        with st.expander("Planet commercial satellite catalogue", expanded=bool(planet_keys)):
            st.caption("Searches PlanetScope scene metadata for the selected asset. Imagery access, downloads and ordering depend on your Planet subscription and permissions.")
            planet_days = st.selectbox("Planet search history (days)", [7, 30, 90, 180], index=1)
            planet_cloud = st.slider("Planet maximum cloud cover (%)", 0, 100, 40)
            if st.button("Search Planet imagery catalogue", disabled=not planet_keys):
                try:
                    from datetime import date as _date, timedelta as _timedelta
                    bbox = imagery.point_buffer_bbox(
                        selected_asset["latitude"], selected_asset["longitude"], radius_km
                    )
                    start = _date.today() - _timedelta(days=planet_days)
                    end = _date.today()
                    with st.spinner("Searching Planet PSScene catalogue…"):
                        result, key_slot = try_provider_credentials(
                            planet_keys, lambda key: cross_data.search_planet_scenes(
                                key, bbox, start, end, planet_cloud,
                            ),
                        )
                    planet_rows = []
                    for item in result["items"]:
                        props = item.get("properties") or {}
                        acquired = props.get("acquired") or props.get("published")
                        if acquired:
                            planet_rows.append({
                                "observed_at": acquired, "metric": "planet_scene",
                                "value": 1.0, "unit": "scene",
                                "metadata": {
                                    "scene_id": item.get("id"),
                                    "cloud_cover": props.get("cloud_cover"),
                                    "gsd": props.get("gsd"),
                                    "satellite_id": props.get("satellite_id"),
                                    "quality_category": props.get("quality_category"),
                                    "thumbnail": (item.get("_links") or {}).get("thumbnail"),
                                    "assets_link": (item.get("_links") or {}).get("assets"),
                                    "geometry": item.get("geometry"),
                                },
                            })
                    saved = storage.save_external_observations(
                        selected_asset["id"], result["source"], planet_rows
                    )
                    st.session_state["planet_items_asset_id"] = selected_asset["id"]
                    st.session_state["planet_items"] = result["items"]
                    st.success(f"Found {len(result['items'])} Planet scenes; saved {saved} scene records.")
                    if result["items"]:
                        st.dataframe(pd.DataFrame([{
                            "Scene ID": item.get("id"),
                            "Acquired": (item.get("properties") or {}).get("acquired"),
                            "Cloud (%)": round(float((item.get("properties") or {}).get("cloud_cover", 0)) * 100, 1)
                                if (item.get("properties") or {}).get("cloud_cover") is not None else None,
                            "GSD (m)": (item.get("properties") or {}).get("gsd"),
                            "Thumbnail": (item.get("_links") or {}).get("thumbnail"),
                        } for item in result["items"]]), use_container_width=True, hide_index=True)
                    preview_items = [
                        item for item in result["items"]
                        if (item.get("_links") or {}).get("thumbnail")
                    ][:3]
                    if preview_items:
                        st.markdown("**Authenticated Planet scene previews**")
                        preview_columns = st.columns(len(preview_items))
                        for preview_index, (preview_column, scene) in enumerate(zip(preview_columns, preview_items)):
                            thumbnail_url = (scene.get("_links") or {}).get("thumbnail")
                            try:
                                preview_bytes, _ = try_provider_credentials(
                                    planet_keys,
                                    lambda key: cross_data.fetch_planet_thumbnail(key, thumbnail_url, 512),
                                )
                                with preview_column:
                                    st.image(
                                        preview_bytes,
                                        caption=f"{scene.get('id', 'Planet scene')} · {(scene.get('properties') or {}).get('acquired', 'date unknown')}",
                                        use_container_width=True,
                                    )
                            except Exception as preview_error:
                                with preview_column:
                                    st.caption(f"Preview unavailable: {type(preview_error).__name__}")
                except Exception as exc:
                    st.error(f"Planet catalogue search failed: {type(exc).__name__}: {exc}")
            if st.session_state.get("planet_items_asset_id") == selected_asset["id"]:
                saved_planet_items = st.session_state.get("planet_items", [])
                if saved_planet_items:
                    st.markdown("**Planet asset access and entitlement check**")
                    scene_options = {
                        f"{item.get('id')} · {(item.get('properties') or {}).get('acquired', 'date unknown')}": item
                        for item in saved_planet_items
                    }
                    chosen_scene_label = st.selectbox(
                        "Planet scene to inspect", list(scene_options),
                        key=f"planet_asset_scene_{selected_asset['id']}",
                    )
                    if st.button("Check available Planet downloads", use_container_width=True):
                        chosen_scene = scene_options[chosen_scene_label]
                        try:
                            asset_info, _ = try_provider_credentials(
                                planet_keys,
                                lambda key: cross_data.get_planet_item_assets(
                                    key, chosen_scene.get("id"), "PSScene",
                                ),
                            )
                            if asset_info["assets"]:
                                st.dataframe(pd.DataFrame([{
                                    "Asset product": item["asset_type"],
                                    "Status": item["status"],
                                    "Activation supported": item["has_activation_link"],
                                    "Download ready": item["download_ready"],
                                } for item in asset_info["assets"]]), use_container_width=True, hide_index=True)
                                st.caption("This checks what your Planet account can access. It does not activate or download paid imagery, and it does not consume download quota.")
                            else:
                                st.info("Planet returned no asset products for this scene.")
                        except Exception as asset_error:
                            st.error(f"Planet asset lookup failed: {type(asset_error).__name__}")
        with st.expander("NASA Earthdata / CMR satellite granules", expanded=bool(earthdata_tokens)):
            st.caption("Searches NASA's Common Metadata Repository for HLS Landsat or Sentinel-derived granules. This retrieves catalogue metadata; download access remains subject to NASA Earthdata permissions.")
            cmr_collection = st.selectbox("NASA HLS collection", ["HLSL30", "HLSS30"])
            cmr_days = st.selectbox("NASA CMR search history (days)", [7, 30, 90, 180], index=1)
            if st.button("Search NASA Earthdata granules", disabled=not earthdata_tokens):
                try:
                    from datetime import date as _date, timedelta as _timedelta
                    bbox = imagery.point_buffer_bbox(
                        selected_asset["latitude"], selected_asset["longitude"], radius_km
                    )
                    end = _date.today()
                    start = end - _timedelta(days=cmr_days)
                    with st.spinner("Searching NASA CMR…"):
                        result, key_slot = try_provider_credentials(
                            earthdata_tokens, lambda key: cross_data.search_nasa_cmr_granules(
                                key, bbox, start, end, cmr_collection,
                            ),
                        )
                    cmr_rows = [{
                        "observed_at": item.get("time_start") or start.isoformat(),
                        "metric": "nasa_hls_granule", "value": 1.0, "unit": "granule",
                        "metadata": {
                            "granule_id": item.get("producer_granule_id"),
                            "collection": cmr_collection,
                            "cloud_cover": item.get("cloud_cover"),
                            "links": item.get("links"),
                        },
                    } for item in result["items"]]
                    saved = storage.save_external_observations(
                        selected_asset["id"], result["source"], cmr_rows
                    )
                    st.success(f"Found {len(result['items'])} NASA granules; saved {saved} metadata records.")
                    if result["items"]:
                        st.dataframe(pd.DataFrame([{
                            "Granule": item.get("producer_granule_id"),
                            "Start": item.get("time_start"),
                            "Cloud cover": item.get("cloud_cover"),
                        } for item in result["items"]]), use_container_width=True, hide_index=True)
                except Exception as exc:
                    st.error(f"NASA CMR search failed: {type(exc).__name__}: {exc}")
        with st.expander("AISstream live vessel snapshot", expanded=bool(ais_keys)):
            st.caption("Captures a short live AIS sample around the asset. Requires an AISstream key and is not a historical or complete vessel archive.")
            capture_seconds = st.slider("Capture duration (seconds)", 3, 30, 8)
            if st.button("Capture nearby vessel reports", disabled=not ais_keys):
                try:
                    vessel_bbox = imagery.point_buffer_bbox(
                        selected_asset["latitude"], selected_asset["longitude"], radius_km
                    )
                    with st.spinner("Connecting to AISstream live feed…"):
                        result, key_slot = try_provider_credentials(
                            ais_keys, lambda key: cross_data.fetch_aisstream_snapshot(
                                key, vessel_bbox, capture_seconds,
                            ),
                        )
                    count = storage.save_external_observations(
                        selected_asset["id"], result["source"], result["rows"]
                    )
                    st.success(f"Captured and stored {count} AIS position reports.")
                    st.json(result["metadata"])
                except Exception as exc:
                    st.error(f"AISstream capture failed: {type(exc).__name__}: {exc}")
        st.divider()
        st.markdown("### Stored cross-source observations")
        stored = storage.list_external_observations(selected_asset["id"], limit=1000)
        if stored:
            st.markdown("**Statistical anomaly screening**")
            import redeye_analytics as analytics
            grouped = {}
            for record in stored:
                key = (record["source"], record["metric"], record["unit"])
                grouped.setdefault(key, []).append(record)
            anomaly_rows = []
            for (source_name, metric_name, unit_name), records in grouped.items():
                ordered = sorted(records, key=lambda item: item["observed_at"])
                scored = analytics.score_series([item["value"] for item in ordered])
                if scored["ready"]:
                    anomaly_rows.append({
                        "Source": source_name, "Metric": metric_name, "Unit": unit_name,
                        "Latest": scored["latest_value"],
                        "Baseline median": scored["baseline_median"],
                        "Robust z-score": scored["robust_z_score"],
                        "Deviation (%)": scored["percent_from_baseline"],
                        "Assessment": scored["status"],
                    })
            if anomaly_rows:
                st.dataframe(pd.DataFrame(anomaly_rows), use_container_width=True, hide_index=True)
            else:
                st.caption("Not enough historical observations yet. Statistical scoring starts after at least six valid points per source/metric/unit series.")
            display = pd.DataFrame([{
                "Source": row["source"], "Observed": row["observed_at"],
                "Metric": row["metric"], "Value": row["value"], "Unit": row["unit"],
                "Metadata": json.dumps(row["metadata"], ensure_ascii=False)[:300],
            } for row in stored])
            st.dataframe(display, use_container_width=True, hide_index=True)
            st.download_button(
                "Export cross-source observations CSV",
                display.to_csv(index=False).encode("utf-8"),
                "red-eye-cross-source-observations.csv", "text/csv",
            )
        else:
            st.info("No cross-source observations saved for this asset yet.")

elif page == "Alert centre":
    st.subheader("RED EYE · Alert centre")
    st.write("Review candidate statistical deviations recorded from asset intelligence reports. Alerts are deduplicated and remain linked to their source series and baseline.")
    alert_filter = st.selectbox("Alert status", ["OPEN", "REVIEWED", "DISMISSED", "ALL"])
    alert_rows = storage.list_alerts(status=None if alert_filter == "ALL" else alert_filter, limit=1000)
    if alert_rows:
        alert_frame = pd.DataFrame([{
            "Asset": row["asset_name"], "Severity": row["severity"],
            "Source": row["source"], "Metric": row["metric"],
            "Detected at": row["detected_at"], "Current": row["current_value"],
            "Baseline": row["baseline_value"], "Robust z": row["robust_z_score"],
            "Status": row["status"], "Alert ID": row["id"],
        } for row in alert_rows])
        st.dataframe(alert_frame, use_container_width=True, hide_index=True)
        selected_alert = st.selectbox(
            "Select an alert to update",
            [row["id"] for row in alert_rows],
            format_func=lambda alert_id: next(
                f"{row['asset_name']} · {row['metric']} · {row['detected_at']}"
                for row in alert_rows if row["id"] == alert_id
            ),
        )
        status_choice = st.selectbox("New alert status", ["REVIEWED", "DISMISSED", "OPEN"])
        if st.button("Update alert status"):
            if storage.update_alert_status(selected_alert, status_choice):
                st.success("Alert status updated.")
                st.rerun()
    else:
        st.info("No alerts match this filter. Generate an intelligence report after enough observations have accumulated.")

elif page == "Portfolio intelligence":
    import redeye_portfolio_intelligence as portfolio_engine
    from collections import Counter

    st.markdown("""
    <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:18px;flex-wrap:wrap;margin:4px 0 18px 0">
      <div>
        <div style="font-size:11px;letter-spacing:.22em;color:#9eb4ca;font-weight:700">RED EYE / GLOBAL OPERATIONS</div>
        <div style="font-size:34px;line-height:1.08;font-weight:800;letter-spacing:-1.6px;color:#f1f6ff;margin-top:7px">Portfolio intelligence</div>
        <div style="color:#9aabc0;font-size:14px;margin-top:8px">A live evidence desk across commercial, industrial, maritime, environmental and economic systems.</div>
      </div>
      <div style="padding:10px 14px;border:1px solid #344761;border-radius:12px;background:linear-gradient(145deg,#17263b,#0d1727);color:#c6f36a;font-size:11px;letter-spacing:.13em;font-weight:700">EVIDENCE-LED · MULTI-SECTOR</div>
    </div>
    """, unsafe_allow_html=True)

    if not assets:
        st.info("The portfolio is waiting for its first monitored targets. Starter assets are normally seeded automatically.")
    else:
        with st.spinner("Building portfolio evidence picture…"):
            external_by_asset, scenes_by_asset, notes_by_asset, alerts_by_asset = {}, {}, {}, {}
            for item in assets:
                aid = item["id"]
                external_by_asset[aid] = storage.list_external_observations(asset_id=aid, limit=5000)
                scenes_by_asset[aid] = storage.list_scenes(asset_id=aid, limit=2000)
                notes_by_asset[aid] = storage.list_observations(asset_id=aid)
                alerts_by_asset[aid] = storage.list_alerts(asset_id=aid, limit=1000)
            portfolio = portfolio_engine.build_portfolio_brief(
                assets, external_by_asset, scenes_by_asset, notes_by_asset, alerts_by_asset,
            )

        summary = portfolio["portfolio"]
        external_records = [r for rows in external_by_asset.values() for r in rows]
        all_scenes = [r for rows in scenes_by_asset.values() for r in rows]
        all_notes = [r for rows in notes_by_asset.values() for r in rows]
        all_alerts = [r for rows in alerts_by_asset.values() for r in rows]
        open_alerts = [r for r in all_alerts if str(r.get("status", "OPEN")).upper() == "OPEN"]
        raster_products = storage.list_raster_products(limit=1000)
        worker_status = storage.get_worker_status()
        source_counts = Counter(str(r.get("source") or "Unknown source") for r in external_records)
        source_rows = [{"Source": k, "Records": v} for k, v in source_counts.most_common()]
        configured = secrets_manager.configured_status()

        # Operational health is deliberately separated from data availability.
        if worker_status and worker_status.get("heartbeat_at"):
            heartbeat = pd.to_datetime(worker_status["heartbeat_at"], utc=True, errors="coerce")
            heartbeat_age = ((pd.Timestamp.now(tz="UTC") - heartbeat).total_seconds() / 3600) if not pd.isna(heartbeat) else None
            worker_live = heartbeat_age is not None and heartbeat_age <= 36 and worker_status.get("status") == "running"
        else:
            heartbeat_age, worker_live = None, False

        kpi = st.columns(5, gap="medium")
        kpi[0].metric("Monitored locations", f"{summary['assets']:,}")
        kpi[1].metric("Evidence-covered", f"{summary['assets_with_evidence']:,}", f"{(summary['assets_with_evidence']/max(1,summary['assets']))*100:.0f}% of portfolio")
        kpi[2].metric("Open review signals", f"{summary['open_candidate_alerts']:,}")
        kpi[3].metric("Satellite products", f"{len(all_scenes)+len(raster_products):,}")
        kpi[4].metric("Stored measurements", f"{len(external_records):,}")

        status_col, freshness_col, quality_col = st.columns([1.05,1.25,1.1], gap="medium")
        with status_col:
            st.markdown("#### Collection engine")
            if worker_live:
                st.success("Background worker heartbeat is current")
            else:
                st.warning("Background worker not confirmed active")
            st.caption("A recent heartbeat confirms the process is alive; it does not guarantee every provider succeeded.")
        with freshness_col:
            st.markdown("#### Latest evidence")
            timestamps = [str(x.get("observed_at") or "") for x in external_records + all_notes]
            timestamps += [str(x.get("acquired_at") or "") for x in all_scenes]
            timestamps = [x for x in timestamps if x]
            st.metric("Latest stored timestamp", max(timestamps)[:19].replace("T"," ") if timestamps else "No records")
            st.caption("Provider timestamps are not all real-time; satellite acquisitions and government series have their own publication cadence.")
        with quality_col:
            mean_quality = round(sum(x["data_quality_percent"] for x in portfolio["review_queue"])/max(1,len(portfolio["review_queue"])))
            st.metric("Mean evidence quality checklist", f"{mean_quality}%")
            st.caption("Checklist completeness, not certainty that an event occurred.")

        st.divider()
        st.markdown("### The portfolio at a glance")
        left, right = st.columns([1.3,1], gap="large")
        with left:
            st.markdown("#### Sector footprint")
            sector_frame = pd.DataFrame(portfolio["sector_coverage"])
            if not sector_frame.empty:
                sector_frame = sector_frame.rename(columns={"sector":"Sector","assets":"Locations","evidence_records":"Evidence records"})
                st.bar_chart(sector_frame.set_index("Sector")[["Locations","Evidence records"]], height=280)
            else:
                st.caption("No sector coverage has been recorded.")
        with right:
            st.markdown("#### Geographic footprint")
            st.caption("All registered and starter targets are plotted on the rotatable globe. Markers locate assets; they do not represent live activity.")
            st.plotly_chart(
                render_asset_map(assets), use_container_width=True,
                config={"displayModeBar": False, "scrollZoom": False, "displaylogo": False},
                key="portfolio_geographic_globe",
            )

        st.divider()
        st.markdown("### Intelligence systems")
        st.caption("This catalogue exposes the capabilities already present in the codebase, including systems that were previously buried in separate workspaces. Status distinguishes stored evidence, configured credentials and authentication-only checks.")
        source_lower = {k.lower():v for k,v in source_counts.items()}
        def source_total(*terms):
            return sum(v for name,v in source_lower.items() if any(term in name for term in terms))
        def credential_count(*names):
            return sum(int(configured.get(name,0)) for name in names)
        capabilities = [
            {"name":"Satellite scene discovery","scope":"Sentinel-2 · Landsat · public STAC catalogue","records":len(all_scenes),"configured":True,"page":"Satellite intelligence","workspace":"Monitor","state":"Evidence stored" if all_scenes else "Ready · awaiting collection"},
            {"name":"Spectral change analysis","scope":"Raster comparison · quality masks · spectral indices","records":len(raster_products),"configured":True,"page":"Satellite intelligence","workspace":"Monitor","state":"Analysis products stored" if raster_products else "Pipeline available · no products yet"},
            {"name":"Sentinel Hub imagery","scope":"OAuth imagery retrieval · two-date facility mosaics","records":0,"configured":credential_count("SENTINEL_HUB_CLIENT_ID","SENTINEL_HUB_CLIENT_SECRET")>0,"page":"Satellite intelligence","workspace":"Monitor","state":"Credentials detected" if credential_count("SENTINEL_HUB_CLIENT_ID","SENTINEL_HUB_CLIENT_SECRET") else "Optional credentials not detected"},
            {"name":"Planet commercial imagery","scope":"Scene catalogue · thumbnails · asset entitlement checks","records":source_total("planet"),"configured":credential_count("PLANET_API_KEY")>0,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("planet") else ("Credential detected" if credential_count("PLANET_API_KEY") else "Optional credentials not detected")},
            {"name":"NASA Earthdata HLS","scope":"Landsat/Sentinel-derived granule metadata search","records":source_total("nasa"),"configured":credential_count("NASA_EARTHDATA_TOKEN")>0,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("nasa") else ("Credential detected" if credential_count("NASA_EARTHDATA_TOKEN") else "Optional credentials not detected")},
            {"name":"NASA POWER climate data","scope":"Daily climate, solar and meteorological context","records":source_total("power"),"configured":True,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("power") else "Public connector ready"},
            {"name":"NASA GIBS global imagery","scope":"Global browse layers for geographic context and visual review","records":0,"configured":True,"page":"Global overview","workspace":"Overview","state":"Browse layers available"},
            {"name":"Raster archive & object storage","scope":"Persisted geospatial products and analysis manifests","records":len(raster_products),"configured":True,"page":"Satellite intelligence","workspace":"Monitor","state":"Products stored" if raster_products else "Storage backend ready"},
            {"name":"Weather & climate context","scope":"Open-Meteo · NASA POWER · OpenWeather conditions and forecast","records":source_total("weather","power","openweather"),"configured":True,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("weather","power","openweather") else "Public connectors ready"},
            {"name":"Infrastructure context","scope":"OpenStreetMap industrial · transport · commercial features","records":source_total("openstreetmap"),"configured":True,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("openstreetmap") else "Public connector ready"},
            {"name":"Maritime intelligence","scope":"AISstream short live vessel snapshots near targets","records":source_total("ais"),"configured":credential_count("AISSTREAM_API_KEY")>0,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("ais") else ("Credential detected" if credential_count("AISSTREAM_API_KEY") else "Optional credentials not detected")},
            {"name":"Economic & commodity context","scope":"FRED · Alpha Vantage sector-relevant benchmarks; EIA not connected","records":source_total("fred","alpha"),"configured":credential_count("FRED_API_KEY","ALPHAVANTAGE_API_KEY")>0,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("fred","alpha") else ("Connected sources ready" if credential_count("FRED_API_KEY","ALPHAVANTAGE_API_KEY") else "No market-data credentials detected")},
            {"name":"NASA EPIC global imagery","scope":"Full-Earth-disk planetary context; not facility resolution","records":0,"configured":credential_count("NASA_API_KEY")>0,"page":"API & integrations","workspace":"Intelligence","state":"Credential detected" if credential_count("NASA_API_KEY") else "Optional credentials not detected"},
            {"name":"NASA FIRMS environmental context","scope":"Bounded VIIRS hotspot detections near monitored assets; contextual signal only","records":source_total("firms"),"configured":max(credential_count("MAP_KEY"),credential_count("NASA_FIRMS_MAP_KEY"))>0,"page":"Cross-source data","workspace":"Intelligence","state":"Evidence stored" if source_total("firms") else ("Credential detected · collection ready" if credential_count("MAP_KEY","NASA_FIRMS_MAP_KEY") else "Optional credentials not detected")},
            {"name":"OPIE Earth observation","scope":"Authentication ping only; product ingestion not yet implemented","records":0,"configured":credential_count("OPIE_API_KEY")>0,"page":"API & integrations","workspace":"Intelligence","state":"Auth check available" if credential_count("OPIE_API_KEY") else "Optional credentials not detected"},
            {"name":"Statistical anomaly screening","scope":"Robust baselines · deviations · candidate alerts","records":len(open_alerts),"configured":True,"page":"Alert centre","workspace":"Intelligence","state":"Candidate alerts stored" if open_alerts else "Screening engine available"},
            {"name":"Evidence reports & provenance","scope":"Source coverage · quality checks · anomaly interpretation · exports","records":len(all_notes)+len(external_records),"configured":True,"page":"Intelligence reports","workspace":"Intelligence","state":"Evidence dossiers available" if external_records or all_notes or all_scenes else "Report builder available"},
            {"name":"Image comparison workbench","scope":"Image alignment · pixel difference · change overlays","records":0,"configured":True,"page":"Image comparison","workspace":"Monitor","state":"Available · image pair required"},
            {"name":"Oil market intelligence","scope":"WTI · Brent · spread · price momentum; FRED and Alpha Vantage only (EIA unavailable)","records":source_total("fred","alpha"),"configured":True,"page":"Oil market intelligence","workspace":"Intelligence","state":"Benchmark context stored" if source_total("fred","alpha") else "Analytics workspace available"},
        ]
        cap_cols = st.columns(3, gap="medium")
        for index, item in enumerate(capabilities):
            with cap_cols[index % 3]:
                state_color = "#c6f36a" if ("stored" in item["state"].lower() or "available" in item["state"].lower() or "ready" in item["state"].lower() or "auth check" in item["state"].lower()) else "#f1c27d"
                st.markdown(f"""
                <div style="min-height:145px;padding:16px 17px;margin:0 0 12px 0;border:1px solid #2a3d55;border-radius:15px;background:linear-gradient(145deg,rgba(24,39,61,.96),rgba(12,21,36,.98));box-shadow:0 12px 28px rgba(0,0,0,.17)">
                  <div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start">
                    <div style="font-size:14px;font-weight:750;color:#eef5ff">{item['name']}</div>
                    <div style="font-size:10px;color:{state_color};text-align:right;font-weight:750">{item['state']}</div>
                  </div>
                  <div style="font-size:12px;color:#9aabc0;margin-top:9px;line-height:1.45">{item['scope']}</div>
                  <div style="font-size:11px;color:#c7d5e5;margin-top:12px">Stored records / signals: <b>{item['records']:,}</b></div>
                </div>
                """, unsafe_allow_html=True)
                if st.button("Open module →", key=f"portfolio_cap_{index}", use_container_width=True):
                    st.session_state["requested_workspace"] = item["workspace"]
                    st.session_state["requested_section"] = item["page"]
                    st.rerun()

        st.divider()
        st.markdown("### Analyst review queue")
        st.caption("Prioritises what deserves a closer look from stored alerts and statistical deviations. The index is a workflow triage score—not incident probability, operational risk or company performance.")
        queue = portfolio["review_queue"]
        queue_frame = pd.DataFrame([{
            "Asset": x["asset"], "Sector": x["sector"], "Location": x["location"],
            "Review index": x["review_priority_index"], "Open alerts": x["open_alerts"],
            "Deviations": x["anomalies"], "Quality checklist": f"{x['data_quality_percent']}%",
            "Evidence age (days)": x["evidence_age_days"] if x["evidence_age_days"] is not None else "No evidence",
            "Sources": x["source_count"], "Scenes": x["satellite_scenes"], "Measurements": x["external_records"],
        } for x in queue])
        q1, q2 = st.columns([1,2])
        with q1:
            priority_filter = st.selectbox("Queue filter", ["All locations","Needs review","Evidence gaps"], key="portfolio_queue_filter_v2")
        with q2:
            search_text = st.text_input("Find a location or sector", key="portfolio_search", placeholder="Search asset, sector or location")
        if priority_filter == "Needs review":
            queue_frame = queue_frame[queue_frame["Review index"] > 0]
        elif priority_filter == "Evidence gaps":
            queue_frame = queue_frame[queue_frame["Evidence age (days)"] == "No evidence"]
        if search_text:
            mask = queue_frame.astype(str).apply(lambda col: col.str.contains(search_text, case=False, na=False)).any(axis=1)
            queue_frame = queue_frame[mask]
        st.dataframe(queue_frame, use_container_width=True, hide_index=True, height=360)
        if queue:
            selected_asset_name = st.selectbox("Open location dossier", [x["asset"] for x in queue], key="portfolio_inspect_asset_v2")
            selected_item = next(x for x in queue if x["asset"] == selected_asset_name)
            dossier_col1, dossier_col2, dossier_col3 = st.columns(3)
            dossier_col1.metric("Review index", f"{selected_item['review_priority_index']} / 100")
            dossier_col2.metric("Evidence sources", selected_item["source_count"])
            dossier_col3.metric("Latest evidence age", f"{selected_item['evidence_age_days']} days" if selected_item["evidence_age_days"] is not None else "No evidence")
            with st.expander("Open evidence quality and scoring explanation"):
                st.write(f"Open-alert contribution: {selected_item['priority_basis']['open_alert_points']} points.")
                st.write(f"Statistical-deviation contribution: {selected_item['priority_basis']['statistical_deviation_points']} points.")
                st.dataframe(pd.DataFrame(selected_item["quality_checks"]), use_container_width=True, hide_index=True)
                st.caption("An evidence gap means RED EYE has not stored enough records for this location. It does not mean the site is inactive.")

        st.divider()
        left, right = st.columns([1,1], gap="large")
        with left:
            st.markdown("### Data source footprint")
            if source_rows:
                st.bar_chart(pd.DataFrame(source_rows).set_index("Source"), height=280)
            else:
                st.info("No cross-source records have been collected yet.")
        with right:
            st.markdown("### Repeated cross-asset deviations")
            clusters = portfolio["cross_asset_anomaly_clusters"]
            if clusters:
                st.dataframe(pd.DataFrame([{"Metric":x["metric"],"Unit":x["unit"],"Locations affected":x["asset_count"]} for x in clusters]), use_container_width=True, hide_index=True)
                st.caption("These are repeated statistical patterns worth investigating, not evidence of a common cause.")
            else:
                st.caption("No repeated same-metric deviations across multiple assets are present in the stored evidence.")

        st.divider()
        st.markdown("### Latest evidence stream")
        activity = []
        for row in external_records:
            activity.append({"Timestamp":row.get("observed_at"),"Location":row.get("asset_name") or row.get("asset_id"),"Source":row.get("source"),"Signal":row.get("metric"),"Value":row.get("value"),"Unit":row.get("unit"),"Kind":"Measurement"})
        for row in all_scenes:
            activity.append({"Timestamp":row.get("acquired_at"),"Location":row.get("asset_name") or row.get("asset_id"),"Source":row.get("collection") or "Satellite catalogue","Signal":"Satellite scene","Value":row.get("cloud_cover"),"Unit":"% cloud cover","Kind":"Imagery"})
        for row in raster_products:
            activity.append({"Timestamp":row.get("observed_at"),"Location":row.get("asset_name") or row.get("asset_id"),"Source":"RED EYE raster engine","Signal":row.get("product_type"),"Value":None,"Unit":"analysis product","Kind":"Change analysis"})
        for row in open_alerts:
            activity.append({"Timestamp":row.get("created_at"),"Location":row.get("asset_name") or row.get("asset_id"),"Source":"RED EYE anomaly screening","Signal":row.get("metric"),"Value":row.get("current_value"),"Unit":row.get("unit",""),"Kind":"Candidate alert"})
        if activity:
            activity_frame = pd.DataFrame(activity).sort_values("Timestamp",ascending=False,na_position="last").head(40)
            st.dataframe(activity_frame,use_container_width=True,hide_index=True,height=390)
            st.download_button("Export portfolio evidence feed CSV",activity_frame.to_csv(index=False).encode("utf-8"),"red-eye-portfolio-evidence.csv","text/csv")
        else:
            st.info("The portfolio has targets but no stored observations yet. Public and credentialed collectors are available from the collection workspaces.")
        st.download_button(
            "Export full portfolio intelligence brief (JSON)",
            json.dumps(portfolio,indent=2,ensure_ascii=False,default=str).encode("utf-8"),
            "red-eye-portfolio-intelligence.json","application/json",
        )
        st.caption("Generated " + portfolio["generated_at_utc"] + " UTC · Based on evidence stored in RED EYE, not synthetic/demo values.")

elif page == "Oil market intelligence":
    import redeye_data as market_data
    import redeye_oil_intelligence as oil_engine

    st.subheader("Oil market intelligence")
    st.caption("WTI · Brent · benchmark spreads · historical momentum · source coverage")
    st.write("A live-refreshable market evidence workspace. Prices and historical observations are collected from your configured providers; physical supply conditions are not inferred from prices alone.")

    alpha_keys = secrets_manager.get_secret_values("ALPHAVANTAGE_API_KEY")
    fred_keys = secrets_manager.get_secret_values("FRED_API_KEY")
    eia_keys = secrets_manager.get_secret_values("EIA_API_KEY")
    oil_assets = [a for a in assets if "oil" in str(a.get("sector", "")).lower()
                  or "energy" in str(a.get("sector", "")).lower()
                  or any(term in str(a.get("asset_type", "")).lower()
                         for term in ("refinery", "oil", "fuel", "lng"))]
    st.caption(
        f"Provider readiness · Alpha Vantage: {'configured' if alpha_keys else 'missing'} · "
        f"FRED: {'configured' if fred_keys else 'missing'} · "
        f"EIA: {'connected' if eia_keys else 'unavailable (not connected)'}"
    )
    if not alpha_keys and not fred_keys:
        st.warning("Configure ALPHAVANTAGE_API_KEY or FRED_API_KEY in Streamlit Secrets to retrieve oil-price history.")
    collect_col, storage_col = st.columns([1, 2])
    with collect_col:
        refresh_market = st.button("Retrieve latest + historical data", type="primary",
                                   use_container_width=True, disabled=not (alpha_keys or fred_keys))
    with storage_col:
        st.caption("Refresh performs provider requests now. Historical series are retained against an oil/energy asset when one is registered.")

    if refresh_market:
        status = []
        wti_rows, brent_rows = [], []
        with st.spinner("Retrieving benchmark price histories…"):
            if alpha_keys:
                for symbol, target in (("WTI", "wti"), ("BRENT", "brent")):
                    try:
                        result, slot = try_provider_credentials(
                            alpha_keys,
                            lambda key, sym=symbol: market_data.fetch_alpha_vantage_commodity(
                                key, function=sym, interval="daily"
                            ),
                        )
                        if target == "wti":
                            wti_rows = result["rows"]
                        else:
                            brent_rows = result["rows"]
                        status.append({"Provider": f"Alpha Vantage {symbol}", "Status": "Success",
                                       "Observations": len(result["rows"]), "Credential slot": slot})
                    except Exception as exc:
                        status.append({"Provider": f"Alpha Vantage {symbol}", "Status": "Unavailable",
                                       "Observations": 0, "Detail": f"{type(exc).__name__}: {exc}"})
            if fred_keys:
                for series_id, target in (("DCOILWTICO", "wti"), ("DCOILBRENTEU", "brent")):
                    try:
                        result, slot = try_provider_credentials(
                            fred_keys,
                            lambda key, sid=series_id: market_data.fetch_fred_observations(
                                key, series_id=sid
                            ),
                        )
                        if target == "wti":
                            wti_rows.extend(result["rows"])
                        else:
                            brent_rows.extend(result["rows"])
                        status.append({"Provider": f"FRED {series_id}", "Status": "Success",
                                       "Observations": len(result["rows"]), "Credential slot": slot})
                    except Exception as exc:
                        status.append({"Provider": f"FRED {series_id}", "Status": "Unavailable",
                                       "Observations": 0, "Detail": f"{type(exc).__name__}: {exc}"})
            if eia_keys:
                for series_id in ("PET.RWTC.D", "PET.RBRTE.D"):
                    try:
                        result, slot = try_provider_credentials(
                            eia_keys,
                            lambda key, sid=series_id: market_data.fetch_eia_series(
                                key, series_id=sid, length=5000
                            ),
                        )
                        if series_id.endswith("RWTC.D"):
                            wti_rows.extend(result["rows"])
                        else:
                            brent_rows.extend(result["rows"])
                        status.append({"Provider": f"EIA {series_id}", "Status": "Success",
                                       "Observations": len(result["rows"]), "Credential slot": slot})
                    except Exception as exc:
                        status.append({"Provider": f"EIA {series_id}", "Status": "Unavailable",
                                       "Observations": 0, "Detail": f"{type(exc).__name__}: {exc}"})

        brief = oil_engine.build_oil_market_brief(wti_rows, brent_rows)
        st.session_state["oil_market_brief"] = brief
        st.session_state["oil_market_status"] = status
        st.session_state["oil_market_wti_rows"] = wti_rows
        st.session_state["oil_market_brent_rows"] = brent_rows
        if oil_assets:
            target_asset = oil_assets[0]
            saved = 0
            for source_name, rows in (
                ("Oil market price history · WTI", wti_rows),
                ("Oil market price history · Brent", brent_rows),
            ):
                saved += storage.save_external_observations(target_asset["id"], source_name, rows)
            st.session_state["oil_market_saved"] = saved
            st.session_state["oil_market_saved_asset"] = target_asset["name"]
        else:
            st.session_state["oil_market_saved"] = 0
            st.session_state["oil_market_saved_asset"] = None

    brief = st.session_state.get("oil_market_brief")
    if brief:
        status_rows = st.session_state.get("oil_market_status", [])
        if status_rows:
            st.markdown("### Provider retrieval")
            st.dataframe(pd.DataFrame(status_rows), use_container_width=True, hide_index=True)
        wti, brent = brief["wti"], brief["brent"]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Latest WTI", f"{wti['latest']:.2f}" if wti["latest"] is not None else "—",
                  f"{wti['change_7']:+.2f}% · 7 obs" if wti["change_7"] is not None else None)
        k2.metric("Latest Brent", f"{brent['latest']:.2f}" if brent["latest"] is not None else "—",
                  f"{brent['change_7']:+.2f}% · 7 obs" if brent["change_7"] is not None else None)
        k3.metric("Brent − WTI", f"{brief['brent_minus_wti']:.2f}" if brief["brent_minus_wti"] is not None else "—")
        k4.metric("Saved observations", str(st.session_state.get("oil_market_saved", 0)))
        st.markdown("### Benchmark history")
        chart_frames = []
        for label, series in (("WTI", wti), ("Brent", brent)):
            if series["points"]:
                frame = pd.DataFrame(series["points"]).rename(columns={"date": "Date", "value": label})
                frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
                chart_frames.append(frame.set_index("Date")[[label]])
        if chart_frames:
            chart = pd.concat(chart_frames, axis=1).sort_index()
            st.line_chart(chart, height=360, use_container_width=True)
        else:
            st.info("No valid benchmark observations were returned. Check provider status and API plan limits.")
        a, b = st.columns(2)
        with a:
            st.markdown("### WTI signal")
            st.write(f"**{wti['momentum']}**")
            st.caption(f"{wti['count']:,} observations · latest date {wti.get('latest_date', 'unavailable')} · 30-observation change {wti['change_30']:+.2f}%" if wti["change_30"] is not None else f"{wti['count']:,} observations · history too short for a 30-observation comparison")
        with b:
            st.markdown("### Brent signal")
            st.write(f"**{brent['momentum']}**")
            st.caption(f"{brent['count']:,} observations · latest date {brent.get('latest_date', 'unavailable')} · 30-observation change {brent['change_30']:+.2f}%" if brent["change_30"] is not None else f"{brent['count']:,} observations · history too short for a 30-observation comparison")
        st.markdown("### Current interpretation")
        st.info(brief["price_signal"])
        st.warning(brief["physical_market_assessment"])
        st.markdown("### What is missing before a genuine supply/demand outlook")
        st.write("Weekly crude and product inventories · Cushing stocks · production · imports/exports · refinery utilisation · futures term structure · tanker-flow history.")
        st.caption("Last retrieval: " + brief["generated_at"] + " · All price signals are descriptive, not trading advice or validated forecasts.")
        with st.expander("Methodology and limitations"):
            for item in brief["limitations"]:
                st.write("• " + item)
            st.write("7- and 30-observation changes use the available ordered observations. They are not guaranteed to represent exactly 7 or 30 calendar days.")
        if st.session_state.get("oil_market_saved_asset"):
            st.caption(f"Historical observations stored against {st.session_state['oil_market_saved_asset']}.")
        st.download_button(
            "Export oil market brief (JSON)",
            json.dumps(brief, indent=2, ensure_ascii=False, default=str).encode("utf-8"),
            "red-eye-oil-market-brief.json", "application/json",
        )
    else:
        st.info("No market retrieval has been run in this session yet. Use the retrieval control above to populate the workspace.")

elif page == "Intelligence reports":
    import redeye_intelligence as intelligence

    st.subheader("Asset intelligence reports")
    st.write("Build reproducible, evidence-first reports from registered assets, satellite scene metadata, external measurements and manually logged evidence.")
    if not assets:
        st.info("Register an asset before generating an intelligence report.")
    else:
        report_asset_label = st.selectbox(
            "Report subject", [asset_label(item) for item in assets], key="report_asset",
        )
        report_asset = next(item for item in assets if asset_label(item) == report_asset_label)
        report_external = storage.list_external_observations(asset_id=report_asset["id"], limit=5000)
        report_scenes = storage.list_scenes(asset_id=report_asset["id"], limit=2000)
        report_observations = storage.list_observations(asset_id=report_asset["id"])
        report = intelligence.build_asset_report(
            report_asset, report_external, report_scenes, report_observations,
        )
        newly_saved_alerts = storage.save_anomaly_alerts(
            report_asset["id"], report["anomalies"],
        )
        if newly_saved_alerts:
            st.info(f"Recorded {newly_saved_alerts} new candidate alert(s). Review them in Alert centre.")
        st.caption(f"Generated {report['generated_at']} · UTC")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("External measurements", report["counts"]["external_measurements"])
        m2.metric("Satellite scenes", report["counts"]["satellite_scenes"])
        m3.metric("Evidence records", report["counts"]["manual_evidence"])
        m4.metric("Data quality checks", f"{report['quality']['passed']}/{report['quality']['total']}")
        st.progress(report["quality"]["quality_percent"] / 100, text=f"Data quality checklist: {report['quality']['quality_percent']}%")
        st.markdown("### Data quality and provenance")
        st.dataframe(pd.DataFrame(report["quality"]["checks"]), use_container_width=True, hide_index=True)
        st.markdown("### Statistical anomaly screening")
        if report["metric_analysis"]:
            analysis_frame = pd.DataFrame([{
                "Source": item["source"], "Metric": item["metric"],
                "Latest value": item["latest_value"], "Unit": item["unit"],
                "Robust z-score": item["robust_z_score"],
                "Change from baseline (%)": item["percent_from_baseline"],
                "Status": item["status"], "Samples": item["sample_count"],
            } for item in report["metric_analysis"]])
            st.dataframe(analysis_frame, use_container_width=True, hide_index=True)
            if report["anomalies"]:
                st.warning(f"{len(report['anomalies'])} statistical deviation(s) require review. These are screening signals, not verified events.")
            else:
                st.success("No statistical outliers detected in series with sufficient history.")
        else:
            st.info("Not enough historical observations yet. Each metric needs at least six valid observations for the current baseline method.")
        st.markdown("### Source coverage")
        if report["source_counts"]:
            st.dataframe(pd.DataFrame([{"Source": source, "Records": count} for source, count in sorted(report["source_counts"].items())]), use_container_width=True, hide_index=True)
        else:
            st.info("No external provider records are stored for this asset yet.")
        st.markdown("### Interpretation safeguards")
        st.info(report["interpretation"])
        markdown_report = intelligence.report_to_markdown(report)
        st.download_button(
            "Download full intelligence report (Markdown)",
            markdown_report.encode("utf-8"),
            f"red-eye-report-{report_asset['id']}.md",
            "text/markdown",
            use_container_width=True,
        )
        st.download_button(
            "Download report data (JSON)",
            json.dumps(report, indent=2, ensure_ascii=False, default=str).encode("utf-8"),
            f"red-eye-report-{report_asset['id']}.json",
            "application/json",
            use_container_width=True,
        )

elif page == "API & integrations":
    st.subheader("RED EYE · API command centre")
    st.write(
        "One permanent configuration point for the data providers that will power the full "
        "commercial, industrial, economic, environmental and logistics intelligence system."
    )
    st.info(
        "Add credentials in Streamlit Community Cloud → app Settings → Secrets. "
        "RED EYE reads them automatically. This page only shows configured counts; it never displays key values."
    )

    statuses = secrets_manager.configured_status()
    total_slots = len(statuses)
    configured_slots = sum(count > 0 for count in statuses.values())
    total_keys = sum(statuses.values())
    c1, c2, c3 = st.columns(3)
    c1.metric("Provider credentials present", f"{configured_slots} / {total_slots}")
    c2.metric("Total key values detected", total_keys)
    c3.metric("Satellite catalogue", "Public · no key")

    st.markdown("### Provider vault")
    for group_name, provider_keys in secrets_manager.PROVIDERS.items():
        with st.expander(group_name, expanded=True):
            for key_name, label in provider_keys.items():
                count = statuses.get(key_name, 0)
                col_label, col_status = st.columns([4, 1])
                col_label.markdown(f"**{label}**")
                if count:
                    col_status.success(f"{count} set")
                else:
                    col_status.caption("Not set")
                col_label.caption(f"Secret name: `{key_name}`")

    st.divider()
    st.markdown("### Live provider tests & ingestion")
    st.write("Run real requests against AISstream, FRED and Alpha Vantage. Successful responses are saved to the selected asset's evidence history; key values are never shown.")
    if not assets:
        st.warning("Add or discover an asset before testing location-scoped providers.")
    else:
        maritime_assets = [item for item in assets if any(term in (str(item.get("sector", "")) + " " + str(item.get("asset_type", ""))).lower() for term in ("maritime", "port", "harbour", "harbor", "shipping", "vessel", "terminal"))]
        preferred = maritime_assets[0] if maritime_assets else assets[0]
        asset_labels = [f"{item['name']} · {item.get('location', '')}" for item in assets]
        preferred_index = next((i for i, item in enumerate(assets) if item["id"] == preferred["id"]), 0)
        provider_asset_label = st.selectbox("Test location / evidence target", asset_labels, index=preferred_index, key="provider_test_asset")
        provider_asset = assets[asset_labels.index(provider_asset_label)]
        if not maritime_assets:
            st.caption("No maritime asset is registered yet. AISstream can still be tested around the selected coordinates, but choose a port or shipping facility for meaningful vessel coverage.")
        p_ais, p_fred, p_alpha = st.columns(3)
        ais_test_keys = secrets_manager.get_secret_values("AISSTREAM_API_KEY")
        fred_test_keys = secrets_manager.get_secret_values("FRED_API_KEY")
        alpha_test_keys = secrets_manager.get_secret_values("ALPHAVANTAGE_API_KEY")
        with p_ais:
            st.markdown("**AISstream · live vessel feed**")
            st.caption(f"{len(ais_test_keys)} credential slot(s) · bounded 8-second live sample")
            if st.button("Test & collect AISstream", disabled=not ais_test_keys, use_container_width=True, key="test_aisstream"):
                try:
                    import redeye_data as provider_data
                    bbox = imagery.point_buffer_bbox(provider_asset["latitude"], provider_asset["longitude"], 5)
                    with st.spinner("Opening AISstream and capturing vessel positions…"):
                        result, slot = try_provider_credentials(ais_test_keys, lambda key: provider_data.fetch_aisstream_snapshot(key, bbox, capture_seconds=8, max_messages=300))
                    saved = storage.save_external_observations(provider_asset["id"], result["source"], result["rows"])
                    st.success(f"Connected · {len(result['rows'])} reports received · {saved} saved · key slot {slot}")
                    st.caption("A zero-message capture can still mean no vessel broadcast was received inside this short window.")
                except Exception as exc:
                    st.error(f"AISstream request failed: {type(exc).__name__}. Check provider access and subscription.")
        with p_fred:
            st.markdown("**FRED · economic series**")
            st.caption(f"{len(fred_test_keys)} credential slot(s) · WTI daily benchmark")
            if st.button("Test & collect FRED", disabled=not fred_test_keys, use_container_width=True, key="test_fred"):
                try:
                    import redeye_data as provider_data
                    end_day = date.today()
                    result, slot = try_provider_credentials(fred_test_keys, lambda key: provider_data.fetch_fred_observations(key, "DCOILWTICO", end_day - timedelta(days=365), end_day))
                    saved = storage.save_external_observations(provider_asset["id"], result["source"], result["rows"])
                    st.success(f"Connected · {len(result['rows'])} observations received · {saved} saved · key slot {slot}")
                except Exception as exc:
                    st.error(f"FRED request failed: {type(exc).__name__}. Check key validity and series access.")
        with p_alpha:
            st.markdown("**Alpha Vantage · commodities**")
            st.caption(f"{len(alpha_test_keys)} credential slot(s) · WTI monthly benchmark")
            if st.button("Test & collect Alpha Vantage", disabled=not alpha_test_keys, use_container_width=True, key="test_alpha_vantage"):
                try:
                    import redeye_data as provider_data
                    result, slot = try_provider_credentials(alpha_test_keys, lambda key: provider_data.fetch_alpha_vantage_commodity(key, "WTI", "monthly"))
                    saved = storage.save_external_observations(provider_asset["id"], result["source"], result["rows"])
                    st.success(f"Connected · {len(result['rows'])} observations received · {saved} saved · key slot {slot}")
                except Exception as exc:
                    st.error(f"Alpha Vantage request failed: {type(exc).__name__}. Check key validity and provider rate limits.")
        st.caption("These are live tests, not credential-presence checks. FRED and Alpha Vantage return market/economic context; AISstream returns a short live sample, not a historical vessel archive.")

    st.divider()
    st.markdown("### Sentinel Hub imagery connector")
    sh_ids = secrets_manager.get_secret_values("SENTINEL_HUB_CLIENT_ID")
    sh_secrets = secrets_manager.get_secret_values("SENTINEL_HUB_CLIENT_SECRET")
    if not sh_ids or not sh_secrets:
        st.info("Sentinel Hub OAuth client credentials are not configured. Its imagery connector is available when both values are present.")
    else:
        sh_working = 0
        sh_messages = []
        for index, client_id in enumerate(sh_ids):
            client_secret = sh_secrets[min(index, len(sh_secrets) - 1)]
            try:
                cached_sentinelhub_token(client_id, client_secret)
                sh_working += 1
                sh_messages.append(f"OAuth client {index + 1}: authenticated")
            except Exception as exc:
                sh_messages.append(f"OAuth client {index + 1}: {type(exc).__name__}")
        if sh_working:
            st.success(f"Sentinel Hub authenticated: {sh_working} of {len(sh_ids)} OAuth client(s). Automatic Sentinel-2 image retrieval is enabled.")
        else:
            st.error("Sentinel Hub credentials were detected, but authentication failed.")
        with st.expander("Sentinel Hub connection diagnostics"):
            for message in sh_messages:
                st.write(message)
    st.caption("Uses OAuth client credentials and the Sentinel-2 L2A Process API. Tokens are cached until shortly before expiry; provider quotas and account permissions still apply.")
    st.markdown("[Sentinel Hub authentication documentation](https://docs.sentinel-hub.com/api/latest/api/overview/authentication/)")

    st.divider()
    st.markdown("### NASA API · EPIC global Earth observations")
    nasa_keys = secrets_manager.get_secret_values("NASA_API_KEY")
    if not nasa_keys:
        st.info("NASA_API_KEY is not configured. Add it in Streamlit Secrets to enable authenticated NASA EPIC requests.")
    else:
        import redeye_nasa
        nasa_key_results = []
        for index, nasa_key in enumerate(nasa_keys):
            try:
                images = redeye_nasa.get_epic_images(nasa_key)
                nasa_key_results.append((index + 1, True, images, "NASA EPIC returned metadata."))
            except Exception as exc:
                nasa_key_results.append((index + 1, False, [], f"{type(exc).__name__}: {exc}"))
        valid = [entry for entry in nasa_key_results if entry[1]]
        if valid:
            st.success(f"NASA API connected: {len(valid)} of {len(nasa_keys)} key(s) successfully retrieved EPIC Earth-observation metadata.")
            latest = valid[0][2]
            if latest:
                st.caption(f"Latest returned EPIC observation set: {len(latest)} image record(s).")
                preview = [{"Image": item.get("image", ""), "Acquired": item.get("date", ""), "Caption": item.get("caption", ""), "Image URL": redeye_nasa.image_url(item)} for item in latest[:8]]
                st.dataframe(pd.DataFrame(preview), use_container_width=True, hide_index=True)
                for item in latest[:2]:
                    url = redeye_nasa.image_url(item)
                    if url:
                        st.image(url, caption=f"NASA EPIC · {item.get('date', '')}", use_container_width=True)
        else:
            st.error("NASA_API_KEY was detected, but NASA EPIC requests failed.")
        with st.expander("NASA API diagnostics"):
            for index, ok, _, message in nasa_key_results:
                st.write(f"Key {index}: {'Connected' if ok else message}")
    st.caption("NASA EPIC observes the full Earth disk from DSCOVR. This provides global planetary context, not imagery detailed enough to inspect individual facilities. NASA's former Earth Imagery API is archived; facility-scale imagery remains served through Sentinel-2/Landsat and other suitable providers.")
    st.markdown("### NASA FIRMS · environmental hotspot context")
    firms_count = len(list(dict.fromkeys(secrets_manager.get_secret_values("MAP_KEY") + secrets_manager.get_secret_values("NASA_FIRMS_MAP_KEY"))))
    if firms_count:
        st.success(f"NASA FIRMS MAP_KEY detected ({firms_count} credential slot(s)). Bounded VIIRS hotspot collection is enabled in per-asset collection.")
    else:
        st.info("Add MAP_KEY in Streamlit Secrets to enable bounded NASA FIRMS environmental-context collection.")
    st.caption("FIRMS detections are satellite thermal hotspots. They are not automatically attributed to a monitored facility and do not prove fire, damage, or an operational interruption. Queries are restricted to small asset-centred areas and one day to control transaction use.")
    st.markdown("[NASA FIRMS API documentation](https://firms.modaps.eosdis.nasa.gov/api/area)")
    st.markdown("[NASA API documentation](https://api.nasa.gov/)")

    st.divider()
    st.markdown("### OPIE Earth data connector")
    opie_keys = secrets_manager.get_secret_values("OPIE_API_KEY")
    if not opie_keys:
        st.warning("OPIE key not configured. Add OPIE_API_KEY in Streamlit Secrets; RED EYE will detect it automatically.")
    else:
        opie_results = [cached_opie_check(key) for key in opie_keys]
        working = sum(1 for result in opie_results if result.get("ok"))
        if working:
            st.success(f"OPIE authenticated: {working} of {len(opie_keys)} key(s) passed the automatic connection check.")
        else:
            st.error("OPIE key detected, but authentication did not succeed. Check the key and OPIE account access.")
        with st.expander("OPIE connection diagnostics"):
            for index, result in enumerate(opie_results, start=1):
                st.write(f"Key {index}: {result.get('message', 'No diagnostic available')}")
    st.caption("OPIE provides processed Earth-observation datasets and JSON APIs. The automatic check uses its documented authentication ping. Data-product endpoints will be enabled as their request formats and permitted use are implemented. OPIE fire products are not used.")
    st.markdown("[OPIE API documentation](https://opie.earth/documentation/)")

    st.markdown("### How to add multiple API keys")
    st.markdown(
        "Open the app's **Manage app → Settings → Secrets** page in Streamlit Community Cloud. "
        "Paste the entries you need from the template below, replace placeholders with your real values, "
        "then save. For a provider with multiple accounts, use a TOML list. "
        "You only need to do this once per credential change."
    )
    st.code(
        'OPIE_API_KEY = "your_opie_key"\n'
        'MAP_KEY = "your_existing_nasa_firms_key"\n'
        'NASA_EARTHDATA_TOKEN = "your_earthdata_token"\n'
        'AISSTREAM_API_KEY = ["first_key", "second_key"]\n'
        'SENTINEL_HUB_CLIENT_ID = "your_client_id"\n'
        'SENTINEL_HUB_CLIENT_SECRET = "your_client_secret"\n'
        'OPENAI_API_KEY = "your_openai_key"\n'
        'FRED_API_KEY = "your_fred_key"\n'
        'EIA_API_KEY = "your_eia_key"',
        language="toml",
    )
    st.caption("Full placeholder catalogue: .streamlit/secrets.toml.example in the GitHub repository.")
    st.warning(
        "Never put real credentials in GitHub files, commits, screenshots or this chat. "
        "Do not share your secret values with me. The app reports presence/counts only."
    )

    st.markdown("### How the data feeds RED EYE's full A–Z mission")
    integration_map = [
        ("Satellite & geospatial observation", "Sentinel-2, Landsat, NASA Earthdata and commercial imagery: site footprints, construction, land-use, stockpiles, yards, facility expansion and historical change."),
        ("Oil, energy & commodities", "Public energy statistics and commodity datasets: refinery/terminal context, energy flows, supply constraints and market context. Imagery alone will not be treated as proof of output or inventory."),
        ("Retail & commercial networks", "Store, warehouse, distribution-centre and fulfilment-site registries; satellite-derived physical changes and public company disclosures for context."),
        ("Maritime, ports & shipping", "AIS and port datasets: vessel presence, port calls, anchorage patterns, terminal activity and shipping-route context."),
        ("Mining, manufacturing & materials", "Facility-specific imagery and public datasets: mine expansion, stockpile/yard changes, industrial footprint and infrastructure construction."),
        ("Agriculture, food & environment", "Crop/land-use, weather and climate datasets: seasonal conditions, irrigation, harvest context, water and environmental change."),
        ("Transport & infrastructure", "Airports, rail yards, roads, dams, power and logistics facilities: visible construction and physical activity indicators."),
        ("Economic intelligence & AI", "Government statistics, company disclosures and AI-assisted synthesis: connect evidence across places and time, generate explainable anomalies, briefs and alerts."),
    ]
    for title, detail in integration_map:
        st.markdown(f"**{title}**")
        st.write(detail)

    st.markdown("### Integration status")
    st.write(
        "- **Working now:** Sentinel-2/Landsat STAC discovery; Sentinel Hub automatic two-date RGB retrieval and deterministic pixel comparison when configured; Open-Meteo, OpenStreetMap, NASA CMR, Planet catalogue, FRED, Alpha Vantage and AISstream ingestion (EIA not connected); normalized persistent observations; initial robust statistical outlier screening.\n"
        "- **Credentials remain in the central vault:** provider access depends on configured keys, account permissions, quotas and licensing.\n"
        "- **Still being built:** sector-specific computer vision, full OPIE product ingestion, cross-source event correlation, multi-worker orchestration, production hosting hardening, authentication, backups and operational monitoring."
    )
    st.caption(
        "NASA FIRMS MAP_KEY is recognized as an existing credential slot for compatibility. "
        "It is not used to create a fire-monitoring workflow; fire/thermal detection remains outside the product scope."
    )

else:
    st.subheader("Platform roadmap")
    roadmap = [
        ("Asset registry and evidence database", "Persistent facility records, coordinates, sectors and evidence history.", "Implemented"),
        ("Sentinel-2 imagery discovery", "Search public STAC catalogue by facility location, date and cloud cover; save scene metadata and asset links.", "Implemented"),
        ("Automatic satellite comparison", "Download public Sentinel-2/Landsat COG bands, reproject onto a shared grid, apply QA masks, calculate NDVI/NDWI/NDBI changes and persist GeoTIFF evidence; optional Sentinel Hub mosaics are also supported.", "Partially implemented"),
        ("Sector-specific computer vision", "Facility-aware detection and segmentation for tanks, yards, buildings, stockpiles and other assets.", "Planned"),
        ("Cross-source intelligence", "One-click per-asset collection across public and configured weather, satellite catalogues, infrastructure, economic and maritime adapters.", "Partially implemented"),
        ("Statistical anomaly screening", "Robust median/MAD outlier screening for sufficiently long numeric series; facility baselines and peer comparisons remain.", "Partially implemented"),
        ("Reports and alerts", "Asset intelligence reports with data-quality checks, Markdown/JSON exports and a deduplicated candidate-alert review centre.", "Partially implemented"),
        ("Scheduled monitoring worker", "Separate APScheduler worker runs recurring provider collection, public satellite raster comparisons and statistical alert screening.", "Partially implemented"),
        ("Production deployment", "Docker Compose stack with PostgreSQL/PostGIS, MinIO object storage, separate app/worker services and SQLite migration utility; persistent-server deployment and security hardening remain.", "Partially implemented"),
    ]
    for title, description, status in roadmap:
        with st.container(border=True):
            a, b = st.columns([4, 1])
            a.markdown(f"**{title}**")
            a.caption(description)
            b.markdown(f"**{status}**")
    st.divider()
    st.markdown("**Analytical standards**")
    st.markdown(
        "- Satellite scenes are intermittent observations, not continuous surveillance.\n"
        "- Scene availability is not proof of business activity or operational status.\n"
        "- Cloud cover, sensor resolution, seasonality and viewing geometry affect comparisons.\n"
        "- Never infer sales, revenue or production from imagery alone.\n"
        "- Preserve source IDs, timestamps, processing versions and confidence with every result."
    )

st.divider()
st.caption("RED EYE · Global physical-world intelligence · satellite, geospatial and cross-source data ingestion connected · sector-specific AI and high-availability continuous monitoring are still being built.")
