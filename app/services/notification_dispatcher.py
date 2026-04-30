"""
Quayt - Notification Dispatcher (Sprint 3)

VesselEvent.notifications_sent=False kayitlari isle:
    - Bu event'i takip eden VesselSubscription'lari bul
    - Her abone icin email gonder (notifications/email.py)
    - In-app event broadcast (events SSE stream)
    - notifications_sent=True ile isaretle

Scheduler (NOTIF_INTERVAL_MIN=2) her 2 dk cagirir.

Mesaj sablonlari zone tipine gore kisilestirilir:
    far         : 'Geminiz limana yaklasiyor (50 NM)'
    approaching : 'Geminiz yakin bolgede (20 NM)'
    anchor      : 'Geminiz demir alanina ulasti'
    berthed     : 'Geminiz rihtima yanasti'
"""

import logging
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    VesselEvent, VesselSubscription, Vessel, EventLog,
)

logger = logging.getLogger(__name__)


# Zone -> abone tarafindaki notify_X bayragi eslemesi
ZONE_NOTIFY_FLAG = {
    "far": "notify_perimeter",
    "approaching": "notify_near",
    "anchor": "notify_anchor",
    "berthed": "notify_berthing",
    "departed": "notify_departure",
}


# Mesaj sablonlari (subject + body)
MESSAGE_TEMPLATES = {
    "far": {
        "subject": "🌊 {name} (IMO {imo}) — limana yaklaşıyor (50 NM)",
        "body": (
            "Sayın {sub_name},\n\n"
            "Takip ettiğiniz {name} (IMO {imo}) gemisi limana 50 deniz mili yakına geldi.\n\n"
            "Mesafe: {distance} NM\n"
            "Pozisyon: {lat:.4f}, {lon:.4f}\n"
            "Zaman (UTC): {timestamp}\n\n"
            "Hazırlıklara başlamanızı öneririz.\n\n"
            "— Quayt TOS"
        ),
    },
    "approaching": {
        "subject": "📍 {name} (IMO {imo}) — yakın (20 NM)",
        "body": (
            "Sayın {sub_name},\n\n"
            "Takip ettiğiniz {name} (IMO {imo}) gemisi limana 20 NM yakınlığa girdi.\n\n"
            "Mesafe: {distance} NM\n"
            "Pozisyon: {lat:.4f}, {lon:.4f}\n"
            "Zaman (UTC): {timestamp}\n\n"
            "Yanaşma planlaması için Berth ekibiyle iletişime geçin.\n\n"
            "— Quayt TOS"
        ),
    },
    "anchor": {
        "subject": "⚓ {name} (IMO {imo}) — demir alanına ulaştı",
        "body": (
            "Sayın {sub_name},\n\n"
            "Takip ettiğiniz {name} (IMO {imo}) gemisi demir alanına ulaştı.\n\n"
            "Pozisyon: {lat:.4f}, {lon:.4f}\n"
            "Zaman (UTC): {timestamp}\n\n"
            "🛳 OPERASYON HAZIRLIĞI: Yanaşma talebi (GYT) açabilirsiniz.\n"
            "Portal → Talepler → Yanaşma Talebi.\n\n"
            "— Quayt TOS"
        ),
    },
    "berthed": {
        "subject": "🛳 {name} (IMO {imo}) — rıhtıma yanaştı",
        "body": (
            "Sayın {sub_name},\n\n"
            "Takip ettiğiniz {name} (IMO {imo}) gemisi rıhtıma yanaştı.\n\n"
            "Zaman (UTC): {timestamp}\n\n"
            "Operasyon başlayabilir.\n\n"
            "— Quayt TOS"
        ),
    },
    "departed": {
        "subject": "🚢 {name} (IMO {imo}) — limandan ayrıldı",
        "body": (
            "Sayın {sub_name},\n\n"
            "Takip ettiğiniz {name} (IMO {imo}) gemisi limandan ayrıldı.\n\n"
            "Zaman (UTC): {timestamp}\n\n"
            "— Quayt TOS"
        ),
    },
}


def _format_message(zone: str, vessel: Vessel, sub: VesselSubscription, event: VesselEvent) -> tuple[str, str]:
    """Mesaj sablonu doldur. Returns: (subject, body)."""
    template = MESSAGE_TEMPLATES.get(zone, {})
    subject_tpl = template.get("subject", "")
    body_tpl = template.get("body", "")
    ctx = {
        "name": vessel.name or f"IMO {vessel.imo}",
        "imo": vessel.imo,
        "sub_name": sub.subscriber_name or "Müşteri",
        "distance": f"{event.distance_nm:.1f}" if event.distance_nm else "?",
        "lat": event.latitude,
        "lon": event.longitude,
        "timestamp": event.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        return subject_tpl.format(**ctx), body_tpl.format(**ctx)
    except Exception:
        return f"Gemi takip: {vessel.name}", f"Zone: {zone}"


def _broadcast_inapp_event(zone: str, vessel: Vessel, sub: VesselSubscription, event: VesselEvent):
    """In-app event broadcast — events SSE stream'e ekle."""
    try:
        from app.events import record_event
        seviye_map = {
            "far": "info",
            "approaching": "info",
            "anchor": "warning",     # operasyon hazirligi
            "berthed": "success",
            "departed": "info",
        }
        zone_label = {
            "far": "Limana yaklaşıyor (50 NM)",
            "approaching": "Yakın (20 NM)",
            "anchor": "Demir alanına ulaştı",
            "berthed": "Rıhtıma yanaştı",
            "departed": "Limandan ayrıldı",
        }
        record_event(
            tip="vessel_zone_change",
            mesaj=f"🚢 {vessel.name} (IMO {vessel.imo}): {zone_label.get(zone, zone)}",
            seviye=seviye_map.get(zone, "info"),
            kullanici=sub.subscriber_name,
            meta={
                "imo": vessel.imo,
                "vessel_name": vessel.name,
                "zone": zone,
                "subscription_id": sub.id,
                "event_id": event.id,
            },
        )
    except Exception as e:
        logger.warning("In-app event broadcast hata: %s", e)


def _send_email_for_event(sub: VesselSubscription, vessel: Vessel, event: VesselEvent, zone: str) -> bool:
    """Tek bir abone icin email gonder. Returns True if sent."""
    if not sub.subscriber_email:
        return False
    try:
        from app.notifications.email import send_email
        subject, body = _format_message(zone, vessel, sub, event)
        send_email(
            to=sub.subscriber_email,
            subject=subject,
            body=body,
            tags=["vessel-tracking", f"zone-{zone}"],
        )
        return True
    except Exception as e:
        logger.warning("Email gonderme hata (sub=%d): %s", sub.id, e)
        return False


def dispatch_pending_notifications(limit: int = 100) -> int:
    """
    Bekleyen VesselEvent kayitlarini isle.
    Returns: gonderilen bildirim sayisi.

    Algoritma:
        1. notifications_sent=False event'leri al (limit kadar)
        2. Her event icin: VesselSubscription'lari bul (vessel_id eslesen,
           is_active=True, notify_X bayragi True)
        3. Her abone icin email + in-app event
        4. Event'i notifications_sent=True isaretle (her abone icin
           gonderim denesi yapildi mi olarak)
    """
    db = SessionLocal()
    sent_count = 0
    try:
        events = (
            db.query(VesselEvent)
            .filter(VesselEvent.notifications_sent.is_(False))
            .order_by(VesselEvent.timestamp.asc())
            .limit(limit)
            .all()
        )
        for event in events:
            # zone_to'dan zone tipini al
            zone = event.zone_to
            flag = ZONE_NOTIFY_FLAG.get(zone)

            if not flag:
                # Bilinmeyen zone — yine de mark sent yap (sonsuz dongu olmasin)
                event.notifications_sent = True
                continue

            vessel = (
                db.query(Vessel)
                .filter(Vessel.id == event.vessel_id)
                .first()
            )
            if not vessel:
                event.notifications_sent = True
                continue

            # Bu vessel'i takip eden + flag aktif olan aboneler
            subs = (
                db.query(VesselSubscription)
                .filter(
                    VesselSubscription.vessel_id == vessel.id,
                    VesselSubscription.is_active.is_(True),
                    getattr(VesselSubscription, flag).is_(True),
                )
                .all()
            )

            for sub in subs:
                # Email
                if _send_email_for_event(sub, vessel, event, zone):
                    sent_count += 1
                # In-app
                _broadcast_inapp_event(zone, vessel, sub, event)

            event.notifications_sent = True

        db.commit()
        return sent_count
    except Exception as e:
        logger.exception("dispatch_pending_notifications hata: %s", e)
        db.rollback()
        return 0
    finally:
        db.close()
