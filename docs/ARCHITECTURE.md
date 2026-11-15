# RED EYE — Platform Architecture

## Product
Global commercial, industrial, economic, environmental and logistical intelligence. Monitor registered real-world assets and locations, assemble permitted observations, compare them with historical baselines and produce explainable intelligence.

## Implemented foundation
- Streamlit interface and global asset map.
- SQLite asset registry, evidence records and satellite scene catalogue.
- Element 84 Earth Search STAC API discovery for Sentinel-2 L2A by asset point buffer, date range and cloud-cover threshold.
- Optional Sentinel Hub OAuth/Process API connector for retrieving RGB Sentinel-2 L2A mosaics around requested observation dates.
- Automatic two-date image retrieval and deterministic pixel comparison for registered assets when Sentinel Hub credentials are configured.
- Source-linked scene metadata and CSV exports.
- Normalized cross-source ingestion and SQLite persistence for Open-Meteo historical weather, OpenStreetMap Overpass mapped infrastructure, FRED economic series, EIA electricity statistics and bounded AISstream live vessel snapshots.

## Cross-source ingestion

`redeye_data.py` implements provider adapters with explicit source metadata and normalized observations. `external_observations` stores source, timestamp, metric, value, units and JSON provenance, with idempotent upserts per asset. Public Open-Meteo and Overpass connectors require no key; NASA CMR, Planet, FRED, EIA, Alpha Vantage and AISstream use credentials from the central vault. Economic data are contextual at their source geography and must not be relabeled as asset-level measurements. AISstream is a bounded live capture rather than a historical archive.

## Collection and reporting

`redeye_pipeline.py` orchestrates a best-effort multi-provider collection run for a selected asset. Providers execute independently; successful records are normalized into the external-observation store, while satellite scene metadata is stored in the scene catalogue. The Streamlit control is user-triggered, not a background scheduler.

`redeye_intelligence.py` synthesizes asset reports, checks coordinate/timestamp/numeric/provenance/freshness quality, groups metrics by source and series, and applies the robust median/MAD screening engine. Reports are downloadable as Markdown and JSON. Forecast records are excluded from observed-data freshness and future-observation integrity checks.

## Multispectral analysis foundation

`redeye_vision.py` implements deterministic NDVI vegetation, NDWI water and NDBI built-up indices. `redeye_raster.py` now reads public Earth Search COG bands for Sentinel-2 and Landsat, reprojects both dates onto a shared EPSG:3857 grid, applies Sentinel SCL or Landsat QA_PIXEL masks where present, applies STAC reflectance scale/offset metadata and calculates two-date index changes. The public path uses a bounded analysis grid rather than downloading entire global scenes; it preserves source scene IDs, timestamps, QA availability and cloud metadata.

## Production data and raster pipeline

The storage layer supports SQLite for local development and PostgreSQL with PostGIS when `DATABASE_URL` is configured. PostgreSQL initialization creates a WGS84 geometry point from each asset's longitude/latitude, maintains it with a trigger, and indexes it with GiST. Existing storage operations use a compatibility adapter for parameterized SQL and conflict handling.

`redeye_raster.py` requests six Sentinel-2 L2A bands (red, green, blue, NIR, SWIR and SCL) from the Sentinel Hub Process API as a georeferenced GeoTIFF. It masks SCL classes outside vegetation, bare soil and water, computes NDVI/NDWI/NDBI and compares index layers only when CRS and affine transforms match. Process API mosaics are least-cloud composites within a requested time window; source acquisition timestamps are not asserted when unavailable.

`redeye_raster_pipeline.py` supports both Sentinel Hub Process API mosaics and public STAC COG scene pairs. It persists source GeoTIFFs and JSON change reports to local or S3-compatible object storage, records reproducibility metadata in Postgres/SQLite and writes index/change metrics to the observation store. `redeye_worker.py` runs periodic provider collection and scheduled raster monitoring; when Sentinel Hub OAuth is not configured, it automatically searches public Sentinel-2 scenes and compares the latest scene with a historical reference.

The Docker Compose deployment provides PostgreSQL/PostGIS, MinIO, the Streamlit application and a separate worker. Configure credentials and passwords outside the repository. For internet-facing production, add TLS termination, identity and access management, network restrictions, managed secrets, backups, restore drills, metrics/log aggregation, retention policies and horizontally scalable job orchestration.

## Production runtime

The self-hosted Compose deployment defines a PostGIS database, MinIO S3-compatible object store, Streamlit web process and independent APScheduler worker. The storage layer supports SQLite for lightweight local use and PostgreSQL/PostGIS through `DATABASE_URL`; geospatial point geometry is synchronized from asset longitude/latitude. Large raster products are stored as GeoTIFF objects, while database rows retain provenance and object references.

The worker runs cross-source collection and multispectral monitoring on separate configurable intervals. When Sentinel Hub OAuth is unavailable, it falls back to public Earth Search Sentinel-2 COG scenes and runs raster comparison without a paid imagery API. The public COG path is limited by catalogue availability, source asset accessibility and the selected scene's pixel quality. The Sentinel Hub Process API path is available when an entitled account is configured.

## Explicit production gaps

The current hosted single-instance Streamlit/SQLite deployment is not a production-grade global monitoring backend. A self-hosted PostGIS/MinIO/worker Compose stack is now defined, but still needs deployment to a persistent server and operational hardening. Sector-specific computer vision, complete OPIE product integration, event correlation, outbound alert delivery, user authentication/authorization, high-availability distributed job orchestration, backups/restore drills and production observability remain unfinished. Sentinel Hub processing is account- and quota-dependent; public STAC COG availability and resolution vary by scene.

## Core entities
- **Asset:** canonical facility/location identity, sector, type, coordinates, geometry, aliases and monitoring objectives.
- **AOI:** point, polygon or corridor defining a monitored geography.
- **Source:** provider, dataset, license/terms, access method and update characteristics.
- **Scene:** STAC item ID, collection, acquisition time, cloud cover, footprint and asset links.
- **Observation:** immutable source-linked record with acquisition time, geometry, resolution and quality metadata.
- **Analysis:** algorithm/model version, inputs, outputs, confidence, uncertainty and review state.
- **Signal:** candidate change or anomaly with evidence links and comparison baseline.
- **Report:** generated narrative and visualizations linked to observations and analysis records.

## Processing flow
1. Register an asset or AOI.
2. Discover eligible imagery and public datasets for its geography and time range.
3. Ingest source metadata and preserve source identifiers and provenance.
4. Apply quality checks, georeferencing/alignment and cloud/coverage screening.
5. Extract asset-specific features and compare observations against a suitable historical baseline.
6. Generate candidate changes, activity estimates or anomalies with confidence and limitations.
7. Validate high-impact signals and distinguish observation from inference.
8. Publish facility profiles, maps, sector summaries, reports and alerts.

## Data strategy
- **Earth observation:** Sentinel-2, Landsat and other suitable open imagery; choose sensor based on spatial resolution, revisit and target.
- **Contextual geospatial:** facility boundaries, roads, ports, land cover, administrative boundaries and infrastructure.
- **Maritime:** AIS and vessel/port data only from permitted, documented sources.
- **Economic/corporate:** public company disclosures, government statistics and trade data where accessible and licensed.
- **Environmental:** weather, water, vegetation and hazard datasets as context, not the product's central purpose.

## Technical layers
- UI: Streamlit prototype; later dedicated web client.
- API/services: Python services for catalog discovery, ingestion, analysis and reporting.
- Geospatial: GDAL, Rasterio, GeoPandas, Shapely, PostGIS.
- Catalog: STAC-compatible discovery and cloud-optimized GeoTIFF assets.
- Storage: SQLite for prototype; PostgreSQL/PostGIS and object storage for production.
- Processing: scheduled workers and reproducible pipelines.
- AI: sector-specific detection/segmentation and time-series change models; model registry and evaluation data.
- Delivery: map tiles, facility profiles, sector dashboards, reports, alerts and audit logs.

## Trust requirements
- Preserve source, acquisition time, processing version and spatial resolution.
- Separate observed facts, model outputs, hypotheses and business interpretations.
- Never infer revenue, sales, output or internal operations from a single satellite image.
- Account for cloud, sensor, seasonal, revisit and viewing-geometry effects.
- Display confidence and uncertainty; use human review for consequential claims.
- Respect provider terms, privacy, licensing and applicable law.


## Integration credentials

Optional provider credentials are read centrally through `redeye_secrets.py` from Streamlit Secrets or local environment variables. The UI displays presence/counts only. One provider may have multiple values represented as a TOML list. Credentials are grouped by Earth observation, geospatial, maritime/logistics, weather/environment, economic/commodity data and AI. The legacy NASA FIRMS `MAP_KEY` is recognized but does not enable a fire-monitoring workflow.


## Sentinel Hub processing adapter

`redeye_sentinelhub.py` exchanges configured OAuth client credentials for a short-lived bearer token and requests Sentinel-2 L2A RGB mosaics through the Process API. The image comparison UI can retrieve older and newer date-window mosaics for a registered asset and run the deterministic pixel comparison engine. Requested date windows and retrieval settings are retained as provenance in the session result. This is an initial automatic retrieval path; cloud-pixel masking, rigorous geospatial co-registration, persistent analysis records and scheduled background execution remain subsequent engineering tasks.
