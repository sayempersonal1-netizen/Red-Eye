"""Futuristic, evidence-led RED EYE command centre.

All displayed counts and events are read from RED EYE storage. Missing feeds are
shown as unavailable; this module deliberately contains no simulated telemetry.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
import html

import pandas as pd
import streamlit as st

from redeye_globe import build_globe_figure


def _parse_utc(value):
    if not value:
        return None
    parsed = pd.to_datetime(value, utc=True, errors="coerce")
    return None if pd.isna(parsed) else parsed.to_pydatetime()


def _age_text(value, now):
    parsed = _parse_utc(value)
    if parsed is None:
        return "No timestamp"
    seconds = max(0, int((now - parsed).total_seconds()))
    if seconds < 60:
        return f"{seconds}s ago"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def _safe(value, fallback="—"):
    return html.escape(str(value if value not in (None, "") else fallback))


def _navigate(workspace, section):
    st.session_state["requested_workspace"] = workspace
    st.session_state["requested_section"] = section
    st.rerun()


def _load(call, fallback):
    try:
        return call()
    except Exception:
        return fallback


def render_command_centre(storage, assets, observations, scenes, queue_global_collection):
    """Render the primary command centre from persisted RED EYE evidence."""
    now = datetime.now(timezone.utc)
    external = _load(lambda: storage.list_external_observations(limit=5000), [])
    discoveries = _load(lambda: storage.list_global_discoveries(limit=3000), [])
    global_observations = _load(lambda: storage.list_global_observations(limit=3000), [])
    alerts = _load(lambda: storage.list_alerts(limit=1000), [])
    rasters = _load(lambda: storage.list_raster_products(limit=500), [])
    worker = _load(storage.get_worker_status, {}) or {}
    open_alerts = [row for row in alerts if str(row.get("status", "OPEN")).upper() == "OPEN"]

    heartbeat = _parse_utc(worker.get("heartbeat_at"))
    heartbeat_age = (now - heartbeat).total_seconds() / 60 if heartbeat else None
    worker_fresh = heartbeat_age is not None and heartbeat_age <= 10 and worker.get("status") == "running"
    embedded = "embedded" in str(worker.get("detail") or "").lower()

    st.markdown("""
    <style>
    .re-command-hero{display:flex;align-items:center;gap:14px;padding:15px 18px;margin:0 0 18px;
      border:1px solid #263b50;border-radius:12px;background:linear-gradient(110deg,#111d2b 0%,#101720 62%,#1a171c 100%);}
    .re-mark{width:42px;height:42px;display:grid;place-items:center;border:1px solid #d64b55;
      color:#ff7278;font:800 23px/1 Inter,Arial,sans-serif;border-radius:10px;box-shadow:inset 0 0 18px #d64b5520;}
    .re-brand{font:800 17px/1.2 Inter,Arial,sans-serif;letter-spacing:.19em;color:#f3f6fa}
    .re-sub{font:10px/1.6 'JetBrains Mono',monospace;letter-spacing:.16em;color:#8497aa}
    .re-hero-right{margin-left:auto;text-align:right;font:10px/1.7 'JetBrains Mono',monospace;color:#91a6ba}
    .re-hero-right b{color:#e7eef5;font-weight:700}
    .re-section-kicker{font:10px/1.5 'JetBrains Mono',monospace;letter-spacing:.16em;color:#7f9ab0;text-transform:uppercase}
    .re-signal{padding:10px 11px;margin:7px 0;border:1px solid #27384a;border-left:2px solid #d45a60;
      border-radius:7px;background:#111b26}
    .re-signal small{display:block;color:#8195a8;font:10px/1.5 'JetBrains Mono',monospace}
    .re-signal strong{display:block;color:#e8eef5;font-size:12px;margin:2px 0}
    .re-muted{color:#8495a7;font-size:11px}
    .re-chip{display:inline-block;padding:3px 7px;border:1px solid #34495c;border-radius:4px;
      color:#9bb4c9;font:9px 'JetBrains Mono',monospace;letter-spacing:.08em}
    div[data-testid="stVerticalBlockBorderWrapper"]{border-color:#26394c!important;background:#101923!important}
    div[data-testid="stPlotlyChart"]{border:1px solid #25394c!important;background:#0a1520!important}
    </style>
    <div class="re-command-hero">
      <div class="re-mark">R</div>
      <div><div class="re-brand">RED EYE</div>
      <div class="re-sub">GLOBAL INTELLIGENCE / MULTI-DOMAIN OBSERVATION</div></div>
      <div class="re-hero-right"><b>COMMAND CENTRE</b><br>UTC SYSTEM TIME · """ + now.strftime("%Y-%m-%d %H:%M:%S") + """</div>
    </div>
    """, unsafe_allow_html=True)

    # The autonomous scheduler owns routine cycles. Do not start a new provider
    # sweep on every Streamlit rerun; expose an explicit catch-up action instead.
    last_cycle = _load(lambda: storage.get_global_scan_state("global_last_cycle", "Not started"), "Not started")
    collection_state = f"LAST CYCLE · {last_cycle}"
    future = st.session_state.get("re_cmd_forced_future")
    if future is not None:
        if future.done():
            try:
                result = future.result()
                st.session_state["global_discovery_result"] = result
                collection_state = "MANUAL CYCLE FINISHED"
            except Exception as exc:
                collection_state = f"MANUAL CYCLE ERROR · {type(exc).__name__}"
        else:
            collection_state = "MANUAL CYCLE RUNNING"

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("MONITORED ASSETS", f"{len(assets):,}")
    c2.metric("GLOBAL DISCOVERIES", f"{len(discoveries):,}")
    c3.metric("OPEN CANDIDATE ALERTS", f"{len(open_alerts):,}")
    c4.metric("SATELLITE SCENES", f"{len(scenes):,}")
    c5.metric("EXTERNAL MEASUREMENTS", f"{len(external) + len(global_observations):,}")

    left, centre, right = st.columns([0.92, 2.15, 1.02], gap="medium")

    # LEFT: domain coverage and actionable alert queue.
    with left:
        st.markdown('<div class="re-section-kicker">01 / DOMAIN MATRIX</div>', unsafe_allow_html=True)
        sector_counts = Counter(str(item.get("sector") or "Unclassified") for item in assets)
        if sector_counts:
            for sector, count in sector_counts.most_common():
                st.markdown(f"**{_safe(sector)}**")
                st.progress(count / max(1, len(assets)), text=f"{count:,} monitored")
        else:
            st.info("No monitored assets are stored yet.")

        st.divider()
        st.markdown('<div class="re-section-kicker">02 / PRIORITY SIGNALS</div>', unsafe_allow_html=True)
        if open_alerts:
            severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
            ordered_alerts = sorted(open_alerts, key=lambda x: (
                severity_order.get(str(x.get("severity", "")).upper(), 4),
                str(x.get("created_at") or "")
            ))
            for alert in ordered_alerts[:6]:
                severity = str(alert.get("severity") or "UNRATED").upper()
                st.markdown(
                    '<div class="re-signal"><small>' + _safe(severity) + ' · ' +
                    _safe(alert.get("source")) + '</small><strong>' +
                    _safe(alert.get("asset_name")) + '</strong><small>' +
                    _safe(alert.get("metric")) + ' · value ' +
                    _safe(alert.get("current_value")) + ' · ' +
                    _safe(_age_text(alert.get("created_at"), now)) +
                    '</small></div>', unsafe_allow_html=True)
            if st.button("OPEN ALERT REVIEW →", use_container_width=True, key="re_cmd_alerts"):
                _navigate("Intelligence", "Alert centre")
        else:
            st.success("No open candidate alerts in stored evidence.")
            st.caption("This means no open alert records are currently stored, not that every location is anomaly-free.")

    # CENTRE: searchable, filterable global map and event stream.
    with centre:
        st.markdown('<div class="re-section-kicker">03 / GLOBAL SITUATION · GEOSPATIAL INTELLIGENCE</div>', unsafe_allow_html=True)
        filter_col, search_col, time_col = st.columns([1, 1.4, 1])
        sectors = ["All sectors"] + sorted(sector_counts)
        selected_sector = filter_col.selectbox("DOMAIN", sectors, key="re_cmd_sector")
        query = search_col.text_input("LOCATION / ASSET SEARCH", key="re_cmd_search", placeholder="Name, region, category…")
        window = time_col.selectbox("TIME WINDOW", ["24 hours", "7 days", "30 days", "90 days", "All"], index=2, key="re_cmd_window")

        filtered_assets = list(assets)
        filtered_discoveries = list(discoveries)
        if selected_sector != "All sectors":
            filtered_assets = [x for x in filtered_assets if str(x.get("sector") or "Unclassified") == selected_sector]
        if query.strip():
            q = query.strip().lower()
            filtered_assets = [x for x in filtered_assets if q in " ".join(str(x.get(k) or "") for k in ("name", "location", "sector", "asset_type")).lower()]
            filtered_discoveries = [x for x in filtered_discoveries if q in " ".join(str(x.get(k) or "") for k in ("name", "region", "category", "source")).lower()]

        map_items = [{
            "name": x.get("name"), "sector": x.get("sector"),
            "asset_type": x.get("asset_type"), "location": x.get("location"),
            "latitude": x.get("latitude"), "longitude": x.get("longitude"),
        } for x in filtered_assets]
        if selected_sector == "All sectors":
            for item in filtered_discoveries[:900]:
                map_items.append({
                    "name": item.get("name"), "sector": item.get("category") or "Unclassified",
                    "asset_type": "Discovered entity", "location": item.get("region") or "Global discovery",
                    "latitude": item.get("latitude"), "longitude": item.get("longitude"),
                })
        if map_items:
            figure = build_globe_figure(map_items, theme="light" if st.session_state.get("redeye_day_mode", False) else "dark")
            figure.update_layout(height=490, legend={"font": {"size": 8}})
            st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": True, "scrollZoom": False})
            st.caption(f"{len(filtered_assets):,} monitored assets shown" +
                       (f" · {min(len(filtered_discoveries), 900):,} matching discovery points added" if len(map_items) > len(filtered_assets) else "") +
                       " · markers represent stored coordinates, not live tracking.")
        else:
            st.info("No locations match this filter. Clear the search or select another domain.")

        st.markdown('<div class="re-section-kicker">04 / INTELLIGENCE ACTIVITY</div>', unsafe_allow_html=True)
        days = {"24 hours": 1, "7 days": 7, "30 days": 30, "90 days": 90}.get(window)
        cutoff = now - timedelta(days=days) if days else None
        activity = []
        for row in external:
            activity.append({
                "Time (UTC)": row.get("observed_at"), "Location": row.get("asset_name") or row.get("asset_id"),
                "Stream": row.get("source"), "Signal": row.get("metric"), "Value": row.get("value"), "Unit": row.get("unit"),
                "_time": _parse_utc(row.get("observed_at")),
            })
        for row in global_observations:
            activity.append({
                "Time (UTC)": row.get("observed_at"), "Location": row.get("region") or "Global",
                "Stream": row.get("source"), "Signal": row.get("metric"), "Value": row.get("value"), "Unit": row.get("unit"),
                "_time": _parse_utc(row.get("observed_at")),
            })
        for row in discoveries[:500]:
            activity.append({
                "Time (UTC)": row.get("observed_at"), "Location": row.get("region") or "Global",
                "Stream": row.get("source"), "Signal": "Discovered: " + str(row.get("category") or "entity"),
                "Value": row.get("name"), "Unit": "",
                "_time": _parse_utc(row.get("observed_at")),
            })
        if cutoff:
            activity = [row for row in activity if row["_time"] and row["_time"] >= cutoff]
        activity.sort(key=lambda row: row["_time"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        visible = [{k: v for k, v in row.items() if not k.startswith("_")} for row in activity[:120]]
        if visible:
            activity_df = pd.DataFrame(visible)
            st.dataframe(activity_df, use_container_width=True, hide_index=True, height=255)
            st.download_button(
                "EXPORT VISIBLE ACTIVITY CSV",
                activity_df.to_csv(index=False).encode("utf-8"),
                "red-eye-global-activity.csv", "text/csv", key="re_cmd_export_activity",
            )
        else:
            st.info("No stored activity falls inside this time window. Try a wider range or inspect the discovery and evidence workspaces.")

    # RIGHT: actual source coverage, recent discoveries and satellite evidence.
    with right:
        st.markdown('<div class="re-section-kicker">05 / SOURCE TELEMETRY</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="re-signal"><small>BACKGROUND WORKER</small><strong>' +
            ("HEARTBEAT FRESH" if worker_fresh else "NO FRESH HEARTBEAT") +
            '</strong><small>' + _safe(_age_text(worker.get("heartbeat_at"), now)) +
            (" · embedded app scheduler" if embedded else "") +
            '</small></div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="re-signal"><small>GLOBAL COLLECTION</small><strong>' +
            _safe(collection_state) + '</strong><small>Scheduler status from stored scan state</small></div>',
            unsafe_allow_html=True)
        if st.button("RUN GLOBAL DISCOVERY NOW", use_container_width=True, key="re_cmd_run_discovery"):
            try:
                st.session_state["re_cmd_forced_future"] = queue_global_collection(force=True)
                st.rerun()
            except Exception as exc:
                st.error(f"Could not queue discovery cycle: {type(exc).__name__}")
        if worker.get("detail"):
            st.caption(str(worker.get("detail"))[:220])

        source_counts = Counter(str(row.get("source") or "Unknown") for row in external)
        global_source_counts = Counter(str(row.get("source") or "Unknown") for row in global_observations)
        for source, count in (source_counts + global_source_counts).most_common(7):
            st.markdown(f'<div style="display:flex;justify-content:space-between;border-bottom:1px solid #223244;padding:5px 1px;font-size:11px"><span>{_safe(source)}</span><b>{count:,}</b></div>', unsafe_allow_html=True)
        if not source_counts and not global_source_counts:
            st.caption("No external provider observations stored yet.")

        st.divider()
        st.markdown('<div class="re-section-kicker">06 / NEW DISCOVERIES</div>', unsafe_allow_html=True)
        if discoveries:
            for item in discoveries[:5]:
                st.markdown(
                    '<div class="re-signal" style="border-left-color:#54b6c8"><small>' +
                    _safe(item.get("category") or "DISCOVERY") + ' · ' +
                    _safe(item.get("source")) + '</small><strong>' +
                    _safe(item.get("name")) + '</strong><small>' +
                    _safe(item.get("region")) + ' · ' +
                    _safe(_age_text(item.get("observed_at"), now)) +
                    '</small></div>', unsafe_allow_html=True)
            if st.button("OPEN DISCOVERY ENGINE →", use_container_width=True, key="re_cmd_discovery"):
                _navigate("Intelligence", "Global discovery")
        else:
            st.caption("No global discovery records are stored yet.")

        st.divider()
        st.markdown('<div class="re-section-kicker">07 / SATELLITE EVIDENCE</div>', unsafe_allow_html=True)
        preview_scene = next((x for x in scenes if x.get("thumbnail_url")), None)
        if preview_scene:
            st.image(preview_scene["thumbnail_url"], use_container_width=True)
            st.caption(
                f"{preview_scene.get('collection') or 'Satellite scene'} · " +
                f"{_age_text(preview_scene.get('acquired_at'), now)} · " +
                f"cloud cover {preview_scene.get('cloud_cover') if preview_scene.get('cloud_cover') is not None else 'unknown'}%"
            )
        else:
            st.caption("No stored scene thumbnail is available. Open Satellite Intelligence to search supported catalogues.")
        sar_scenes = [x for x in scenes if "sentinel-1" in str(x.get("collection") or "").lower() or "sar" in str(x.get("collection") or "").lower()]
        st.caption(f"SAR catalogue records: {len(sar_scenes):,} · Raster analysis products: {len(rasters):,}")

    # Bottom workbench: links to actual implemented workspaces, not decorative buttons.
    st.divider()
    st.markdown('<div class="re-section-kicker">08 / INTELLIGENCE WORKBENCH</div>', unsafe_allow_html=True)
    shortcuts = [
        ("DEEP INVESTIGATION", "Monitor", "Asset intelligence", "Inspect a location, its observations, imagery and evidence."),
        ("SATELLITE ANALYSIS", "Monitor", "Satellite intelligence", "Search scenes and inspect satellite catalogue coverage."),
        ("GLOBAL DISCOVERY", "Intelligence", "Global discovery", "Review automatically discovered locations and entities."),
        ("PORTFOLIO ANALYSIS", "Intelligence", "Portfolio intelligence", "Compare evidence coverage and review priorities across assets."),
        ("OIL INTELLIGENCE", "Intelligence", "Oil market intelligence", "Open the specialist oil and energy market workspace."),
        ("DATA SOURCES", "Intelligence", "API & integrations", "Inspect configured providers and run supported connection tests."),
    ]
    cols = st.columns(3)
    for index, (label, workspace, section, description) in enumerate(shortcuts):
        with cols[index % 3]:
            with st.container():
                st.markdown(f"**{label}**")
                st.caption(description)
                if st.button("OPEN WORKSPACE →", key=f"re_cmd_shortcut_{index}", use_container_width=True):
                    _navigate(workspace, section)

    st.caption(
        f"Evidence inventory · {len(observations):,} analyst notes · {len(external):,} asset measurements · "
        f"{len(global_observations):,} global measurements · {len(rasters):,} raster products. "
        "Counts describe stored records, not total real-world coverage."
    )
