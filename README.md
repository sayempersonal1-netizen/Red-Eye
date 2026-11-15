# RED EYE 🛰️

A lightweight satellite-observation prototype focused initially on Bangladesh. The first milestone combines NASA FIRMS thermal-anomaly detections with NASA GIBS satellite imagery in an interactive map.

## Current MVP

- Query NASA FIRMS Area API for recent Suomi-NPP, NOAA-20, and NOAA-21 VIIRS detections over Bangladesh; select one or compare multiple feeds in the same time window.
- Filter detections by confidence and inspect acquisition time, coordinates, satellite/instrument, brightness temperatures (T4/T5), fire radiative power (FRP), day/night flag, scan, and track metadata when supplied.
- Compare observation totals, mean FRP, and high-confidence counts by satellite feed. Cross-feed totals are sensor observations, not unique incident counts.
- Refresh the NASA FIRMS response on demand; responses are otherwise cached for up to five minutes.
- Display a NASA GIBS true-colour imagery layer over a base map, with a confidence-colour legend.
- Review mean/peak FRP, FRP signal bands, daily detection counts, and approximate nearby-detection grid clusters.
- See the latest observation timestamp across the selected feeds.
- Export filtered detections as CSV.
- Keep API keys out of source control.

> FIRMS detections are thermal anomalies, not confirmed fires. They can include industrial heat and other sources, and cloud or satellite conditions can affect observations.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Open the local Streamlit URL and enter your NASA FIRMS `MAP_KEY` in the sidebar. Alternatively, set `FIRMS_MAP_KEY` in your environment before launching the app. The key is never written to the repository.

## Deploy on Streamlit Community Cloud

1. Sign in at https://share.streamlit.io/ with GitHub.
2. Connect the GitHub account and grant Streamlit access to this private repository.
3. Create an app using repository `sayempersonal1-netizen/Red-Eye`, branch `main`, and file path `app.py`.
4. In Advanced settings, add this under Secrets (replace the placeholder with your own key):

   ```toml
   FIRMS_MAP_KEY = "your_real_map_key"
   ```

5. Deploy. Keep the key in Streamlit Secrets; do not put it in GitHub files or chat.

Streamlit's deployment instructions: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app

## API notes

- NASA FIRMS Area API: https://firms.modaps.eosdis.nasa.gov/api/
- NASA GIBS: https://www.earthdata.nasa.gov/data/tools/global-imagery-browse-services-gibs
- NASA Developer APIs: https://api.nasa.gov/

The NASA Developer API key and OPIE key are reserved for later integrations; this first milestone does not assume an endpoint or expose either key.

## Next milestones

1. Validate multi-feed FIRMS retrieval and GIBS layer rendering against current NASA service documentation.
2. Add historical date comparison and additional GIBS layers.
3. Add user-selectable areas of interest and alert thresholds.
4. Integrate additional data sources only after confirming their exact API endpoints and terms.
