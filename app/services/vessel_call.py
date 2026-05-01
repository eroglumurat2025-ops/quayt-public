"""
VesselCall (Sefer / Port Call) Service Helper

State machine + ortak yardimci fonksiyonlar:
  - transition(call, new_durum, ...)         durum gecisi + event log
  - record_event(call, event_type, ...)      manuel event ekle (NOR, pilot, vs.)
  - apply_ais_signal(vessel_id, zone, dist)  AIS zone change'den otomatik durum

State machine kurali (vessel_call.DURUM_GECISLERI):
    pre_arrival   -> anchored | alongside | cancelled
    anchored      -> alongside | departed | cancelled
    alongside     -> working | shifted_anchor | departed
    working       -> alongside | shifted_anchor | departed
    shifted_anchor-> alongside | departed
    departed/cancelled (terminal)

AIS otomatik durum mantigi:
    Anchorage zone'da ilk pozisyon       -> pre_arrival/alongside -> anchored
    Berth zone'da ilk pozisyon            -> anchored/shifted_anchor -> alongside
    Anchorage'a geri donen yanasik gemi  -> alongside/working -> shifted_anchor
    Away zone + dist > 30 NM             -> herhangi -> departed (auto-deactivate)

Manuel durum gecisleri (NOR kabul, operasyon basla/bitir) operatorler tarafindan
endpoint uzerinden yapilir; AIS sadece pozisyon-tabanli durum sinyalleri tetikler.
"""

from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy.orm import Session

from app.models import VesselCall, VesselCallEvent, DURUM_GECISLERI
from app.utils.dt import now_utc


class InvalidTransition(Exception):
    """Gecersiz state machine gecisi."""
    pass


def transition(
    db: Session,
    call: VesselCall,
    new_durum: str,
    *,
    user_id: Optional[int] = None,
    notlar: Optional[str] = None,
    event_type: str = "durum_change",
    berth_allocation_id: Optional[int] = None,
    timestamp: Optional[datetime] = None,
) -> VesselCallEvent:
    """VesselCall durumunu degistir + event kaydi ac.

    Gecersiz gecislerde InvalidTransition firlatir.
    Cagiran kod commit'e karar verir (servis sadece add yapar).
    """
    valid = DURUM_GECISLERI.get(call.durum, ())
    if new_durum not in valid:
        raise InvalidTransition(
            f"Gecersiz gecis: {call.durum} -> {new_durum}. "
            f"Gecerli: {valid or '(terminal)'}"
        )

    old = call.durum
    ts = timestamp or now_utc()

    # Actual time'lari otomatik isaretle (durum gecisleri ATA/ATB/ATSO/ATD'yi setler)
    if new_durum == "anchored" and call.ata is None:
        call.ata = ts
    elif new_durum == "alongside" and call.atb is None:
        call.atb = ts
    elif new_durum == "working" and call.atso is None:
        call.atso = ts
    elif new_durum == "departed" and call.atd is None:
        call.atd = ts

    call.durum = new_durum

    event = VesselCallEvent(
        tenant_id=call.tenant_id,
        vessel_call_id=call.id,
        event_type=event_type,
        from_durum=old,
        to_durum=new_durum,
        timestamp=ts,
        notlar=notlar,
        user_id=user_id,
        berth_allocation_id=berth_allocation_id,
    )
    db.add(event)
    return event


def record_event(
    db: Session,
    call: VesselCall,
    event_type: str,
    *,
    user_id: Optional[int] = None,
    notlar: Optional[str] = None,
    berth_allocation_id: Optional[int] = None,
    timestamp: Optional[datetime] = None,
) -> VesselCallEvent:
    """Durum gecisi olmayan event ekle (manuel not, NOR olayi, pilot, vs.)."""
    event = VesselCallEvent(
        tenant_id=call.tenant_id,
        vessel_call_id=call.id,
        event_type=event_type,
        from_durum=call.durum,
        to_durum=call.durum,  # ayni — durum degismedi
        timestamp=timestamp or now_utc(),
        notlar=notlar,
        user_id=user_id,
        berth_allocation_id=berth_allocation_id,
    )
    db.add(event)
    return event


def find_active_call(db: Session, vessel_id: int) -> Optional[VesselCall]:
    """Belirli bir gemi icin aktif (henuz departed/cancelled olmamis) sefer."""
    return (
        db.query(VesselCall)
        .filter(
            VesselCall.vessel_id == vessel_id,
            VesselCall.durum.notin_(("departed", "cancelled")),
        )
        .order_by(VesselCall.eta.desc().nullslast(), VesselCall.id.desc())
        .first()
    )


def apply_ais_signal(
    db: Session,
    vessel_id: int,
    zone: Optional[str],
    distance_nm: Optional[float],
    timestamp: Optional[datetime] = None,
) -> Optional[VesselCallEvent]:
    """AIS pozisyon zone degisikliginden otomatik VesselCall durum guncellemesi.

    Sadece tek bir aktif sefer varsa uygulanir; cakisik durumlarda
    operatorun manuel mudahalesi beklenir (None doner).

    Returns:
        VesselCallEvent kaydi (event olusursa), aksi halde None.
    """
    call = find_active_call(db, vessel_id)
    if not call:
        return None

    cur = call.durum
    target: Optional[str] = None
    event_type = "ais_zone_change"
    notlar = f"AIS zone={zone}, dist={distance_nm}"

    if zone == "anchorage" and cur in ("pre_arrival",):
        target = "anchored"
    elif zone in ("berth", "near") and cur in ("pre_arrival", "anchored", "shifted_anchor"):
        target = "alongside"
    elif zone == "anchorage" and cur in ("alongside", "working"):
        target = "shifted_anchor"
    elif zone == "away" and (distance_nm or 0) > 30 and cur in (
        "alongside", "working", "shifted_anchor", "anchored",
    ):
        target = "departed"

    if target is None or target == cur:
        return None

    try:
        return transition(
            db, call, target,
            event_type=event_type,
            notlar=notlar,
            timestamp=timestamp,
        )
    except InvalidTransition:
        # State machine engelliyorsa (rare race), sessizce gec — operator yine
        # manuel duzeltebilir. Event log'a yazma da yapma (yanilticidir).
        return None
