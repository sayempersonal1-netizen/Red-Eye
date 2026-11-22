# RED EYE — Oil Intelligence

RED EYE is a multi-sector intelligence platform. This first rebuild establishes the Oil & Crude Oil workspace and its live collection foundation.

## Run locally

Requires Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

The app opens in standby. **It does not call data providers when the page loads.** Press **GO LIVE** to start a one-hour collection session. The server-side collector performs one immediate collection cycle and then checks providers every five minutes, for up to 12 cycles. Closing the browser tab does not stop the collector while the Streamlit server process remains alive.

## Provider credentials

Add only the providers you have configured. No API key values belong in source code or GitHub.

Create `.streamlit/secrets.toml` locally, or add the same keys in the Streamlit app's Secrets settings:

```toml
EIA_API_KEY = "your-eia-key"
FRED_API_KEY = "your-fred-key"
NASA_FIRMS_MAP_KEY = "your-firms-map-key"
AISSTREAM_API_KEY = "your-aisstream-key"
ALPHAVANTAGE_API_KEY = "your-alpha-vantage-key"
```

Supported in this build:
- **EIA API v2** — daily Brent and WTI spot-price observations
- **FRED API** — Brent and WTI daily observations as an additional source
- **Alpha Vantage** — daily Brent and WTI commodity series as a fallback when EIA and FRED are not configured; queried once per session to respect provider request quotas
- **NASA FIRMS** — global VIIRS thermal/fire detections for the previous 24 hours
- **AISstream** — bounded 8-second global WebSocket samples, capped at 500 received messages per collection cycle; position and available static vessel fields are stored

The app reports provider errors and missing credentials. It never substitutes synthetic figures. EIA also supplies weekly U.S. commercial crude stocks (WCESTUS1, excluding the Strategic Petroleum Reserve), crude production (WCRFPUS2), imports (WCRIMUS2), exports (WCREXUS2), refinery crude inputs (WCRRIUS2) and refinery utilization (WPULEUS3). Monthly world liquids production (PAPR_WORLD) and consumption (PATC_WORLD) come from EIA STEO and are labelled as model estimates/forecasts, not real-time physical-flow measurements. These are national or global aggregate series, not measurements of individual tanks or facilities. NASA FIRMS detections are thermal observations, not verified oil-sector incidents.

Provider documentation: [EIA API v2](https://www.eia.gov/opendata/documentation.php), [FRED API](https://fred.stlouisfed.org/docs/api/fred/), [Alpha Vantage commodity documentation](https://www.alphavantage.co/documentation/), [NASA FIRMS API](https://firms.modaps.eosdis.nasa.gov/api/), [AISstream documentation](https://www.aisstream.io/documentation/).

Recognized but not yet active in this release: OpenWeather. AISstream is sampled server-side over its documented WebSocket endpoint; the key is never sent to the browser. The sample is not a continuous global feed and AISstream provides no delivery SLA or durable replay.

## Oil asset discovery

The Storage & infrastructure workspace includes an explicit, on-demand OpenStreetMap lookup. Enter a place, port or industrial area; RED EYE geocodes it with Nominatim, then searches a bounded area in Overpass for mapped oil refineries, oil storage tanks, oil terminals/depots, petroleum wells and pipelines tagged as oil/petroleum-related.

- No geocoding or Overpass request runs when the app opens. The user must submit the search.
- Search boundaries are limited to 8 degrees in each direction to avoid broad, expensive public-service queries.
- Each result is stored as an individual OSM node, way or relation with its source URL, source edit timestamp, tags and RED EYE first/last-seen timestamps.
- Generic storage tanks, refineries and pipelines are not classified as oil assets unless oil-specific tags support that classification.
- OSM is community-mapped and incomplete. An absent result does not prove an asset is absent; mapped tags do not establish current operating status, capacity, ownership or inventory.
- A way/relation is represented by its mapped center point in this first version. This is not a complete pipeline geometry or facility boundary.

Public service policies and documentation: [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/) and [Overpass API](https://wiki.openstreetmap.org/wiki/Overpass_API).

## Live-session behavior

- Session duration: exactly 60 minutes, measured on the server in UTC.
- Collection cadence: 5 minutes, 12 cycles total (first cycle starts immediately).
- No provider requests are made simply by opening the app.
- A provider's source timestamp is preserved; polling every five minutes does not imply its data is updated every five minutes.
- The live workspace shows values from the active session only. Stored records are available in History.
- Provider failures are recorded with a sanitized error category; secret values and request URLs are not shown.

## Persistence and deployment limits

The session clock and collection state are stored in SQLite, not browser session state. Set `RED_EYE_DB_PATH` to a durable mounted path for persistent deployment data.

A process-local background worker can keep collecting while the browser is closed **as long as the Streamlit server process stays alive**. Streamlit hosting platforms may sleep, restart or replace app instances; local SQLite storage on ephemeral hosting is not durable. Therefore this build is suitable for a working first deployment and testing, but it is not yet a guaranteed always-on production collector. A separate persistent worker plus managed PostgreSQL/object storage is required for reliable operation through platform sleeps and restarts.

## Current scope and explicit gaps

Implemented: oil workspace shell, live session control, server-side 5-minute scheduler, EIA/FRED/Alpha Vantage benchmark ingestion, EIA weekly U.S. stocks, production, imports, exports and refinery indicators, EIA STEO monthly world liquids balance, NASA FIRMS thermal observation ingestion, bounded AISstream vessel sampling, vessel position history and vessel profiles, source health, session-scoped metrics, historical observation table and CSV export, interactive orthographic globe, responsive dark UI.

Not yet implemented: continuous vessel tracking and tanker cargo verification, global facility discovery, tank fill estimation, refinery/pipeline asset graph, trade flows, company ownership/financial profiles, cross-source entity resolution, AI-generated intelligence assessments, alerts/watchlists and report generation. Those capabilities must be built on verified source coverage; they are not represented by fake map markers or placeholder values.

## Tests

```bash
pytest -q
```

## Interface direction

The Oil workspace uses an original, Palantir-inspired analyst-workbench direction: compact operational navigation, graphite/ink panels, restrained red accents, dense evidence tables, source-state metadata and entity-focused inspection. This is a visual and workflow reference, not a copy of Palantir's proprietary interface. The existing data boundaries remain unchanged: unknown values stay unknown, no source is called merely by opening the app, and live values remain session-scoped. Layout is responsive and respects reduced-motion preferences.

The longer-term product direction is an evidence-backed entity intelligence system: assets, vessels, companies, facilities, locations and events should become connected only when a source supports the relationship. Every relationship must retain provenance and confidence; inferred links must be labelled as inferred rather than presented as fact.
