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


def run_cycle(lookback_days=30):
    storage.init_db()
    assets = storage.list_assets()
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
    return {"run_at": datetime.now(timezone.utc).isoformat(),
            "assets_processed": len(assets), "alerts_created": alerts_created,
            "results": results}



def run_raster_cycle():
    """Acquire current/reference multispectral mosaics and persist change products."""
    import redeye_raster_pipeline as raster_pipeline
    from redeye_object_store import ObjectStore

    storage.init_db()
    assets = storage.list_assets()
    results = []
    store = ObjectStore()
    if not secrets.get_secret_values("SENTINEL_HUB_CLIENT_ID") or not secrets.get_secret_values("SENTINEL_HUB_CLIENT_SECRET"):
        import redeye_imagery as imagery
        from datetime import date, timedelta
        LOG.info("Sentinel Hub credentials unavailable; using public Earth Search COG imagery.")
        for asset in assets:
            try:
                end_day = date.today()
                start_day = end_day - timedelta(days=max(90, int(os.getenv("REDEYE_PUBLIC_STAC_LOOKBACK_DAYS", "365"))))
                search = imagery.search_catalogue(
                    asset["latitude"], asset["longitude"],
                    float(os.getenv("REDEYE_RASTER_RADIUS_KM", "3")),
                    start_day, end_day, collection="sentinel-2-l2a",
                    max_cloud=int(os.getenv("REDEYE_RASTER_MAX_CLOUD", "40")), limit=100,
                )
                items = sorted(search["items"],
                    key=lambda item: (item.get("properties") or {}).get("datetime") or "")
                storage.save_scenes(asset["id"], items)
                if len(items) < 2:
                    results.append({"asset_id": asset["id"], "status": "insufficient_public_scenes"})
                    continue
                latest = items[-1]
                latest_date = datetime.fromisoformat(
                    (latest.get("properties") or {})["datetime"].replace("Z", "+00:00")
                )
                target = latest_date - timedelta(days=int(os.getenv("REDEYE_RASTER_REFERENCE_DAYS", "30")))
                candidates = [item for item in items[:-1]
                    if (latest_date - datetime.fromisoformat(
                        (item.get("properties") or {})["datetime"].replace("Z", "+00:00")
                    )).days >= 7]
                if not candidates:
                    results.append({"asset_id": asset["id"], "status": "no_reference_scene"})
                    continue
                reference = min(candidates, key=lambda item: abs(
                    (datetime.fromisoformat((item.get("properties") or {})["datetime"].replace("Z", "+00:00")) - target).total_seconds()
                ))
                bbox = imagery.point_buffer_bbox(
                    asset["latitude"], asset["longitude"],
                    float(os.getenv("REDEYE_RASTER_RADIUS_KM", "3")))
                import redeye_raster_pipeline as raster_pipeline
                result = raster_pipeline.collect_stac_pair(
                    asset, reference, latest, bbox, storage, object_store=store,
                    width=int(os.getenv("REDEYE_RASTER_WIDTH", "512")),
                    height=int(os.getenv("REDEYE_RASTER_HEIGHT", "512")),
                    threshold=float(os.getenv("REDEYE_RASTER_INDEX_THRESHOLD", "0.15")),
                )
                results.append(result)
                LOG.info("Public STAC raster comparison stored for %s", asset["name"])
            except Exception:
                LOG.exception("Public STAC raster monitoring failed for %s", asset["name"])
                results.append({"asset_id": asset["id"], "error": "Public raster job failed; see worker logs."})
        alerts_created = screen_all_assets(assets)
        return {"run_at": datetime.now(timezone.utc).isoformat(),
                "assets_processed": len(assets), "alerts_created": alerts_created,
                "provider": "Earth Search public STAC", "results": results}
    for asset in assets:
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
            results.append(result)
            LOG.info("Raster comparison stored for %s", asset["name"])
        except Exception:
            LOG.exception("Raster monitoring failed for %s", asset["name"])
            results.append({"asset_id": asset["id"], "error": "Raster job failed; see worker logs."})
    alerts_created = screen_all_assets(assets)
    return {"run_at": datetime.now(timezone.utc).isoformat(),
            "assets_processed": len(assets), "alerts_created": alerts_created,
            "results": results}



def main():
    from apscheduler.schedulers.blocking import BlockingScheduler
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    interval = max(60, int(os.getenv("REDEYE_MONITOR_INTERVAL_MINUTES", "1440")))
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(run_cycle, "interval", minutes=interval,
                      id="global_asset_collection", max_instances=1,
                      coalesce=True, misfire_grace_time=1800,
                      kwargs={"lookback_days": int(os.getenv("REDEYE_MONITOR_LOOKBACK_DAYS", "30"))})
    raster_interval = max(60, int(os.getenv("REDEYE_RASTER_INTERVAL_HOURS", "24")) * 60)
    scheduler.add_job(run_raster_cycle, "interval", minutes=raster_interval,
                      id="global_multispectral_raster_monitor", max_instances=1,
                      coalesce=True, misfire_grace_time=3600)
    LOG.info("RED EYE worker starting; collection=%s minutes, raster=%s minutes",
             interval, raster_interval)
    run_cycle()
    run_raster_cycle()
    scheduler.start()


if __name__ == "__main__":
    main()
