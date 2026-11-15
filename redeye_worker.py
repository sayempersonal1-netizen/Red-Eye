"""Scheduled RED EYE collection worker.

Run as a separate process/container. It uses the same configured DB and object
store as the app. Schedules are deliberately conservative and provider quotas
must be respected.
"""
import logging
import os
from datetime import datetime, timezone

import redeye_pipeline
import redeye_secrets as secrets
import redeye_storage as storage

LOG = logging.getLogger("redeye.worker")


def screen_asset_intelligence(asset):
    """Run evidence-backed statistical screening and persist candidate alerts."""
    import redeye_intelligence as intelligence
    external = storage.list_external_observations(asset["id"], limit=5000)
    scenes = storage.list_scenes(asset["id"], limit=2000)
    observations = storage.list_observations(asset["id"])
    report = intelligence.build_asset_report(asset, external, scenes, observations)
    return storage.save_anomaly_alerts(asset["id"], report["anomalies"])


def screen_all_assets(assets=None):
    assets = assets if assets is not None else storage.list_assets()
    created = 0
    for asset in assets:
        try:
            count = screen_asset_intelligence(asset)
            created += count
            if count:
                LOG.warning("Recorded %s candidate intelligence alert(s) for %s", count, asset["name"])
        except Exception:
            LOG.exception("Intelligence screening failed for %s", asset["name"])
    return created


def run_cycle(lookback_days=30, asset_ids=None):
    storage.init_db()
    assets = storage.list_assets()
    if asset_ids is not None:
        selected = {str(value) for value in asset_ids}
        assets = [asset for asset in assets if str(asset.get("id")) in selected]
    results = []
    for asset in assets:
        try:
            result = redeye_pipeline.collect_asset(
                asset, storage, secrets, lookback_days=lookback_days,
                radius_km=float(os.getenv("REDEYE_MONITOR_RADIUS_KM", "5")))
            results.append(result)
            LOG.info("Asset collection complete: %s (%s successful providers)",
                     asset["name"], result["successful"])
        except Exception:
            LOG.exception("Asset collection failed: %s", asset["name"])
            results.append({"asset_id": asset["id"], "asset_name": asset["name"],
                            "error": "Collection failed; see worker logs."})
    alerts_created = screen_all_assets(assets)
    completed_at = datetime.now(timezone.utc).isoformat()
    storage.update_worker_status("running", last_collection_at=completed_at, detail="Cross-source collection cycle completed")
    return {"run_at": completed_at,
            "assets_processed": len(assets), "alerts_created": alerts_created,
            "results": results}



def collect_public_stac_asset(asset, store):
    """Try public Sentinel-2 first, then Landsat, and compare the best usable pair."""
    import redeye_imagery as imagery
    import redeye_raster_pipeline as raster_pipeline
    from datetime import date, timedelta

    end_day = date.today()
    lookback = max(90, int(os.getenv("REDEYE_PUBLIC_STAC_LOOKBACK_DAYS", "365")))
    start_day = end_day - timedelta(days=lookback)
    radius = float(os.getenv("REDEYE_RASTER_RADIUS_KM", "3"))
    bbox = imagery.point_buffer_bbox(asset["latitude"], asset["longitude"], radius)
    failures = []

    # Prefer Sentinel-2's finer spatial resolution; use Landsat as a real fallback.
    for collection in ("sentinel-2-l2a", "landsat-c2-l2"):
        try:
            search = imagery.search_catalogue(
                asset["latitude"], asset["longitude"], radius, start_day, end_day,
                collection=collection,
                max_cloud=int(os.getenv("REDEYE_RASTER_MAX_CLOUD", "40")), limit=100,
            )
            items = sorted(
                search["items"],
                key=lambda item: (item.get("properties") or {}).get("datetime") or "",
            )
            storage.save_scenes(asset["id"], items)
            if len(items) < 2:
                failures.append(f"{collection}: fewer than two usable catalogue scenes")
                continue

            latest = items[-1]
            latest_stamp = (latest.get("properties") or {}).get("datetime")
            if not latest_stamp:
                failures.append(f"{collection}: latest scene has no timestamp")
                continue
            latest_date = datetime.fromisoformat(latest_stamp.replace("Z", "+00:00"))
            target = latest_date - timedelta(
                days=int(os.getenv("REDEYE_RASTER_REFERENCE_DAYS", "30"))
            )
            candidates = []
            for item in items[:-1]:
                stamp = (item.get("properties") or {}).get("datetime")
                if not stamp:
                    continue
                acquired = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                if (latest_date - acquired).days >= 7:
                    candidates.append((item, acquired))
            if not candidates:
                failures.append(f"{collection}: no historical reference scene")
                continue
            reference, reference_date = min(
                candidates, key=lambda pair: abs((pair[1] - target).total_seconds())
            )
            try:
                result = raster_pipeline.collect_stac_pair(
                    asset, reference, latest, bbox, storage, object_store=store,
                    width=int(os.getenv("REDEYE_RASTER_WIDTH", "512")),
                    height=int(os.getenv("REDEYE_RASTER_HEIGHT", "512")),
                    threshold=float(os.getenv("REDEYE_RASTER_INDEX_THRESHOLD", "0.15")),
                )
            except Exception as exc:
                failures.append(f"{collection}: processing failed ({type(exc).__name__})")
                LOG.exception("Raster comparison failed for %s using %s", asset["name"], collection)
                continue

            result["provider"] = f"Earth Search public STAC · {collection}"
            result["reference_date"] = reference_date.isoformat()
            result["current_date"] = latest_date.isoformat()
            return result
        except Exception as exc:
            failures.append(f"{collection}: catalogue failed ({type(exc).__name__})")
            LOG.exception("Public STAC discovery failed for %s using %s", asset["name"], collection)

    return {
        "asset_id": asset["id"],
        "status": "no_usable_public_raster_pair",
        "details": "; ".join(failures),
    }


def run_raster_cycle(asset_ids=None):
    """Acquire current/reference multispectral scenes and persist change products."""
    import redeye_raster_pipeline as raster_pipeline
    from redeye_object_store import ObjectStore

    storage.init_db()
    assets = storage.list_assets()
    if asset_ids is not None:
        selected = {str(value) for value in asset_ids}
        assets = [asset for asset in assets if str(asset.get("id")) in selected]
    results = []
    store = ObjectStore()
    hub_configured = bool(
        secrets.get_secret_values("SENTINEL_HUB_CLIENT_ID")
        and secrets.get_secret_values("SENTINEL_HUB_CLIENT_SECRET")
    )
    for asset in assets:
        if hub_configured:
            try:
                result = raster_pipeline.collect_raster_change(
                    asset, secrets, storage, object_store=store,
                    reference_days=int(os.getenv("REDEYE_RASTER_REFERENCE_DAYS", "30")),
                    radius_km=float(os.getenv("REDEYE_RASTER_RADIUS_KM", "3")),
                    window_days=int(os.getenv("REDEYE_RASTER_WINDOW_DAYS", "3")),
                    max_cloud=int(os.getenv("REDEYE_RASTER_MAX_CLOUD", "40")),
                    width=int(os.getenv("REDEYE_RASTER_WIDTH", "1024")),
                    height=int(os.getenv("REDEYE_RASTER_HEIGHT", "1024")),
                )
                result["provider"] = "Sentinel Hub Process API"
                results.append(result)
                LOG.info("Sentinel Hub raster comparison stored for %s", asset["name"])
                continue
            except Exception:
                LOG.exception("Sentinel Hub raster processing failed for %s; trying public STAC fallback", asset["name"])
        else:
            LOG.info("Sentinel Hub OAuth unavailable; using public Earth Search COG imagery for %s", asset["name"])
        try:
            result = collect_public_stac_asset(asset, store)
            results.append(result)
            if result.get("raster_product_id"):
                LOG.info("Public STAC raster comparison stored for %s", asset["name"])
        except Exception:
            LOG.exception("Public STAC raster monitoring failed for %s", asset["name"])
            results.append({"asset_id": asset["id"], "error": "Public raster job failed; see worker logs."})
    alerts_created = screen_all_assets(assets)
    completed_at = datetime.now(timezone.utc).isoformat()
    storage.update_worker_status("running", last_raster_at=completed_at, detail="Satellite raster cycle completed")
    return {"run_at": completed_at,
            "assets_processed": len(assets), "alerts_created": alerts_created,
            "provider": "Sentinel Hub with public STAC fallback" if hub_configured else "Earth Search public STAC",
            "results": results}



def _run_startup_job(name, operation):
    """Keep the long-lived scheduler alive if an initial collection fails."""
    try:
        result = operation()
        LOG.info("Initial %s completed", name)
        return result
    except Exception:
        LOG.exception("Initial %s failed; scheduled retries remain active", name)
        return None


def main():
    from apscheduler.schedulers.blocking import BlockingScheduler
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    interval = max(60, int(os.getenv("REDEYE_MONITOR_INTERVAL_MINUTES", "1440")))
    storage.init_db()
    storage.update_worker_status("running", detail="Scheduler process starting")
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(run_cycle, "interval", minutes=interval,
                      id="global_asset_collection", max_instances=1,
                      coalesce=True, misfire_grace_time=1800,
                      kwargs={"lookback_days": int(os.getenv("REDEYE_MONITOR_LOOKBACK_DAYS", "30"))})
    raster_interval = max(60, int(os.getenv("REDEYE_RASTER_INTERVAL_HOURS", "24")) * 60)
    scheduler.add_job(run_raster_cycle, "interval", minutes=raster_interval,
                      id="global_multispectral_raster_monitor", max_instances=1,
                      coalesce=True, misfire_grace_time=3600)
    global_interval = max(15, int(os.getenv("REDEYE_GLOBAL_DISCOVERY_INTERVAL_MINUTES", "60")))
    def run_global_discovery():
        import redeye_global
        result = redeye_global.run_global_cycle()
        LOG.info("Global discovery cycle complete: %s", result.get("results"))
        promoted_ids = result.get("promoted_asset_ids") or []
        if promoted_ids:
            # Newly qualified sites enter cross-source and satellite analysis immediately.
            result["new_target_collection"] = run_cycle(asset_ids=promoted_ids)
            result["new_target_raster"] = run_raster_cycle(asset_ids=promoted_ids)
        storage.update_worker_status("running", detail="Global discovery and asset monitoring active")
        return result
    scheduler.add_job(run_global_discovery, "interval", minutes=global_interval,
                      id="asset_independent_global_discovery", max_instances=1,
                      coalesce=True, misfire_grace_time=1800)
    LOG.info("RED EYE worker starting; asset collection=%s min, global discovery=%s min, raster=%s min",
             interval, global_interval, raster_interval)
    # Start the scheduler even if one provider or data service is temporarily unavailable.
    _run_startup_job("cross-source collection", run_cycle)
    _run_startup_job("multispectral raster collection", run_raster_cycle)
    _run_startup_job("asset-independent global discovery", run_global_discovery)
    scheduler.start()


if __name__ == "__main__":
    main()
