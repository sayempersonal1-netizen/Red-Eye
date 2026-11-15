from datetime import date, timedelta

import folium
import pandas as pd
import streamlit as st
from folium.plugins import Fullscreen
from streamlit_folium import st_folium

st.set_page_config(page_title="RED EYE | Global Intelligence", page_icon="🌐", layout="wide")

st.markdown("""
<style>
.block-container {padding-top:1.35rem;padding-bottom:2rem;max-width:1600px}
[data-testid="stMetric"] {background:rgba(120,130,150,.08);padding:13px;border-radius:12px}
div[data-testid="stMetricValue"] {font-size:1.65rem}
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
    "Sentinel-2 true colour (10m)": "Sentinel-2_L1C_Mosaic",
    "VIIRS corrected reflectance": "VIIRS_SNPP_CorrectedReflectance_TrueColor",
    "MODIS Terra corrected reflectance": "MODIS_Terra_CorrectedReflectance_TrueColor",
    "MODIS Aqua corrected reflectance": "MODIS_Aqua_CorrectedReflectance_TrueColor",
}

if "assets" not in st.session_state:
    st.session_state.assets = []
if "observations" not in st.session_state:
    st.session_state.observations = []

st.title("🌐 RED EYE")
st.caption("GLOBAL COMMERCIAL · INDUSTRIAL · ECONOMIC INTELLIGENCE")
st.markdown(
    "A platform for monitoring real-world businesses, facilities, infrastructure and supply-chain "
    "activity using satellite imagery, public datasets, geospatial analysis and AI."
)

with st.sidebar:
    st.header("Workspace")
    page = st.radio("Navigate", ["Global overview", "Asset registry", "Observation log", "Platform roadmap"], label_visibility="collapsed")
    st.divider()
    st.caption("RED EYE is being built in stages. Only connected data sources produce live observations; unconnected modules are clearly marked.")

if page == "Global overview":
    assets = st.session_state.assets
    observations = st.session_state.observations
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Registered assets", len(assets))
    c2.metric("Sectors represented", len({a["sector"] for a in assets}))
    c3.metric("Recorded observations", len(observations))
    c4.metric("Live data integrations", "0", help="No external operational data feeds are currently connected in this refocused build.")

    st.subheader("Global asset map")
    left, right = st.columns([1.8, 1])
    with right:
        st.markdown("**Satellite imagery context**")
        layer_label = st.selectbox("Imagery layer", list(GIBS_LAYERS))
        imagery_date = st.date_input("Imagery date", value=date.today() - timedelta(days=2), max_value=date.today())
        show_imagery = st.checkbox("Show imagery layer", value=True)
        st.caption("Imagery availability and acquisition dates vary by layer. A basemap is visual context, not proof of facility activity.")
        st.divider()
        st.markdown("**Monitoring coverage**")
        if assets:
            summary = pd.Series([a["sector"] for a in assets]).value_counts()
            st.dataframe(summary.rename_axis("Sector").rename("Assets").reset_index(), use_container_width=True, hide_index=True)
        else:
            st.info("No monitored assets registered yet. Add facilities in Asset registry to begin building coverage.")
    with left:
        m = folium.Map(location=[20, 0], zoom_start=2, tiles="CartoDB dark_matter", control_scale=True)
        if show_imagery:
            layer = GIBS_LAYERS[layer_label]
            gibs_url = (
                "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
                f"{layer}/default/{imagery_date.isoformat()}/"
                "GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg"
            )
            folium.TileLayer(
                tiles=gibs_url, attr="NASA GIBS", name=layer_label,
                overlay=True, control=True, opacity=0.82, max_zoom=9,
            ).add_to(m)
        for asset in assets:
            folium.Marker(
                [asset["latitude"], asset["longitude"]],
                tooltip=asset["name"],
                popup=folium.Popup(
                    f"<b>{asset['name']}</b><br>{asset['sector']} · {asset['asset_type']}<br>{asset['location']}<br>Status: Registered; live monitoring not yet connected",
                    max_width=300,
                ),
                icon=folium.Icon(color="cadetblue", icon="industry", prefix="fa"),
            ).add_to(m)
        folium.LayerControl(collapsed=True).add_to(m)
        Fullscreen(position="topleft").add_to(m)
        st_folium(m, use_container_width=True, height=570, returned_objects=[])

    st.subheader("Intelligence sectors")
    sector_cols = st.columns(4)
    sector_descriptions = [
        ("Oil & energy", "Refineries, tank farms, terminals, LNG and power infrastructure"),
        ("Commercial & retail", "Retail networks, malls, warehouses and fulfillment centers"),
        ("Maritime & shipping", "Ports, container yards, vessels, shipyards and chokepoints"),
        ("Mining & raw materials", "Mines, processing facilities, excavation and stockpiles"),
        ("Agriculture & food", "Crop conditions, plantations, irrigation and grain facilities"),
        ("Manufacturing & industry", "Factories, steel, cement, chemicals and semiconductor sites"),
        ("Transportation & logistics", "Airports, rail yards, truck terminals and distribution hubs"),
        ("Infrastructure & environment", "Dams, construction, land-use change and environmental conditions"),
    ]
    for i, (name, desc) in enumerate(sector_descriptions):
        with sector_cols[i % 4]:
            st.markdown(f"**{name}**")
            st.caption(desc)

elif page == "Asset registry":
    st.subheader("Asset registry")
    st.write("Create a structured watchlist of facilities and locations RED EYE should analyze. Registration does not imply that live monitoring is active.")
    sector = st.selectbox("Sector", SECTORS, key="asset_sector")
    with st.form("asset_form", clear_on_submit=True):
        name = st.text_input("Asset / facility name", placeholder="e.g. Port of Rotterdam")
        asset_type = st.selectbox("Asset type", ASSET_TYPES[sector])
        location = st.text_input("Location", placeholder="City, region, country")
        a, b = st.columns(2)
        latitude = a.number_input("Latitude", min_value=-90.0, max_value=90.0, value=0.0, format="%.6f")
        longitude = b.number_input("Longitude", min_value=-180.0, max_value=180.0, value=0.0, format="%.6f")
        notes = st.text_area("Monitoring objective", placeholder="What should RED EYE measure or watch for at this location?")
        submitted = st.form_submit_button("Register asset", type="primary")
        if submitted:
            if not name.strip() or not location.strip():
                st.error("Enter an asset name and location.")
            else:
                st.session_state.assets.append({
                    "name": name.strip(), "sector": sector, "asset_type": asset_type,
                    "location": location.strip(), "latitude": float(latitude),
                    "longitude": float(longitude), "monitoring_objective": notes.strip(),
                })
                st.success(f"Registered {name.strip()} for the current session.")

    st.divider()
    assets = st.session_state.assets
    if assets:
        df = pd.DataFrame(assets)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button("Export asset registry (CSV)", df.to_csv(index=False).encode("utf-8"), "red-eye-asset-registry.csv", "text/csv")
        if st.button("Clear session asset registry"):
            st.session_state.assets = []
            st.rerun()
    else:
        st.info("Your registry is empty. Add the first asset above.")
    st.warning("Current prototype stores registry entries in Streamlit session memory only. Export the CSV to preserve them; persistent database storage is a planned platform component.")

elif page == "Observation log":
    st.subheader("Evidence and observation log")
    st.write("A central record of what was observed, when it was observed, where the evidence came from, and how confident the assessment is.")
    assets = st.session_state.assets
    if not assets:
        st.info("Register an asset first.")
    else:
        with st.form("observation_form", clear_on_submit=True):
            selected_asset = st.selectbox("Asset", [a["name"] for a in assets])
            observed_on = st.date_input("Observation date", value=date.today())
            source = st.selectbox("Evidence source", ["Satellite imagery", "AIS / vessel data", "Public company / facility data", "Government / statistical dataset", "Other"])
            observation_type = st.selectbox("Observation type", ["Baseline established", "Visible site change", "Activity estimate", "Infrastructure change", "Anomaly for review", "Other"])
            finding = st.text_area("What was observed?", placeholder="Describe the observable evidence. Separate facts from interpretation.")
            confidence = st.select_slider("Assessment confidence", options=["Low", "Medium", "High"])
            source_reference = st.text_input("Source reference / URL", placeholder="Dataset, image ID, timestamp or public URL")
            save_observation = st.form_submit_button("Save observation", type="primary")
            if save_observation:
                if not finding.strip():
                    st.error("Describe the observation before saving.")
                else:
                    st.session_state.observations.append({
                        "asset": selected_asset, "date": observed_on.isoformat(),
                        "source": source, "type": observation_type, "finding": finding.strip(),
                        "confidence": confidence, "source_reference": source_reference.strip(),
                    })
                    st.success("Observation saved for this session.")
    if st.session_state.observations:
        odf = pd.DataFrame(st.session_state.observations)
        st.dataframe(odf, use_container_width=True, hide_index=True)
        st.download_button("Export observation log (CSV)", odf.to_csv(index=False).encode("utf-8"), "red-eye-observations.csv", "text/csv")
    st.caption("An observation is not automatically a verified operational fact. Every future AI assessment must retain timestamps, source references, uncertainty and human-review status.")

else:
    st.subheader("Platform roadmap")
    st.write("The build is organized around the full RED EYE mission. Modules are not presented as live until their data pipelines and analysis have been implemented and validated.")
    roadmap = [
        ("1. Global asset registry", "Facility records, coordinates, sectors, areas of interest and monitoring objectives.", "Foundation"),
        ("2. Earth-observation pipeline", "Discover and retrieve suitable Sentinel / Landsat / other imagery; store metadata, timestamps and provenance.", "Next"),
        ("3. Historical baselines", "Build repeat-observation histories for each registered site and account for image resolution, cloud and revisit gaps.", "Planned"),
        ("4. AI geospatial analysis", "Facility-specific object detection, segmentation, change detection and activity estimation.", "Planned"),
        ("5. Cross-source intelligence", "Integrate permitted AIS, ports, company disclosures, trade, weather, environmental and public datasets.", "Planned"),
        ("6. Anomaly and trend engine", "Compare sites with their own baselines and relevant peers; score changes with explainable confidence.", "Planned"),
        ("7. Intelligence products", "Maps, facility profiles, sector dashboards, evidence-backed reports and configurable alerts.", "Planned"),
        ("8. Production platform", "Persistent database, scheduled jobs, access control, audit trail, APIs and scalable deployment.", "Planned"),
    ]
    for title, description, status in roadmap:
        with st.container(border=True):
            a, b = st.columns([4, 1])
            a.markdown(f"**{title}**")
            a.caption(description)
            b.markdown(f"**{status}**")
    st.divider()
    st.markdown("**Core engineering principles**")
    st.markdown(
        "- Distinguish directly observed evidence from AI inference and business interpretation.\n"
        "- Never infer sales, revenue, production or operational status from imagery alone.\n"
        "- Store source, timestamp, spatial resolution, processing version and confidence with every result.\n"
        "- Compare like with like: sensor, season, viewing geometry, resolution and cloud conditions matter.\n"
        "- Treat satellite revisit and public-data availability as constraints; do not imply uninterrupted observation."
    )

st.divider()
st.caption("RED EYE · Early platform foundation · External operational data integrations are not yet connected.")
