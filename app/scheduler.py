"""
Quayt - Background Scheduler

APScheduler ile periyodik gorevler:
    - AIS pozisyon sync (her AIS_SYNC_INTERVAL_MIN dakika)
    - Notification dispatcher (her NOTIF_INTERVAL_MIN dakika — Sprint 3)

Uvicorn worker'lar arasinda tek instance calismasi gerek (yoksa cift
tartim). Production'da:
    - Tek worker yeterli (kucuk-orta liman)
    - Multi-worker: APScheduler JobStore (PostgreSQL) + advisory lock

Devre disi: AIS_SCHEDULER_ENABLED=false env (test/dev icin).
"""

import os
import logging
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)

# Yapılandırma
AIS_SCHEDULER_ENABLED = os.getenv("AIS_SCHEDULER_ENABLED", "true").lower() == "true"
AIS_SYNC_INTERVAL_MIN = int(os.getenv("AIS_SYNC_INTERVAL_MIN", "10"))
NOTIF_INTERVAL_MIN = int(os.getenv("NOTIF_INTERVAL_MIN", "2"))

_scheduler: Optional[AsyncIOScheduler] = None


def _ais_sync_job():
    """AIS pozisyon sync — tum aktif subscription'lar icin pozisyon guncelle."""
    try:
        from app.services.ais_tracker import sync_all_active_subscriptions
        results = sync_all_active_subscriptions()
        # Sadece transition + error olanlari logla (gurultu az)
        transitions = [r for r in results if r.get("transition")]
        errors = [r for r in results if r.get("error")]
        if transitions or errors:
            logger.info(
                "[AIS Sync] %d sub; %d transition, %d hata",
                len(results), len(transitions), len(errors),
            )
            for t in transitions:
                logger.info(
                    "  vessel imo=%s: %s -> %s (%.1f NM)",
                    t.get("imo"), t.get("transition", (None,))[0], t.get("zone"),
                    t.get("distance_nm") or 0.0,
                )
    except Exception as e:
        logger.exception("[AIS Sync] hata: %s", e)


def _notification_dispatcher_job():
    """Sprint 3'te doldurulacak — bekleyen VesselEvent'leri email + in-app olarak gonder."""
    try:
        from app.services.notification_dispatcher import dispatch_pending_notifications
        sent = dispatch_pending_notifications()
        if sent:
            logger.info("[Notif] %d bildirim gonderildi", sent)
    except ImportError:
        # Sprint 3'te eklenecek
        pass
    except Exception as e:
        logger.exception("[Notif] hata: %s", e)


def start_scheduler() -> Optional[AsyncIOScheduler]:
    """Scheduler'i baslat — main.py lifespan startup'inda cagirilir."""
    global _scheduler
    if not AIS_SCHEDULER_ENABLED:
        logger.info("[Scheduler] AIS_SCHEDULER_ENABLED=false — scheduler baslamadi")
        return None
    if _scheduler is not None:
        return _scheduler

    _scheduler = AsyncIOScheduler(timezone="UTC")
    _scheduler.add_job(
        _ais_sync_job,
        trigger=IntervalTrigger(minutes=AIS_SYNC_INTERVAL_MIN),
        id="ais_sync",
        name="AIS Position Sync",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    _scheduler.add_job(
        _notification_dispatcher_job,
        trigger=IntervalTrigger(minutes=NOTIF_INTERVAL_MIN),
        id="notification_dispatcher",
        name="Notification Dispatcher",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    _scheduler.start()
    logger.info(
        "[Scheduler] Started — AIS sync %d dk, notif dispatch %d dk",
        AIS_SYNC_INTERVAL_MIN, NOTIF_INTERVAL_MIN,
    )
    return _scheduler


def shutdown_scheduler():
    global _scheduler
    if _scheduler is not None:
        try:
            _scheduler.shutdown(wait=False)
            logger.info("[Scheduler] Shutdown")
        except Exception:
            pass
        _scheduler = None
