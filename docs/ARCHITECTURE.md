# RED EYE — Platform Architecture

## Product definition
A global commercial, industrial, economic, environmental and logistical intelligence system. The product monitors registered real-world assets and locations, assembles permitted observations, compares them with historical baselines and produces explainable intelligence.

## Main entities
- **Asset:** canonical facility/location identity, sector, type, geometry, aliases and identifiers.
- **Area of interest (AOI):** point, polygon or corridor defining a monitored geography.
- **Source:** provider, dataset, license/terms, access method and update characteristics.
- **Observation:** immutable source-linked record with acquisition time, ingestion time, geometry, resolution and quality metadata.
- **Analysis:** algorithm/model version, inputs, outputs, confidence, uncertainty and review state.
- **Signal:** candidate change or anomaly with evidence links and comparison baseline.
- **Report:** generated narrative and visualizations with citations to observations and analysis records.

## Processing flow
1. Register an asset or AOI.
2. Discover eligible data sources and new observations for its geography/time range.
3. Ingest metadata and source assets while preserving provenance.
4. Apply quality checks, georeferencing/alignment and cloud/coverage screening as appropriate.
5. Extract asset-specific features and compare observations against a suitable historical baseline.
6. Generate candidate changes, activity estimates or anomalies with confidence and limitations.
7. Validate high-impact signals and distinguish observation from inference.
8. Publish facility profiles, maps, sector summaries, reports and alerts.

## Initial data strategy
- **Earth observation:** Sentinel-2, Landsat and other suitable open imagery; choose sensor based on spatial resolution, revisit and target.
- **Contextual geospatial data:** facility boundaries, roads, ports, land cover, administrative boundaries and infrastructure datasets.
- **Maritime:** AIS and vessel/port data only from permitted, documented sources.
- **Economic and corporate:** public company disclosures, government statistics, trade and commodity data where accessible and licensed.
- **Environmental:** weather, water, vegetation and hazard datasets as contextual signals, not the product's central purpose.

## Technical layers
- UI: Streamlit prototype; later a dedicated web client.
- API/services: Python services for catalog discovery, ingestion, analysis and reporting.
- Geospatial: GDAL, Rasterio, GeoPandas, Shapely, PostGIS.
- Imagery/catalog: STAC-compatible discovery and cloud-optimized GeoTIFF where available.
- Storage: PostgreSQL/PostGIS for entities and metadata; object storage for source imagery and derived assets.
- Processing: scheduled workers and reproducible pipelines.
- AI: sector-specific detection/segmentation and time-series change models; model registry and evaluation datasets.
- Delivery: map tiles, facility profiles, report generation, alert queue and audit logs.

## Trust and safety requirements
- Preserve source, acquisition time, processing version and spatial resolution.
- Separate observed facts, model outputs, hypotheses and business interpretations.
- Never infer revenue, sales, output or internal operations from a single satellite image.
- Account for cloud, sensor, seasonal, revisit and viewing-geometry effects.
- Display confidence and uncertainty; provide a human-review state for consequential claims.
- Respect provider terms, privacy, licensing and applicable law.
