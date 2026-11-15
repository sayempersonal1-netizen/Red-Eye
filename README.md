# RED EYE 🌐
## Global Commercial, Industrial & Economic Intelligence

RED EYE is a global intelligence platform in development for observing businesses, industrial facilities, infrastructure, commodities and logistics networks. It combines satellite imagery and other permitted public data with geospatial analysis and AI to identify meaningful changes, compare activity over time and produce evidence-backed intelligence.

**RED EYE is not a fire-detection product.** Fire/thermal monitoring is not part of the current product focus.

## Working features in this build

- Global map of registered assets.
- Persistent SQLite asset registry with sector, facility type, location, coordinates and monitoring objective.
- Sentinel-2 Level-2A and Landsat Collection 2 Level-2 scene discovery through the public Element 84 Earth Search STAC API.
- Optional Sentinel Hub OAuth/Process API connector for direct RGB satellite-image retrieval when client credentials and account access are configured.
- Automatic two-date satellite image retrieval and deterministic pixel comparison for registered assets when Sentinel Hub credentials are configured; manual uploads remain a fallback.
- Search imagery by asset coordinates, search radius, date range, dataset and maximum scene cloud cover.
- Scene metadata, thumbnails when provided, direct source asset links and side-by-side visual preview comparison.
- Persisted satellite scene catalogue linked to each monitored asset.
- Evidence log with source, date, finding, confidence and reference URL.
- Cross-source ingestion for Open-Meteo and OpenWeather, OpenStreetMap, NASA Earthdata CMR, Planet catalogue, FRED, EIA, Alpha Vantage and bounded AISstream snapshots when configured.
- One-click per-asset multi-source collection with provider-level failure isolation.
- Evidence-first asset intelligence reports, data-quality checks, statistical anomaly screening and a persistent candidate-alert review centre.
- Multispectral analysis foundation: NDVI vegetation, NDWI water, NDBI built-up indices and two-date spectral change summaries for co-registered reflectance bands.
- CSV exports for assets, satellite scenes and evidence records.
- Sector coverage across energy, retail, maritime, mining, agriculture, manufacturing, logistics and infrastructure.

## Current intelligence operations

- One-click multi-source collection for a registered asset: Sentinel-2 and Landsat scene catalogues, Open-Meteo, OpenStreetMap, configured OpenWeather, FRED, EIA, Alpha Vantage, NASA Earthdata CMR and Planet catalogue access. Each connector fails independently and successful normalized records are persisted.
- Evidence-first asset intelligence reports with data-quality checks, source coverage, robust median/MAD anomaly screening and Markdown/JSON exports. Forecast observations are distinguished from historical observations in freshness checks.
- Statistical deviations are review signals, not verified real-world events. Macro-economic indicators and scene counts are not presented as facility production or sales.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

No API key is required for the current public Sentinel-2 catalogue search.

## Cross-source data ingestion

The Cross-source data page can retrieve historical Open-Meteo reanalysis (no key), nearby mapped features through OpenStreetMap Overpass (no key), NASA Earthdata CMR HLS granule search, Planet PSScene catalogue search, FRED economic observations, EIA electricity and petroleum benchmark data, Alpha Vantage commodity prices and short AISstream live vessel snapshots when the relevant credentials are configured. Records are normalized and stored against the selected asset with provider, observation time, metric, value, units and metadata. Initial robust median/MAD statistical outlier screening is available after at least six observations per series; it reports a statistical deviation, not proof of an operational event. FRED/EIA observations are macro or jurisdiction-level context and are not represented as facility-specific measurements. AISstream snapshots are bounded live samples, not a complete historical vessel archive. OSM features depend on community mapping completeness.

## Data source

- **Element 84 Earth Search STAC API:** `https://earth-search.aws.element84.com/v1`
- **Collection:** `sentinel-2-l2a`
- **Search endpoint:** `POST /search`

Earth Search is a public best-effort catalogue. Service availability, item coverage and asset links can change. Scene-level cloud cover is not a guarantee that the facility area is cloud-free. The catalogue search stores scene metadata and links. When Sentinel Hub credentials and account access are configured, the automatic comparison workflow retrieves two Sentinel-2 RGB mosaics directly and runs deterministic pixel comparison; full archive scene downloads, rigorous cloud masking and geospatial co-registration remain under development.

## Database and deployment notes

The app uses SQLite at `data/redeye.db` by default. Set `REDEYE_DB_PATH` to choose another writable path. SQLite is suitable for this single-instance prototype and local development.

**Important:** Streamlit Community Cloud's local filesystem is not a durable production database. For reliable long-term data retention after redeployments or instance replacement, configure a managed PostgreSQL/PostGIS database and migrate the storage layer before treating the hosted app as a permanent registry. Do not store secrets in the repository.

## Intelligence sectors

1. Oil and energy: refineries, storage terminals, fuel depots, LNG, power and pipeline infrastructure.
2. Commercial and retail: stores, malls, distribution centers, warehouses and fulfillment facilities.
3. Maritime and shipping: ports, container terminals, shipyards, vessels and chokepoints.
4. Mining and raw materials: mines, processing plants, excavation and stockpiles.
5. Agriculture and food: crops, plantations, irrigation, grain storage and processing.
6. Manufacturing and industry: factories, steel, cement, chemical and semiconductor facilities.
7. Transportation and logistics: airports, rail yards, truck terminals and distribution hubs.
8. Infrastructure and environment: dams, reservoirs, construction, land-use change and environmental conditions.

## Roadmap

1. **Completed foundation:** persistent asset registry, evidence log and Sentinel-2 scene discovery.
2. Expand automatic historical image retrieval, cloud/quality masking, geospatial co-registration and validated change measurements.
3. Sector-specific computer vision for facilities and observable physical activity.
4. Additional imagery and permitted public-data connectors (for example AIS, public company disclosures and government statistics).
5. Historical baselines, anomaly scoring, cross-location comparisons and evidence-linked reports.
6. Scheduled ingestion, notifications, managed database, auditability, backups and production deployment.

## Analytical limitations

Satellite imagery is intermittent, not continuous. Cloud, revisit intervals, spatial resolution, seasonality and viewing geometry affect what can be assessed. A scene match or visible site change does not establish sales, revenue, production or internal operational status. RED EYE must distinguish observed evidence from estimates and inference, preserve provenance, and communicate uncertainty.


## API credentials and integrations

The **API & integrations** page is the permanent credential reference for RED EYE. Configure values in Streamlit Community Cloud under **Manage app → Settings → Secrets**. The application reads them at runtime through `redeye_secrets.py`; it never displays the secret values.

The vault groups optional credentials by the RED EYE data domains: Earth observation, geospatial mapping, maritime/logistics, weather/environment, economic/commodity data and AI. A provider can accept a single credential or multiple credentials as a TOML list. See `.streamlit/secrets.toml.example` for the complete placeholder catalogue.

The existing NASA FIRMS `MAP_KEY` name is recognized for compatibility. Its presence does not activate fire monitoring; fire/thermal detection remains outside RED EYE's current product scope. The public Earth Search Sentinel-2/Landsat catalogue requires no API key. Credentials only become operational when the corresponding connector is implemented.

Never commit a real `secrets.toml`, add credentials to source code, or share them in chat. Credentials configured in Streamlit are available to the deployed RED EYE application, not directly to ChatGPT.


### OPIE Earth-observation connector

RED EYE recognizes `OPIE_API_KEY` in the central credential vault. When configured, the API & integrations page automatically performs a cached authentication ping using OPIE's documented `/opie/pingauth` endpoint and the `opie-key` header. This verifies authentication only; it does not claim that every OPIE data product is already integrated. Product-specific requests will be added against OPIE's API reference, and OPIE fire/thermal products are excluded from RED EYE's scope.

OPIE documentation: https://opie.earth/documentation/


### Sentinel Hub connector

Configure `SENTINEL_HUB_CLIENT_ID` and `SENTINEL_HUB_CLIENT_SECRET` in Streamlit Secrets to enable automatic Sentinel-2 RGB retrieval for registered asset coordinates. RED EYE obtains a short-lived OAuth token and requests a least-cloudy mosaic within a date window around each target date. The image-comparison page can retrieve both dates and run the deterministic comparison without manual uploads. Availability, quota and processing limits remain subject to the Sentinel Hub account. Authentication and retrieval are implemented in `redeye_sentinelhub.py`.
