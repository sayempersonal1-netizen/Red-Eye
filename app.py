import os
from datetime import date, timedelta

import folium
import pandas as pd
import requests
import streamlit as st
from folium.plugins import Fullscreen
from streamlit_folium import st_folium

st.set_page_config(page_title="Red Eye | Earth Observation", page_icon="🛰️", layout="wide")

BANGLADESH_BOUNDS = [[20.5, 88.0], [26.7, 92.7]]
DEFAULT_CENTER = [23.8, 90.4]
FIRMS_AREA_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{map_key}/{source}/{area}/{days}"

st.markdown("""
<style>
  .block-container {padding-top: 1.5rem; padding-bottom: 2rem;}
  [data-testid="stMetric"] {background: rgba(120,130,150,.08); padding: 14px; border-radius: 12px;}
</style>
""", unsafe_allow_html=True)

st.title("🛰️ RED EYE")
st.caption("Satellite observation and thermal-anomaly monitoring · Bangladesh")

with st.sidebar:
    st.header("Monitoring controls")
    configured_key = os.getenv("FIRMS_MAP_KEY", "")
    try:
        configured_key = configured_key or st.secrets.get("FIRMS_MAP_KEY", "")
    except Exception:
        # Streamlit raises when no secrets.toml is configured; manual entry still works.
        pass
    firms_key = st.text_input(
        "NASA FIRMS MAP_KEY",
        value=configured_key,
        type="password",
        help="Stored in Streamlit's secret settings or entered for this session. Never commit it to GitHub.",
    )
    source = st.selectbox(
        "Satellite feed",
        ["VIIRS_SNPP_NRT", "VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"],
        format_func=lambda x: {
            "VIIRS_SNPP_NRT": "Suomi-NPP VIIRS (near real-time)",
            "VIIRS_NOAA20_NRT": "NOAA-20 VIIRS (near real-time)",
            "VIIRS_NOAA21_NRT": "NOAA-21 VIIRS (near real-time)",
        }[x],
    )
    # NASA FIRMS Area API currently accepts a 1–5 day range per request.
    days = st.slider("Look-back window (days)", min_value=1, max_value=5, value=2)
    min_confidence = st.selectbox("Minimum confidence", ["All", "nominal", "high"], index=0)
    st.divider()
    st.subheader("GIBS imagery")
    imagery_layer = st.selectbox(
        "True-colour layer",
        ["MODIS_Terra_CorrectedReflectance_TrueColor",
         "MODIS_Aqua_CorrectedReflectance_TrueColor",
         "VIIRS_SNPP_CorrectedReflectance_TrueColor"],
    )
    imagery_date = st.date_input("Imagery date", value=date.today() - timedelta(days=2), max_value=date.today())
    show_imagery = st.checkbox("Show NASA GIBS imagery", value=True)
    st.caption("GIBS imagery availability varies by layer and date.")

@st.cache_data(ttl=300, show_spinner=False)
def load_firms(map_key: str, feed: str, lookback: int) -> pd.DataFrame:
    area = "88.0,20.5,92.7,26.7"  # west,south,east,north: Bangladesh coverage
    url = FIRMS_AREA_URL.format(map_key=map_key, source=feed, area=area, days=lookback)
    response = requests.get(url, timeout=45)
    response.raise_for_status()
    if "Invalid MAP_KEY" in response.text or "Error" in response.text[:200]:
        raise ValueError(response.text[:300])
    if response.text.lstrip().startswith("<"):
        raise ValueError("NASA FIRMS returned an unexpected HTML response. Check the MAP_KEY and try again.")
    from io import StringIO
    return pd.read_csv(StringIO(response.text))

def build_map(data: pd.DataFrame) -> folium.Map:
    m = folium.Map(location=DEFAULT_CENTER, zoom_start=7, control_scale=True, tiles="CartoDB positron")
    if show_imagery:
        gibs_url = (
            "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
            f"{imagery_layer}/default/{imagery_date.isoformat()}/"
            "GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg"
        )
        folium.TileLayer(
            tiles=gibs_url,
            attr="NASA Global Imagery Browse Services (GIBS)",
            name="NASA GIBS · " + imagery_layer.replace("_", " "),
            overlay=True,
            control=True,
            opacity=0.78,
            max_zoom=9,
        ).add_to(m)

    if not data.empty:
        for _, item in data.iterrows():
            try:
                lat, lon = float(item["latitude"]), float(item["longitude"])
                confidence = str(item.get("confidence", "unknown")).lower()
                frp = item.get("frp", "n/a")
                acq_date = item.get("acq_date", "")
                acq_time = item.get("acq_time", "")
                color = "#d62728" if confidence == "high" else "#ff8c00" if confidence == "nominal" else "#f2c94c"
                popup = (
                    f"<b>Thermal anomaly</b><br>Confidence: {confidence}"
                    f"<br>FRP: {frp} MW<br>Acquired: {acq_date} {acq_time} UTC"
                    f"<br>Coordinates: {lat:.4f}, {lon:.4f}"
                )
                folium.CircleMarker(
                    location=[lat, lon], radius=5, color=color, weight=1,
                    fill=True, fill_color=color, fill_opacity=0.85,
                    popup=folium.Popup(popup, max_width=260),
                ).add_to(m)
            except (KeyError, TypeError, ValueError):
                continue
    folium.Rectangle(
        bounds=BANGLADESH_BOUNDS, color="#64748b", weight=1,
        fill=False, tooltip="Bangladesh monitoring extent",
    ).add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    Fullscreen(position="topleft").add_to(m)
    return m

if not firms_key:
    st.info("Add your NASA FIRMS MAP_KEY in the sidebar to load thermal-anomaly detections. Your key is not stored in this repository.")
    st.markdown("**Prototype status:** NASA GIBS map layer and FIRMS data retrieval are wired up; enter your key to activate live detections.")
    empty = pd.DataFrame(columns=["latitude", "longitude"])
    st_folium(build_map(empty), use_container_width=True, height=590, returned_objects=[])
    st.stop()

try:
    with st.spinner("Requesting recent NASA FIRMS detections…"):
        raw = load_firms(firms_key.strip(), source, days)
    if raw.empty:
        st.warning("NASA FIRMS returned no detections for this area and time window.")
        filtered = raw
    else:
        filtered = raw.copy()
        if min_confidence != "All" and "confidence" in filtered.columns:
            filtered = filtered[filtered["confidence"].astype(str).str.lower() == min_confidence]
        st.success(f"Loaded {len(raw):,} detections from NASA FIRMS.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Detections", f"{len(filtered):,}")
    c2.metric("High confidence", f"{(raw.get('confidence', pd.Series(dtype=str)).astype(str).str.lower() == 'high').sum():,}")
    c3.metric("Mean FRP", f"{pd.to_numeric(raw.get('frp', pd.Series(dtype=float)), errors='coerce').mean():.1f} MW" if not raw.empty and "frp" in raw else "—")
    left, right = st.columns([1.65, 1])
    with left:
        st.subheader("Observation map")
        st_folium(build_map(filtered), use_container_width=True, height=610, returned_objects=[])
    with right:
        st.subheader("Latest detections")
        if not filtered.empty:
            preferred = [c for c in ["acq_date", "acq_time", "latitude", "longitude", "confidence", "frp", "satellite"] if c in filtered.columns]
            st.dataframe(filtered[preferred].head(100), use_container_width=True, height=520)
            st.download_button(
                "Download detections CSV",
                filtered.to_csv(index=False).encode("utf-8"),
                file_name="red-eye-firms-detections.csv",
                mime="text/csv",
            )
        else:
            st.write("No detections match the selected confidence filter.")
    st.caption("Interpretation: FIRMS points are satellite-detected thermal anomalies, not confirmed fires. Cloud, scan geometry, and other heat sources can affect detections.")
except requests.HTTPError as exc:
    st.error(f"NASA FIRMS request failed: {exc}. Check your MAP_KEY, feed, and network connection.")
except requests.RequestException as exc:
    st.error(f"Could not reach NASA FIRMS: {exc}")
except (ValueError, pd.errors.ParserError) as exc:
    st.error(f"Could not read the FIRMS response: {exc}")
