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
    return {"run_at": datetime.now(timezone.utc).isoformat(),
            "assets_processed": len(assets), "results": results}


def main():
    from apscheduler.schedulers.blocking import BlockingScheduler
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    interval = max(60, int(os.getenv("REDEYE_MONITOR_INTERVAL_MINUTES", "360")))
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(run_cycle, "interval", minutes=interval,
                      id="global_asset_collection", max_instances=1,
                      coalesce=True, misfire_grace_time=1800,
                      kwargs={"lookback_days": int(os.getenv("REDEYE_MONITOR_LOOKBACK_DAYS", "30"))})
    LOG.info("RED EYE worker starting; interval=%s minutes", interval)
    run_cycle()
    scheduler.start()


if __name__ == "__main__":
    main()
