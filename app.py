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
    feed_options = {
        "Suomi-NPP VIIRS": "VIIRS_SNPP_NRT",
        "NOAA-20 VIIRS": "VIIRS_NOAA20_NRT",
        "NOAA-21 VIIRS": "VIIRS_NOAA21_NRT",
    }
    selected_feeds = st.multiselect(
        "Satellite feeds to compare",
        list(feed_options),
        default=["Suomi-NPP VIIRS", "NOAA-20 VIIRS", "NOAA-21 VIIRS"],
        help="Compare the three VIIRS near-real-time feeds over the same Bangladesh area and date window.",
    )
    # NASA FIRMS Area API currently accepts a 1–5 day range per request.
    days = st.slider("Look-back window (days)", min_value=1, max_value=5, value=2)
    min_confidence = st.selectbox("Minimum confidence", ["All", "nominal", "high"], index=0)
    if st.button("↻ Refresh satellite data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
    st.caption("Data is cached for up to 5 minutes. Use refresh to request a new FIRMS response.")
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
                confidence = str(item.get("confidence", "unknown")).strip().lower()
                confidence = {"h": "high", "n": "nominal", "l": "low"}.get(confidence, confidence)
                frp = item.get("frp", "n/a")
                acq_date = item.get("acq_date", "")
                acq_time = item.get("acq_time", "")
                feed_label = item.get("feed_label", item.get("satellite", "VIIRS feed"))
                bt4 = item.get("bright_ti4", "n/a")
                bt5 = item.get("bright_ti5", "n/a")
                daynight = item.get("daynight", "n/a")
                scan = item.get("scan", "n/a")
                track = item.get("track", "n/a")
                color = "#d62728" if confidence == "high" else "#ff8c00" if confidence == "nominal" else "#f2c94c"
                popup = (
                    f"<b>Thermal anomaly observation</b><br>Feed: {feed_label}"
                    f"<br>Confidence: {confidence}<br>FRP: {frp} MW"
                    f"<br>Brightness T4/T5: {bt4} / {bt5} K"
                    f"<br>Day/night: {daynight}<br>Scan / track: {scan} / {track}"
                    f"<br>Acquired: {acq_date} {acq_time} UTC"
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
    legend_html = """
    <div style="position:fixed; bottom:24px; left:24px; z-index:9999;
                background:rgba(255,255,255,.95); padding:10px 12px;
                border:1px solid #94a3b8; border-radius:8px; font-size:12px;
                color:#172033; box-shadow:0 1px 5px rgba(0,0,0,.2);">
      <b>Thermal-anomaly confidence</b><br>
      <span style="color:#d62728;">●</span> High<br>
      <span style="color:#ff8c00;">●</span> Nominal<br>
      <span style="color:#f2c94c;">●</span> Low / other
    </div>
    """
    m.get_root().html.add_child(folium.Element(legend_html))
    Fullscreen(position="topleft").add_to(m)
    return m

if not firms_key:
    st.info("Add your NASA FIRMS MAP_KEY in the sidebar to load thermal-anomaly detections. Your key is not stored in this repository.")
    st.markdown("**Prototype status:** NASA GIBS map layer and FIRMS data retrieval are wired up; enter your key to activate live detections.")
    empty = pd.DataFrame(columns=["latitude", "longitude"])
    st_folium(build_map(empty), use_container_width=True, height=590, returned_objects=[])
    st.stop()

try:
    if not selected_feeds:
        st.info("Select at least one satellite feed in the sidebar.")
        st.stop()
    with st.spinner("Requesting selected NASA FIRMS satellite feeds…"):
        feed_frames = []
        feed_errors = []
        for feed_label in selected_feeds:
            feed_id = feed_options[feed_label]
            try:
                feed_data = load_firms(firms_key.strip(), feed_id, days)
                if not feed_data.empty:
                    feed_data = feed_data.copy()
                    feed_data["feed_id"] = feed_id
                    feed_data["feed_label"] = feed_label
                feed_frames.append(feed_data)
            except (requests.RequestException, ValueError, pd.errors.ParserError) as exc:
                feed_errors.append(f"{feed_label}: {exc}")
        raw = pd.concat(feed_frames, ignore_index=True, sort=False) if feed_frames else pd.DataFrame()
    for feed_error in feed_errors:
        st.warning(f"Could not load one selected feed — {feed_error}")
    if raw.empty:
        st.warning("The selected NASA FIRMS feeds returned no detections for this area and time window.")
        filtered = raw
    else:
        filtered = raw.copy()
        if min_confidence != "All" and "confidence" in filtered.columns:
            normalized = filtered["confidence"].astype(str).str.lower().replace(
                {"h": "high", "n": "nominal", "l": "low"}
            )
            filtered = filtered[normalized == min_confidence]
        loaded_feeds = raw["feed_label"].nunique() if "feed_label" in raw.columns else len(selected_feeds)
        st.success(f"Loaded {len(raw):,} observations across {loaded_feeds} satellite feed(s).")
    # Normalize source confidence labels while preserving original FIRMS values.
    confidence_values = raw.get("confidence", pd.Series(index=raw.index, dtype=str)).astype(str).str.lower()
    high_count = confidence_values.isin(["high", "h"]).sum()
    frp_values = pd.to_numeric(raw.get("frp", pd.Series(index=raw.index, dtype=float)), errors="coerce")
    mean_frp = frp_values.mean()
    max_frp = frp_values.max()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Filtered detections", f"{len(filtered):,}", help="Count after applying the selected confidence filter.")
    c2.metric("High confidence", f"{high_count:,}", help="High-confidence detections in the unfiltered NASA response.")
    c3.metric("Mean FRP", f"{mean_frp:.1f} MW" if pd.notna(mean_frp) else "—")
    c4.metric("Peak FRP", f"{max_frp:.1f} MW" if pd.notna(max_frp) else "—")

    # Additional satellite-observation context from the FIRMS record.
    meta1, meta2, meta3 = st.columns(3)
    if "daynight" in raw.columns:
        daynight = raw["daynight"].astype(str).str.upper()
        day_count = daynight.isin(["D", "DAY"]).sum()
        night_count = daynight.isin(["N", "NIGHT"]).sum()
        meta1.metric("Day / night observations", f"{day_count:,} / {night_count:,}")
    else:
        meta1.metric("Day / night observations", "Not supplied")
    for col, metric_col, label in [("bright_ti4", meta2, "Mean brightness temp. T4"), ("bright_ti5", meta3, "Mean brightness temp. T5")]:
        values = pd.to_numeric(raw.get(col, pd.Series(index=raw.index, dtype=float)), errors="coerce")
        metric_col.metric(label, f"{values.mean():.1f} K" if values.notna().any() else "Not supplied")

    with st.expander("What the satellite fields mean"):
        st.markdown(
            "- **Satellite / instrument:** identifies the observing platform and sensor (VIIRS for the selected feeds).\n"
            "- **Acquisition date and time:** when the satellite observation was collected; FIRMS times are UTC.\n"
            "- **Brightness temperature (T4 / T5):** thermal-channel measurements in kelvin, not a direct measurement of ground-fire temperature.\n"
            "- **FRP:** fire radiative power in megawatts, an estimate of radiant energy release at the observation time.\n"
            "- **Day/night flag:** whether the observation was collected during the satellite's daytime or nighttime pass.\n"
            "- **Scan / track:** approximate pixel dimensions and viewing geometry; larger pixels can reduce location precision."
        )

    if not raw.empty and {"acq_date", "acq_time"}.issubset(raw.columns):
        latest = raw.assign(
            _date=pd.to_datetime(raw["acq_date"], errors="coerce"),
            _time=pd.to_numeric(raw["acq_time"], errors="coerce").fillna(0),
        ).sort_values(["_date", "_time"]).tail(1)
        if not latest.empty and pd.notna(latest.iloc[0]["_date"]):
            latest_date = latest.iloc[0]["_date"].strftime("%Y-%m-%d")
            latest_time = int(latest.iloc[0]["_time"])
            st.caption(f"Latest observation in this response: {latest_date} at {latest_time:04d} UTC · Feeds: {', '.join(selected_feeds)} · Look-back: {days} day(s)")

    # Per-feed comparison helps distinguish coverage differences from changes in activity.
    if not raw.empty and "feed_label" in raw.columns:
        st.subheader("Satellite feed comparison")
        comparison_rows = []
        for feed_label, group in raw.groupby("feed_label", dropna=False):
            row = {
                "Satellite feed": str(feed_label),
                "Observations": int(len(group)),
            }
            if "frp" in group.columns:
                row["Mean FRP (MW)"] = pd.to_numeric(group["frp"], errors="coerce").mean()
            if "confidence" in group.columns:
                confidence = group["confidence"].astype(str).str.strip().str.lower()
                row["High-confidence observations"] = int(confidence.isin(["h", "high"]).sum())
            comparison_rows.append(row)
        feed_summary = pd.DataFrame(comparison_rows)
        st.dataframe(feed_summary, use_container_width=True, hide_index=True)
        st.caption("Feed totals are separate sensor observations. The same thermal event may be detected by more than one satellite; do not add feed counts as unique incidents.")

    # FRP bands are screening aids only, not official fire-severity classifications.
    if not raw.empty and "frp" in raw.columns:
        frp_frame = raw.copy()
        frp_frame["FRP (MW)"] = frp_values
        frp_frame["Signal band"] = pd.cut(
            frp_frame["FRP (MW)"],
            bins=[-float("inf"), 1, 5, 20, float("inf")],
            labels=["Under 1 MW", "1–5 MW", "5–20 MW", "20+ MW"],
            right=False,
        )
        st.subheader("Detection intelligence")
        band_counts = frp_frame["Signal band"].value_counts(sort=False).rename("Detections")
        st.bar_chart(band_counts)
        st.caption("FRP bands are prioritization aids only. FRP does not establish fire size, danger, or impact.")

    # Daily counts reveal changes across the selected time window.
    if not raw.empty and "acq_date" in raw.columns:
        daily = raw.copy()
        daily["Date"] = pd.to_datetime(daily["acq_date"], errors="coerce").dt.date
        daily_counts = daily.dropna(subset=["Date"]).groupby("Date").size().rename("Detections")
        if not daily_counts.empty:
            st.subheader("Historical activity")
            st.line_chart(daily_counts)
            st.caption("Counts cover the selected satellite feed and look-back window, not every fire event.")

    # Approximate spatial aggregation: 0.1-degree cells, not a scientific cluster algorithm.
    if not raw.empty and {"latitude", "longitude"}.issubset(raw.columns):
        cluster_data = raw.copy()
        cluster_data["latitude"] = pd.to_numeric(cluster_data["latitude"], errors="coerce")
        cluster_data["longitude"] = pd.to_numeric(cluster_data["longitude"], errors="coerce")
        if "frp" in cluster_data.columns:
            cluster_data["frp"] = pd.to_numeric(cluster_data["frp"], errors="coerce")
        cluster_data = cluster_data.dropna(subset=["latitude", "longitude"])
        if not cluster_data.empty:
            cluster_data["Grid latitude"] = (cluster_data["latitude"] * 10).floordiv(1) / 10
            cluster_data["Grid longitude"] = (cluster_data["longitude"] * 10).floordiv(1) / 10
            aggregations = {"Detections": ("latitude", "size")}
            if "frp" in cluster_data.columns:
                aggregations["Mean FRP (MW)"] = ("frp", "mean")
            clusters = cluster_data.groupby(
                ["Grid latitude", "Grid longitude"]
            ).agg(**aggregations).reset_index()
            clusters = clusters[clusters["Detections"] >= 2].sort_values(
                "Detections", ascending=False
            )
            if not clusters.empty:
                st.subheader("Nearby-detection clusters")
                st.dataframe(clusters.head(10), use_container_width=True, hide_index=True)
                st.caption("Approximate 0.1° grid cells. Points in one cell are not necessarily the same incident.")

    left, right = st.columns([1.65, 1])
    with left:
        st.subheader("Observation map")
        st_folium(build_map(filtered), use_container_width=True, height=610, returned_objects=[])
    with right:
        st.subheader("Latest detections")
        if not filtered.empty:
            preferred = [c for c in ["acq_date", "acq_time", "feed_label", "satellite", "instrument", "latitude", "longitude", "confidence", "bright_ti4", "bright_ti5", "frp", "daynight", "scan", "track", "version"] if c in filtered.columns]
            display_rows = filtered.copy()
            if {"acq_date", "acq_time"}.issubset(display_rows.columns):
                display_rows["_date_sort"] = pd.to_datetime(display_rows["acq_date"], errors="coerce")
                display_rows["_time_sort"] = pd.to_numeric(display_rows["acq_time"], errors="coerce").fillna(0)
                display_rows = display_rows.sort_values(["_date_sort", "_time_sort"], ascending=False)
                display_rows = display_rows.drop(columns=["_date_sort", "_time_sort"])
            st.dataframe(display_rows[preferred].head(100), use_container_width=True, height=520)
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
