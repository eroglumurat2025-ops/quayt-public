"""
Quayt - aisstream.io WebSocket Listener

Aisstream.io ücretsiz AIS akışına bağlanır, takipteki gemilerin
gerçek pozisyonunu DB'ye yazar.

Çalışma mantığı:
1. Aktif VesselSubscription'lardaki gemilerin MMSI'larını topla.
2. Aisstream WebSocket'e bağlan + MMSI filter ile subscribe ol.
3. PositionReport mesajları geldikçe:
    - Vessel.mmsi -> MMSI eşle (IMO ile vessel zaten kayıtlı)
    - VesselPosition kaydet (lat, lon, speed, course, zone, distance)
    - Zone değişiminde VesselEvent oluştur (notifications_sent=False)
4. Bağlantı kopunca exponential backoff ile yeniden dene.
5. Yeni subscription eklendiğinde periyodik olarak filter'ı güncelle
   (her 60 saniyede bir aktif MMSI listesini yenile).

Lifespan:
- main.py startup: AIS_PROVIDER=aisstream ise task başlat
- main.py shutdown: task'i iptal et

Mock provider için: bu task hiç başlamaz, mevcut APScheduler her 10 dk
get_position() ile sahte data üretir.
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Optional, Set

logger = logging.getLogger(__name__)

AISSTREAM_URL = "wss://stream.aisstream.io/v0/stream"
RECONNECT_BASE_DELAY = 5  # saniye
RECONNECT_MAX_DELAY = 300
FILTER_REFRESH_SEC = 60  # her 60 sn aktif MMSI listesini yenile

_listener_task: Optional[asyncio.Task] = None


def _get_active_mmsi_set() -> Set[int]:
    """Aktif VesselSubscription'lardan unique MMSI listesi.
    Vessel.mmsi yoksa AIS verisinden almak gerekir, simdilik atla.
    """
    from app.database import SessionLocal
    from app.models import VesselSubscription, Vessel

    db = SessionLocal()
    try:
        rows = (
            db.query(Vessel.mmsi)
            .join(VesselSubscription, VesselSubscription.vessel_id == Vessel.id)
            .filter(VesselSubscription.is_active.is_(True))
            .filter(Vessel.mmsi.isnot(None))
            .distinct()
            .all()
        )
        return {r[0] for r in rows if r[0]}
    finally:
        db.close()


def _process_position_message(msg: dict) -> None:
    """
    Aisstream PositionReport mesajini al, VesselPosition kaydet,
    zone transition tespit et + VesselEvent uret.
    """
    from app.database import SessionLocal
    from app.tenant_context import current_tenant_id
    from app.models import Vessel, VesselPosition, VesselEvent, AnchorZone, VesselSubscription
    from app.models.anchor_zone import point_in_polygon, point_in_bbox
    from app.services.ais_tracker import detect_zone, haversine_nm
    from app.ai.ais import PORT_COORDS
    from app.utils.dt import now_utc

    metadata = msg.get("MetaData", {}) or {}
    message_block = msg.get("Message", {}).get("PositionReport", {}) or {}

    mmsi = metadata.get("MMSI")
    if not mmsi:
        return

    lat = metadata.get("latitude") or message_block.get("Latitude")
    lon = metadata.get("longitude") or message_block.get("Longitude")
    if lat is None or lon is None:
        return

    sog = message_block.get("Sog", 0.0) or 0.0  # speed over ground (knots)
    cog = message_block.get("Cog", 0.0) or 0.0  # course over ground (deg)
    heading = message_block.get("TrueHeading")
    if heading == 511:  # AIS undefined
        heading = None

    db = SessionLocal()
    try:
        # MMSI ile vessel'i bul
        vessel = db.query(Vessel).filter(Vessel.mmsi == mmsi).first()
        if not vessel:
            return  # bu MMSI bizim takip listesinde yok

        # Tenant context (RLS bypass icin gerekli)
        tok = current_tenant_id.set(vessel.tenant_id)
        try:
            # Anchor zone'lar (cache edilebilir, simdilik her seferinde fetch)
            anchor_zones = (
                db.query(AnchorZone)
                .filter(AnchorZone.aktif.is_(True))
                .all()
            )

            # Hedef liman (en yakin tanimli zone'un port_code'u)
            port_lat = port_lon = None
            for z in anchor_zones:
                if z.port_code and z.port_code in PORT_COORDS:
                    port_lat, port_lon = PORT_COORDS[z.port_code]
                    break

            zone_name, dist = detect_zone(lat, lon, port_lat, port_lon, anchor_zones)

            vp = VesselPosition(
                vessel_id=vessel.id,
                latitude=lat,
                longitude=lon,
                speed_knots=sog,
                course_deg=cog,
                heading_deg=heading,
                zone=zone_name,
                distance_to_port_nm=dist,
                timestamp=now_utc(),
            )
            db.add(vp)

            # Zone transition kontrolu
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

            if zone_name != prev_zone and zone_name != "unknown":
                event = VesselEvent(
                    vessel_id=vessel.id,
                    event_type=f"zone_change_{zone_name}",
                    zone_from=prev_zone,
                    zone_to=zone_name,
                    distance_nm=dist or 0.0,
                    eta_minutes=None,
                    latitude=lat,
                    longitude=lon,
                    notifications_sent=False,
                    timestamp=now_utc(),
                )
                db.add(event)
                print(
                    f"[aisstream] {vessel.name} (MMSI {mmsi}): "
                    f"{prev_zone} -> {zone_name} ({dist or 0:.1f} NM)",
                    flush=True,
                )

                # Auto-deactivate: gemi demir/yanasik bolgesinden ayrilip
                # uzaklasiyorsa (zone -> "away") tum aktif subscription'lari pasiflestir.
                # Acente "Takibi Birak" tiklamasina gerek kalmaz; servis bittiginde
                # gemi listeden otomatik duser. Yeniden takip icin acente portal'da
                # tekrar ekleyebilir.
                LEAVING_FROM = {"anchorage", "berth", "near", "perimeter"}
                if zone_name == "away" and prev_zone in LEAVING_FROM and (dist or 0) > 30:
                    deactivated = (
                        db.query(VesselSubscription)
                        .filter(
                            VesselSubscription.vessel_id == vessel.id,
                            VesselSubscription.is_active.is_(True),
                        )
                        .update({"is_active": False}, synchronize_session=False)
                    )
                    if deactivated:
                        print(
                            f"[aisstream] {vessel.name}: demir/liman alanindan ayrildi "
                            f"({prev_zone} -> away, {dist:.1f} NM) — "
                            f"{deactivated} subscription pasiflestirildi",
                            flush=True,
                        )

            # VesselCall otomatik durum gecisi — aktif sefer varsa AIS sinyaline
            # gore durum guncellenir (anchored, alongside, shifted_anchor, departed).
            # Operator NOR/working durumlarini manuel girer; AIS sadece pozisyon
            # tabanli durumlari tetikler.
            try:
                from app.services.vessel_call import apply_ais_signal
                vc_event = apply_ais_signal(db, vessel.id, zone_name, dist)
                if vc_event:
                    print(
                        f"[aisstream] {vessel.name}: VesselCall durum "
                        f"{vc_event.from_durum} -> {vc_event.to_durum} (AIS)",
                        flush=True,
                    )
            except Exception as e:
                # VesselCall hook hata verirse position kaydi engellenmez —
                # warning logla, devam et.
                print(f"[aisstream] VesselCall hook hata: {e}", flush=True)

            db.commit()
        finally:
            current_tenant_id.reset(tok)
    except Exception as e:
        logger.exception("[aisstream] _process_position_message hata: %s", e)
        db.rollback()
    finally:
        db.close()


async def _listener_loop(api_key: str) -> None:
    """Ana WebSocket loop — bağlan, dinle, kopunca yeniden dene."""
    import websockets

    delay = RECONNECT_BASE_DELAY
    while True:
        try:
            print(f"[aisstream] Baglaniyor: {AISSTREAM_URL}", flush=True)
            async with websockets.connect(AISSTREAM_URL) as ws:
                # Aktif MMSI'lari al, subscribe ol
                mmsi_set = _get_active_mmsi_set()
                if not mmsi_set:
                    print("[aisstream] Aktif MMSI yok — 60 sn sonra tekrar", flush=True)
                    await asyncio.sleep(60)
                    continue

                subscribe_msg = {
                    "APIKey": api_key,
                    # Tum dunya bounding box'i (Afrika+Akdeniz)
                    "BoundingBoxes": [[[-90, -180], [90, 180]]],
                    "FiltersShipMMSI": [str(m) for m in mmsi_set],
                    "FilterMessageTypes": ["PositionReport"],
                }
                await ws.send(json.dumps(subscribe_msg))
                print(f"[aisstream] Subscribed ({len(mmsi_set)} MMSI: {sorted(mmsi_set)[:5]}...)", flush=True)
                delay = RECONNECT_BASE_DELAY  # reset backoff

                # Filter refresh task — her 60 sn aktif MMSI'lari yenile
                last_refresh = asyncio.get_event_loop().time()

                async for raw_msg in ws:
                    try:
                        msg = json.loads(raw_msg)
                    except Exception:
                        continue
                    if msg.get("MessageType") == "PositionReport":
                        # Sync DB calls — production'da threadpool veya queue'ya tasinabilir
                        try:
                            _process_position_message(msg)
                        except Exception as e:
                            print(f"[aisstream] msg process hata: {e}", flush=True)

                    # Periyodik filter refresh
                    now = asyncio.get_event_loop().time()
                    if now - last_refresh > FILTER_REFRESH_SEC:
                        new_mmsi = _get_active_mmsi_set()
                        if new_mmsi != mmsi_set:
                            print(
                                f"[aisstream] MMSI listesi degisti "
                                f"({len(mmsi_set)} -> {len(new_mmsi)}), reconnect",
                                flush=True,
                            )
                            break  # while loop reconnect
                        last_refresh = now

        except asyncio.CancelledError:
            print("[aisstream] Listener iptal edildi", flush=True)
            return
        except Exception as e:
            print(f"[aisstream] Baglanti hatasi: {e} — {delay} sn sonra tekrar", flush=True)
            await asyncio.sleep(delay)
            delay = min(delay * 2, RECONNECT_MAX_DELAY)


def start_listener() -> Optional[asyncio.Task]:
    """main.py lifespan'da cagrilir — AIS_PROVIDER=aisstream ise baslar."""
    global _listener_task
    provider = os.getenv("AIS_PROVIDER", "mock").lower()
    api_key = os.getenv("AIS_API_KEY", "").strip()

    # print() kullan: uvicorn default WARNING seviyesi logger.info'yu yutar.
    # AIS startup/error mesajlari operatorler icin gorunur olmali.
    print(f"[aisstream] start_listener cagrildi: AIS_PROVIDER={provider} API_KEY_SET={bool(api_key)}", flush=True)

    if provider != "aisstream":
        print(f"[aisstream] AIS_PROVIDER={provider} — listener baslamadi (mock fallback)", flush=True)
        return None
    if not api_key:
        print("[aisstream] AIS_PROVIDER=aisstream ama AIS_API_KEY yok — listener baslamadi", flush=True)
        return None
    if _listener_task is not None and not _listener_task.done():
        return _listener_task

    print("[aisstream] Listener baslatiliyor (WebSocket task)", flush=True)
    _listener_task = asyncio.create_task(_listener_loop(api_key))
    return _listener_task


async def stop_listener() -> None:
    """main.py shutdown'da cagrilir."""
    global _listener_task
    if _listener_task is not None and not _listener_task.done():
        _listener_task.cancel()
        try:
            await _listener_task
        except asyncio.CancelledError:
            pass
    _listener_task = None
