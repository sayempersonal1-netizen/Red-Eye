# RED EYE — Platform Architecture

## Product
Global commercial, industrial, economic, environmental and logistical intelligence. Monitor registered real-world assets and locations, assemble permitted observations, compare them with historical baselines and produce explainable intelligence.

## Implemented foundation
- Streamlit interface and global asset map, with a seeded global starter asset registry.
- SQLite local storage or PostgreSQL/PostGIS production storage for assets, evidence, scenes, external observations, alerts and raster-product provenance.
- Element 84 Earth Search STAC discovery for Sentinel-2 L2A and Landsat Collection 2 imagery.
- Public COG raster ingestion with reprojection onto a common analysis grid, reflectance scaling, Sentinel-2 SCL/Landsat QA_PIXEL masking and deterministic NDVI/NDWI/NDBI change analysis.
- Optional Sentinel Hub OAuth/Process API for six-band least-cloud Sentinel-2 mosaics.
- Local or S3-compatible GeoTIFF and JSON artifact storage, with a separate APScheduler worker for recurring collection, raster comparison and statistical alert screening.
- Source-linked scene metadata, data-quality reports, candidate alert review and CSV/JSON/Markdown exports.
- Normalized cross-source ingestion for weather, mapped infrastructure, NASA Earthdata, Planet, FRED, EIA, Alpha Vantage and bounded AISstream snapshots when credentials and provider entitlements are available.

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
- Storage: SQLite for local development; PostgreSQL/PostGIS plus S3-compatible object storage for self-hosted production.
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
