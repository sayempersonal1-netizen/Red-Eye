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
OPENWEATHER_API_KEY = "your-openweather-key"
OPENAI_API_KEY = "your-openai-api-key"
OPENAI_MODEL = "gpt-6.2-astra"
OPIE_API_KEY = "your-opie-key"
PLANET_API_KEY = "your-planet-key"
```

Supported in this build:
- **EIA API v2** — daily Brent and WTI spot-price observations
- **FRED API** — Brent and WTI daily observations as an additional source
- **Alpha Vantage** — daily Brent and WTI commodity series as a fallback when EIA and FRED are not configured; queried once per session to respect provider request quotas
- **NASA FIRMS** — global VIIRS thermal/fire detections for the previous 24 hours
- **AISstream** — bounded 8-second global WebSocket samples, capped at 500 received messages per collection cycle; position and available static vessel fields are stored

The app reports provider errors and missing credentials. It never substitutes synthetic figures. EIA also supplies weekly U.S. commercial crude stocks (WCESTUS1, excluding the Strategic Petroleum Reserve), crude production (WCRFPUS2), imports (WCRIMUS2), exports (WCREXUS2), refinery crude inputs (WCRRIUS2) and refinery utilization (WPULEUS3). Monthly world liquids production (PAPR_WORLD) and consumption (PATC_WORLD) come from EIA STEO and are labelled as model estimates/forecasts, not real-time physical-flow measurements. These are national or global aggregate series, not measurements of individual tanks or facilities. NASA FIRMS detections are thermal observations, not verified oil-sector incidents.

Provider documentation: [EIA API v2](https://www.eia.gov/opendata/documentation.php), [FRED API](https://fred.stlouisfed.org/docs/api/fred/), [Alpha Vantage commodity documentation](https://www.alphavantage.co/documentation/), [NASA FIRMS API](https://firms.modaps.eosdis.nasa.gov/api/), [AISstream documentation](https://www.aisstream.io/documentation/).

**OpenWeather** — current weather for a selected geolocated entity, fetched only when the analyst presses the weather action. Weather is contextual information, not proof of a facility disruption. AISstream is sampled server-side over its documented WebSocket endpoint; the key is never sent to the browser. The sample is not a continuous global feed and AISstream provides no delivery SLA or durable replay.

Additional public research sources:
- **GLEIF Global LEI Index** — free, keyless legal-entity lookup and reported direct/ultimate accounting-consolidation parent and direct-child relationships. The graph labels these as reported accounting-consolidation links, not proof of beneficial ownership or equity percentage. GLEIF parent data is incomplete where entities lack LEIs or report exceptions. Documentation: [GLEIF API](https://www.gleif.org/en/lei-data/gleif-api/), [Level 2 ownership data](https://www.gleif.org/en/lei-data/access-and-use-lei-data/level-2-data-who-owns-whom).
- **OpenAI Responses API** — optional, explicit-click evidence analysis for individual entities and investigations. It receives a bounded dossier of source-attributed records, is instructed to separate observed/inferred/unknown/conflicting claims, and uses `store=false`. It is never called on app startup; API usage may incur charges on the user's OpenAI API account. Documentation: [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create).
- **OPIE Earth Data API** — the documented authentication ping is available as an explicit connection check. OPIE advertises a broad Earth-observation catalog, but its API reference operations are not machine-readable in the public documentation currently accessible to this build; RED EYE does not guess data endpoints. Documentation: [OPIE quick start](https://opie.earth/documentation/) and [API reference](https://opie.earth/api-reference/).
- **Planet Data API** — user-triggered imagery catalog search over a selected entity's coordinates, with scene metadata, permission visibility and authenticated thumbnail previews. This integration never activates assets, places orders or downloads full-resolution imagery. Planet documents the catalog and preview endpoints; full-resolution access depends on the account's permissions and product entitlements. Documentation: [Data API](https://docs.planet.com/develop/apis/data/), [Item Search](https://docs.planet.com/develop/apis/data/item-search/), [Items and Assets](https://docs.planet.com/develop/apis/data/items/).
- **GDELT DOC 2.0** — user-triggered search of recent global news coverage. Requests are paced to avoid repeatedly hitting the public service; article matches are leads, not verified events. The provider's DOC API supports article-list, timeline and other modes and has a rolling recent-coverage window. Documentation: [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/).
- **World Bank Indicators API v2** — user-triggered country context for GDP, inflation, oil rents, energy use and CO₂ indicators. No API key is required. Observations retain their reported year and source URL; they are not real-time indicators. Documentation: [World Bank Indicators API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392).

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

## Intelligence workbench

The workbench now includes:
- **Entity index** — index locally stored OSM assets, AIS vessel observations and market/economic observations into durable entity/evidence records. Indexing makes no external requests.
- **Entity profiles** — inspect stable IDs, source attribution, raw attributes, coordinates, status and attached evidence, plus a deterministic evidence-coverage brief that lists source counts and missing fields.
- **Relationship graph** — record directional links with relationship type, status (observed, analyst-confirmed, inferred or disputed), confidence, description and source attribution. The system does not auto-invent operator, owner, cargo or route relationships.
- **Investigations** — create case workspaces, define objectives and attach entities with analyst notes.
- **Watchlists and alerts** — prioritize entities and generate informational alerts when new evidence is attached to a watched entity; acknowledge or resolve alerts.
- **Open-source research** — explicitly search GDELT news and retrieve World Bank country indicators. Results are attributed and remain leads/context rather than automatic facts.
- **Corporate identity** — search GLEIF legal entities and import published LEI records plus reported direct/ultimate accounting-consolidation parents and direct children. These are not beneficial-owner or equity-percentage disclosures.
- **Satellite catalog** — search Planet imagery intersecting selected entity coordinates and retrieve authenticated scene thumbnails. Catalog lookup does not activate paid assets or place orders.
- **OPIE connection** — verify the documented OPIE authentication ping; data endpoints are not guessed where the public reference cannot be read reliably.
- **Operational weather** — explicitly fetch current OpenWeather conditions at a selected geolocated entity when the key is configured.
- **Reports and exports** — export investigation reports as Markdown, plus entity, relationship, evidence and alert registers as CSV.

The standard report builder is deterministic and source-led. Optional OpenAI-powered entity and case assessments are available only when an API key is configured and an analyst explicitly clicks Generate; these are model outputs, not verified facts. Cross-source entity resolution, tanker cargo verification, global continuous vessel tracking, pipeline geometry, satellite-based tank fill estimates, refinery operating-state inference, trade-flow reconciliation, comprehensive company ownership/financial profiles beyond GLEIF accounting-consolidation records, trade-flow reconciliation, and production-grade always-on collection remain future work. These require additional trusted sources, paid datasets or dedicated persistent infrastructure. No missing value is replaced with a fabricated one.

## Tests

```bash
pytest -q
```

## Interface direction

The Oil workspace uses an original, Palantir-inspired analyst-workbench direction: compact operational navigation, graphite/ink panels, restrained red accents, dense evidence tables, source-state metadata and entity-focused inspection. This is a visual and workflow reference, not a copy of Palantir's proprietary interface. The existing data boundaries remain unchanged: unknown values stay unknown, no source is called merely by opening the app, and live values remain session-scoped. Layout is responsive and respects reduced-motion preferences.

The longer-term product direction is an evidence-backed entity intelligence system: assets, vessels, companies, facilities, locations and events should become connected only when a source supports the relationship. Every relationship must retain provenance and confidence; inferred links must be labelled as inferred rather than presented as fact.
