"""
Quayt - AIS Tracker Servisi (Sprint 2)

Aktif VesselSubscription'lar icin AIS pozisyonu cek, kaydet, zone
transition uret.

Zone tipleri:
    'far'        : 50 NM uzakta — yaklasma uyarisi (perimeter)
    'approaching': 20 NM        — yakin
    'anchor'     : demir alaninda (polygon icinde)
    'berthed'    : <= 0.5 NM (rihtim mesafesinde)
    'departed'   : son pozisyon limanindan uzaklasiyor
    'unknown'    : pozisyon yok

State machine ile her subscription'in son zone'u takip edilir;
degisirse VesselEvent kaydedilir, notifications_sent=False ile.
Sprint 3'teki notification engine bu kayitlari isleyip mail/in-app
gonderir.

Scheduler: her 10 dk calisir (sync_all_active_subscriptions).
Production'da aisstream.io WebSocket entegrasyonu icin
ais_websocket_listener task'i ayri yazilir (TODO Sprint 2.5).
"""

import math
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    Vessel, VesselPosition, VesselSubscription, VesselEvent,
    AnchorZone,
)
from app.models.anchor_zone import point_in_polygon, point_in_bbox
from app.ai.ais import get_position, calculate_eta, PORT_COORDS
from app.utils.dt import now_utc


# Mesafe esikleri (Nautical Miles)
PERIMETER_NM = 50.0
NEAR_NM = 20.0
BERTHED_NM = 0.5


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Iki nokta arasi mesafe (Nautical Miles)."""
    R_NM = 3440.065  # nautical miles
    lat1, lon1 = math.radians(lat1), math.radians(lon1)
    lat2, lon2 = math.radians(lat2), math.radians(lon2)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * R_NM * math.asin(math.sqrt(a))


def detect_zone(
    lat: float,
    lon: float,
    port_lat: Optional[float],
    port_lon: Optional[float],
    anchor_zones: list[AnchorZone],
) -> tuple[str, Optional[float]]:
    """
    Pozisyondan zone tespiti.
    Returns: (zone_name, distance_to_port_nm or None)

    Oncelik:
        1. Demir alani (polygon kontrolu) -> 'anchor'
        2. Mesafeye gore: berthed | approaching | far
    """
    # Anchor polygon kontrolu — bbox on-filter ile
    for zone in anchor_zones:
        if not point_in_bbox(lat, lon, zone):
            continue
        if point_in_polygon(lat, lon, zone.polygon):
            # Polygon icinde — anchor zone
            dist = None
            if port_lat is not None and port_lon is not None:
                dist = haversine_nm(lat, lon, port_lat, port_lon)
            return ("anchor", dist)

    # Liman koordinati yoksa zone tespiti yapilamaz
    if port_lat is None or port_lon is None:
        return ("unknown", None)

    dist = haversine_nm(lat, lon, port_lat, port_lon)
    if dist <= BERTHED_NM:
        return ("berthed", dist)
    if dist <= NEAR_NM:
        return ("approaching", dist)
    if dist <= PERIMETER_NM:
        return ("far", dist)
    return ("unknown", dist)


def _find_target_port(vessel: Vessel) -> Optional[tuple[float, float, str]]:
    """
    Geminin hedef limani — destination veya en yakin tanimli liman.
    Returns: (lat, lon, port_code) veya None.
    """
    # AIS verisinde destination yok — basitlestirme:
    # En yakin tanimli liman koordinatini kullan (her sync'te yenile).
    # Production'da: vessel.destination + manuel limanlar override.
    return None  # detect_anchor_zones() zaten polygon ile kontrol ediyor


def sync_subscription(db: Session, sub: VesselSubscription) -> dict:
    """
    Tek bir subscription icin AIS pozisyonu cek, VesselPosition kaydet,
    zone transition tespit et, gerekirse VesselEvent uret.

    Returns: ozet dict (debug icin).
    """
    vessel = sub.vessel
    if not vessel:
        return {"error": "vessel yok"}

    # AIS pozisyonu
    try:
        pos = get_position(vessel.imo, vessel.name)
    except Exception as e:
        return {"error": f"AIS hata: {e}"}

    # Aktif demir alanlari (tenant scope'lu)
    anchor_zones = (
        db.query(AnchorZone)
        .filter(AnchorZone.aktif.is_(True))
        .all()
    )

    # Hedef liman: en yakin port_code AnchorZone'lari uzerinden veya
    # global PORT_COORDS yedeginden. Basit: ilk anchor_zone'un port_code'u.
    port_lat, port_lon = None, None
    target_port = None
    for zone in anchor_zones:
        if zone.port_code and zone.port_code in PORT_COORDS:
            port_lat, port_lon = PORT_COORDS[zone.port_code]
            target_port = zone.port_code
            break

    zone_name, dist = detect_zone(pos.lat, pos.lon, port_lat, port_lon, anchor_zones)

    # VesselPosition kaydi
    vp = VesselPosition(
        vessel_id=vessel.id,
        latitude=pos.lat,
        longitude=pos.lon,
        speed_knots=pos.sog,
        course_deg=pos.cog,
        heading_deg=pos.heading,
        zone=zone_name,
        distance_to_port_nm=dist,
        timestamp=now_utc(),
    )
    db.add(vp)

    # Zone transition: son VesselPosition'in zone'u ile karsilastir
    prev_pos = (
        db.query(VesselPosition)
        .filter(
            VesselPosition.vessel_id == vessel.id,
            VesselPosition.id != vp.id,
        )
        .order_by(VesselPosition.timestamp.desc())
        .first()
    )
    prev_zone = prev_pos.zone if prev_pos else None

    event = None
    if zone_name != prev_zone and zone_name != "unknown":
        # Yeni event — sub icin filter et
        # event_type: zone'a gore notify_X tercihiyle eslestir
        notify_flag_map = {
            "far": "notify_perimeter",
            "approaching": "notify_near",
            "anchor": "notify_anchor",
            "berthed": "notify_berthing",
        }
        flag = notify_flag_map.get(zone_name)
        if flag and getattr(sub, flag, False):
            event = VesselEvent(
                vessel_id=vessel.id,
                event_type=f"zone_change_{zone_name}",
                zone_from=prev_zone,
                zone_to=zone_name,
                distance_nm=dist or 0.0,
                eta_minutes=None,
                latitude=pos.lat,
                longitude=pos.lon,
                notifications_sent=False,
                timestamp=now_utc(),
            )
            db.add(event)

    db.commit()
    return {
        "imo": vessel.imo,
        "zone": zone_name,
        "distance_nm": dist,
        "transition": (prev_zone, zone_name) if zone_name != prev_zone else None,
        "event_id": event.id if event else None,
    }


def sync_all_active_subscriptions() -> list[dict]:
    """
    Tum aktif subscription'lar icin pozisyon cek + zone transition uret.
    Scheduler her 10 dakikada cagirir.

    Multi-tenant: her tenant'in subscription'lari kendi context'inde islenir.
    """
    from app.tenant_context import current_tenant_id

    db = SessionLocal()
    results = []
    try:
        # Tum aktif subscription'lar (tenant izolasyonu icin tenant_id = vessel.tenant_id)
        # Listener bypass icin context yok — yine de calisir (default no-tenant filter)
        subs = (
            db.query(VesselSubscription)
            .filter(VesselSubscription.is_active.is_(True))
            .all()
        )
        for sub in subs:
            try:
                tid = sub.vessel.tenant_id if sub.vessel else 1
                tok = current_tenant_id.set(tid)
                try:
                    res = sync_subscription(db, sub)
                    res["sub_id"] = sub.id
                    results.append(res)
                finally:
                    current_tenant_id.reset(tok)
            except Exception as e:
                results.append({"sub_id": sub.id, "error": str(e)})
    finally:
        db.close()
    return results


def get_unprocessed_events(db: Session, limit: int = 100) -> list[VesselEvent]:
    """notifications_sent=False olan event'ler — bildirim engine bunlari isler."""
    return (
        db.query(VesselEvent)
        .filter(VesselEvent.notifications_sent.is_(False))
        .order_by(VesselEvent.timestamp.asc())
        .limit(limit)
        .all()
    )
