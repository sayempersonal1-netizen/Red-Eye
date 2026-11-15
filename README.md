# RED EYE 🌐
## Global Commercial, Industrial & Economic Intelligence

RED EYE is being developed as a global intelligence platform for observing businesses, industrial facilities, infrastructure, commodities and logistics networks. It combines satellite and other permitted public data with geospatial analytics and AI to identify meaningful changes, compare activity over time, and produce evidence-backed intelligence.

**This is not a fire-detection product.** Thermal/fire-related datasets are not part of the current product focus.

## Current foundation

The current Streamlit application is a platform scaffold, not a finished global intelligence system. It provides:

- A global map with optional NASA GIBS imagery as visual context.
- A sector-based asset registry for facilities and locations.
- A map of registered assets.
- A structured observation log that records evidence source, date, finding, confidence and source reference.
- CSV export for asset and observation records.
- A roadmap that distinguishes implemented foundations from planned integrations.

The current registry and observation log live in Streamlit session memory. Export the CSV files to preserve entries. Persistent database storage is planned.

## Intelligence sectors

1. Oil and energy: refineries, storage terminals, fuel depots, LNG, power and pipeline infrastructure.
2. Commercial and retail: stores, malls, distribution centers, warehouses and fulfillment facilities.
3. Maritime and shipping: ports, container terminals, shipyards, vessels and chokepoints.
4. Mining and raw materials: mines, processing plants, excavation and stockpiles.
5. Agriculture and food: crops, plantations, irrigation, grain storage and processing.
6. Manufacturing and industry: factories, steel, cement, chemical and semiconductor facilities.
7. Transportation and logistics: airports, rail yards, truck terminals and distribution hubs.
8. Infrastructure and environment: dams, reservoirs, construction, land-use change and environmental conditions.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

No NASA FIRMS key or other API key is required for this foundation build. NASA GIBS imagery is accessed through its public tile service; layer and date availability can vary.

## Deployment

Deploy the repository on Streamlit Community Cloud using `app.py` as the entry point. No secrets are required for the current scaffold.

## Planned architecture

- **Asset registry:** canonical facilities, geometries, sector taxonomy, identifiers and monitoring objectives.
- **Data discovery and ingestion:** discover imagery and permitted public datasets by asset, geography and time.
- **Evidence store:** preserve raw source references, acquisition timestamps, spatial resolution, processing metadata and provenance.
- **Geospatial processing:** imagery preparation, cloud/quality screening, alignment, segmentation and feature extraction.
- **AI analysis:** asset-specific object detection, change detection, activity estimation and anomaly scoring.
- **Cross-source fusion:** combine satellite observations with sources such as AIS, public company disclosures, government statistics, trade, weather and environmental data where licensing and access permit.
- **Intelligence layer:** historical baselines, trend comparisons, confidence/uncertainty, human review and explainable assessments.
- **Delivery:** global maps, facility profiles, sector dashboards, reports, APIs and configurable alerts.

## Development roadmap

1. Build a persistent asset and area-of-interest registry.
2. Implement a satellite imagery discovery and ingestion pipeline (starting with Sentinel-2 and Landsat).
3. Create repeatable historical imagery baselines for selected facilities.
4. Add geospatial change detection and sector-specific analysis.
5. Add public-data integrations such as AIS and company/facility datasets.
6. Build explainable anomaly scoring, cross-location comparisons and reporting.
7. Add scheduling, alerting, auditability, access control and production infrastructure.

## Important analytical limitations

Satellite images are intermittent observations, not continuous video. Clouds, revisit intervals, sensor resolution, viewing geometry and licensing affect what can be assessed. Imagery alone cannot establish sales, revenue, production volumes or a company's internal operational status. RED EYE must label direct observations separately from estimates and inferences, retain source provenance, and expose confidence and uncertainty.
