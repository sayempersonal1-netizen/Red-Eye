# RED EYE 🌐
## Global Commercial, Industrial & Economic Intelligence

RED EYE is a global intelligence platform in development for observing businesses, industrial facilities, infrastructure, commodities and logistics networks. It combines satellite imagery and other permitted public data with geospatial analysis and AI to identify meaningful changes, compare activity over time and produce evidence-backed intelligence.

**RED EYE is not a fire-detection product.** Fire/thermal monitoring is not part of the current product focus.

## Working features in this build

- Global map of registered assets.
- Operations overview with live asset, alert, satellite-scene, external-measurement and raster-product counts; data-stream freshness; analyst work queue; per-asset evidence coverage; recent collection activity; sector breakdown and CSV inventory export.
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
- Portfolio intelligence workspace with an explainable analyst review queue, cross-asset repeated-deviation screening, sector evidence coverage and exportable portfolio brief.
- Oil market intelligence workspace with WTI/Brent historical series, benchmark momentum, Brent–WTI spread and explicit separation of price trends from physical supply/demand assessment.
- Automatic public STAC COG raster ingestion for Sentinel-2 and Landsat, common-grid reprojection, SCL/QA_PIXEL masking, reflectance scale handling and two-date NDVI/NDWI/NDBI change analysis.
- Scheduled background asset and raster monitoring through a separate APScheduler worker; public Sentinel-2 raster comparison works without Sentinel Hub credentials.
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

Public Sentinel-2 and Landsat catalogue search and COG-based raster analysis do not require Sentinel Hub credentials, subject to catalogue coverage and accessible source assets. Sentinel Hub credentials unlock the separate Process API mosaics.

## Autonomous monitoring status

The scheduled collection and raster worker is a separate long-running process. It writes a heartbeat and the timestamps of completed collection/raster cycles to the shared database; the dashboard reads this record and reports the worker as online, stale or not detected. This prevents the UI from presenting scheduled monitoring as active merely because worker code exists.

**Important deployment distinction:** the Streamlit Community Cloud app does not start the Docker Compose worker. The worker is active only when the separate `worker` service is deployed and running with the same persistent database, object store and provider credentials as the web app. The Streamlit app can still be used for viewing stored intelligence, but its on-demand collection button is not a substitute for continuous background monitoring. Do not treat the platform as fully autonomous until the dashboard confirms a recent worker heartbeat and completed cycles.

The product direction is automation-first: curated starter targets are seeded automatically, collection and screening run in the background, and the user-facing home screen prioritizes discoveries, evidence, cross-sector changes and review priorities. Asset registration is an administrative capability—not the normal operating workflow.

## Persistent production deployment

The Docker Compose stack runs four services:

- **PostGIS:** PostgreSQL with spatial geometry support for the asset registry.
- **MinIO:** S3-compatible durable storage for GeoTIFF and analysis-report artifacts.
- **Streamlit app:** RED EYE operator dashboard.
- **Background worker:** APScheduler-driven cross-source collection and automatic raster monitoring.

For a self-hosted Linux server with Docker Engine and the Compose plugin:

1. Copy `.env.example` to `.env`.
2. Replace the PostgreSQL and MinIO example passwords with strong unique values. Keep the `.env` file private; never commit it.
3. Add provider credentials to `.env` as required. Public Earth Search raster analysis does not require Sentinel Hub credentials; Sentinel Hub enables the higher-resolution Process API path.
4. Start the stack with `docker compose up -d --build`.
5. Open `http://YOUR_SERVER:8501`. Restrict access with a firewall and HTTPS reverse proxy before exposing it publicly.

If you are migrating an existing SQLite deployment, copy its database to `data/redeye.db` and its `data/objects` directory to the same server, then run the one-time migration after the stack is available:

```bash
docker compose run --rm -v "$PWD/data:/app/data" app python redeye_migrate.py
```

The migration remaps existing assets, evidence, scenes, observations, alerts and raster-product records into PostGIS, and uploads local raster artifacts to MinIO when configured. Keep a backup of the source database and object directory until the migration is verified.

The worker defaults to daily collection and daily raster checks to limit provider quota usage. Tune the `REDEYE_MONITOR_*` and `REDEYE_RASTER_*` settings after checking each provider's plan and rate limits. PostgreSQL and MinIO use named Docker volumes for persistence.

**Deployment boundary:** the existing Streamlit Community Cloud instance does not automatically acquire this PostGIS database, MinIO storage or background worker. The Compose stack must be deployed on a persistent server (or equivalent managed services) and its app URL configured separately. The repository contains the deployment configuration; it does not provision a server, DNS, TLS certificate or cloud account.

## Cross-source data ingestion

The Cross-source data page can retrieve historical Open-Meteo reanalysis (no key), nearby mapped features through OpenStreetMap Overpass (no key), NASA Earthdata CMR HLS granule search, Planet PSScene catalogue search, FRED economic observations, EIA electricity and petroleum benchmark data, Alpha Vantage commodity prices and short AISstream live vessel snapshots when the relevant credentials are configured. Records are normalized and stored against the selected asset with provider, observation time, metric, value, units and metadata. Initial robust median/MAD statistical outlier screening is available after at least six observations per series; it reports a statistical deviation, not proof of an operational event. FRED/EIA observations are macro or jurisdiction-level context and are not represented as facility-specific measurements. AISstream snapshots are bounded live samples, not a complete historical vessel archive. OSM features depend on community mapping completeness.

## Data source

- **Element 84 Earth Search STAC API:** `https://earth-search.aws.element84.com/v1`
- **Collection:** `sentinel-2-l2a`
- **Search endpoint:** `POST /search`

Earth Search is a public best-effort catalogue. Service availability, item coverage and asset links can change. Scene-level cloud cover is not a guarantee that the facility area is cloud-free. The catalogue search stores scene metadata and links. RED EYE can also retrieve public Cloud-Optimized GeoTIFF (COG) band assets, reproject two dated scenes onto the same grid, apply available Sentinel-2 SCL or Landsat QA_PIXEL masks, calculate NDVI/NDWI/NDBI change metrics and persist source GeoTIFFs plus JSON reports without a commercial imagery API key. Sentinel Hub OAuth is an optional alternative for least-cloud mosaics. Process API mosaics represent a requested time window and do not expose the exact contributing acquisition timestamp in this implementation.

## Database and deployment notes

The app uses SQLite at `data/redeye.db` for local development by default. Set `DATABASE_URL` to use PostgreSQL; the production adapter creates PostGIS geometry for registered assets and adds a spatial index. Large raster products are stored through the local object-store adapter or S3-compatible storage configured with `REDEYE_S3_*` variables.

**Important:** Streamlit Community Cloud's local filesystem is not a durable production database. For reliable long-term data retention after redeployments or instance replacement, configure a managed PostgreSQL/PostGIS database and migrate the storage layer before treating the hosted app as a permanent registry. Do not store secrets in the repository.

## Self-hosted production stack

The repository includes a Docker Compose deployment with separate Streamlit and scheduled-worker containers, PostgreSQL/PostGIS for durable relational and spatial storage, and MinIO (S3-compatible) object storage for large GeoTIFF and JSON analysis artifacts.

1. Copy `.env.example` to `.env` and replace the local database and object-store passwords with strong URL-safe values.
2. Add Sentinel Hub OAuth credentials (`SENTINEL_HUB_CLIENT_ID` and `SENTINEL_HUB_CLIENT_SECRET`) to enable automatic multispectral processing. Add other provider credentials only where the corresponding account access exists.
3. Start the data services first: `docker compose up -d postgres minio minio-init`.
4. Build the application image: `docker compose build app`.
5. If migrating an existing local SQLite database, run `docker compose run --rm app python redeye_migrate.py` before starting the web app. The migration utility maps linked asset records and can copy local raster artifacts into the configured S3-compatible store.
6. Start the app and worker: `docker compose up -d app worker`.
7. Open the app at `http://localhost:8501`. MinIO administration is available at `http://localhost:9001`.
8. Inspect the worker with `docker compose logs -f worker`.

The worker performs scheduled provider collection and a separate daily Sentinel-2 multispectral comparison for each registered asset. It uses public Earth Search COG scenes without a Sentinel Hub key and falls back to that route if Sentinel Hub processing fails. Configure Sentinel Hub OAuth only if you want the optional Process API mosaic route. Tune intervals, search radius, cloud threshold and output resolution with the `REDEYE_*` environment settings. Provider quotas, account entitlements, image availability and operating costs still apply.

The default local Docker passwords are examples only. Do not expose MinIO/PostgreSQL administration ports publicly without TLS, firewall rules, strong credentials and an operational backup policy. This Compose stack is a self-hosted single-node deployment baseline, not a high-availability managed service.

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

## Intelligence desk and global collection

The default Overview is an intelligence operations desk rather than a map-first landing page. It exposes a multi-asset collection sweep, provider-level run outcomes, the latest normalized intelligence feed, provider coverage, and a numeric signal explorer. Operators can select multiple registered assets and run the existing isolated connector pipeline across them. The map is available as a secondary panel with a dated NASA GIBS browse-imagery overlay.

The sweep currently invokes the implemented Open-Meteo, NASA POWER daily climate/solar data, OpenWeather (when configured), OpenStreetMap, Sentinel-2/Landsat catalogue, FRED, EIA, Alpha Vantage, NASA Earthdata CMR, Planet catalogue and AISstream connectors where applicable and configured. It persists successful normalized observations. It does not imply every credentialed service is fully integrated: OPIE currently has an authentication check only, and NASA EPIC provides full-disk planetary imagery rather than facility-resolution observations. NASA GIBS provides browse tiles for visual context, not source rasters for measurement.


### API usefulness and credential safety

The asset collection pipeline now selects a relevant commodity benchmark by asset sector instead of attaching WTI prices to unrelated retail, agriculture or mining sites: energy/transport assets receive WTI context, mines receive copper, agriculture/food sites receive wheat, and manufacturing sites receive aluminum. FRED and EIA petroleum benchmarks are limited to relevant energy and transport sectors. This reduces irrelevant records and unnecessary provider calls.

Planet integration now goes beyond catalogue metadata: RED EYE can retrieve authenticated scene thumbnails for visual review and inspect each scene's available asset products, activation status and download readiness. The entitlement check does not activate or download paid products; Planet download quota and account permissions remain under the user's control. The Planet Data API documents these item, asset and preview capabilities: https://docs.planet.com/develop/apis/data/items/

Provider error messages redact configured query-string credentials before they reach the interface or persisted run diagnostics. NASA EPIC errors receive the same protection. The test suite includes credential-leak regression checks.

## Operations dashboard and asset intelligence

The Overview workspace provides a global asset map, collection-health indicators, operational inventory, recent collection activity, sector coverage and a direct drill-down into an asset profile.

Under Monitor → Asset intelligence, each registered location has a consolidated evidence dossier containing:
- Satellite catalogue history and scene references.
- Stored raster change products and product manifests.
- Cross-source measurements with provider, timestamp, unit and metadata.
- Analyst observations and their source references.
- Candidate statistical alerts and review status.
- A unified evidence timeline with filters and CSV exports.
- Downloadable JSON and Markdown evidence dossiers.

The profile's evidence-coverage percentage is only a count of evidence streams containing records. It is not an operational activity score, confidence score or quality assessment. Satellite scene metadata is not proof of facility activity, spectral changes require contextual interpretation, and statistical alerts are candidates for analyst review.

## Asset-independent global discovery

RED EYE now has a separate global discovery catalogue that does not depend on the manually curated asset directory. Open **Intelligence → Global discovery** to view discovered places, live vessel observations and global market series. The normal Overview also triggers any due global collection cycle automatically when opened.

- **OpenStreetMap Overpass:** incrementally scans a deterministic global grid of bounded 10-degree tiles for mapped industrial, commercial, port, airport, rail, power and logistics features. Results are stored as source-attributed discovery candidates, not silently promoted to verified assets.
- **AISstream:** rotates short live samples across major shipping corridors and stores vessel identities and reported positions independently of asset records. It is a sampled corridor feed, not a complete worldwide archive.
- **FRED:** retrieves a selected macroeconomic and FX series set (oil, major exchange rates, industrial production, retail sales, CPI, unemployment and Treasury yields) into the global time series store.
- **Alpha Vantage:** rotates through commodity series (WTI, Brent, natural gas, copper, aluminium, wheat, corn, cotton, sugar and coffee), requesting four monthly series per daily cycle to respect provider quotas.

Global discoveries and observations have their own persistent tables and do not require manual asset registration. The separate worker schedules global collection using REDEYE_GLOBAL_DISCOVERY_INTERVAL_MINUTES (default 60). On Streamlit Community Cloud, where the separate worker is not running, opening the Overview or Global discovery workspace can initiate a due on-demand cycle; collection is not continuous while the app is closed. For always-on operation, deploy the worker with the same persistent database and provider credentials as the app.

