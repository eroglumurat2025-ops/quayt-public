"""
Quayt - Predictive AI (Faz 3)

Tahminler:
  - Gemi varış ETA (AIS pozisyon + tarihsel performans)
  - Yard doluluk projeksiyonu (gelecek 24h)
  - Gate yoğunluk tahmini

Yöntem: basit istatistik + lineer projeksiyon (production'da ML/ARIMA).
"""

from datetime import datetime, timedelta
from app.utils.dt import now_utc
from sqlalchemy import func, and_
from sqlalchemy.orm import Session

from app.ai.ais import get_position, calculate_eta, get_port_coords
from app.models import (
    BerthAllocation, GateEvent,
    YardSlot, ContainerSlotAssignment,
)


def predict_vessel_eta(db: Session, imo: int, port: str = "ALSANCAK") -> dict:
    """Gemi pozisyonundan ETA tahmini (AIS + Haversine)."""
    pos = get_position(imo)
    coords = get_port_coords(port)
    if not coords:
        return {"hata": f"Port koordinatı yok: {port}"}

    distance_km, eta = calculate_eta(pos, coords[0], coords[1])

    # Tarihsel ortalama yanaşma süresi (bu IMO için)
    past_allocs = (
        db.query(BerthAllocation)
        .filter(BerthAllocation.imo == imo)
        .filter(BerthAllocation.atd.isnot(None), BerthAllocation.ata.isnot(None))
        .order_by(BerthAllocation.created_at.desc())
        .limit(5).all()
    )
    avg_yanasma_saat = None
    if past_allocs:
        durations = [(a.atd - a.ata).total_seconds() / 3600 for a in past_allocs]
        avg_yanasma_saat = round(sum(durations) / len(durations), 1)

    return {
        "imo": imo,
        "guncel_pozisyon": pos.to_dict(),
        "varis_limanı": port,
        "varis_koordinat": {"lat": coords[0], "lon": coords[1]},
        "mesafe_km": distance_km,
        "tahmini_varis": eta.isoformat(),
        "ortalama_yanasma_saat": avg_yanasma_saat,
        "yontem": "haversine + pozisyon hızı",
    }


def predict_yard_occupancy(db: Session, hours: int = 24) -> dict:
    """
    Yard doluluk projeksiyonu (next N hours).
    Son 7 günün gate-in/out trendinden basit lineer projeksiyon.
    """
    now = now_utc()
    week_ago = now - timedelta(days=7)

    in_per_day = (
        db.query(GateEvent).filter(
            GateEvent.zaman >= week_ago,
            GateEvent.tip == "gate_in",
        ).count() / 7
    )
    out_per_day = (
        db.query(GateEvent).filter(
            GateEvent.zaman >= week_ago,
            GateEvent.tip == "gate_out",
        ).count() / 7
    )
    net_per_day = in_per_day - out_per_day  # pozitif = doluluk artıyor

    total_slot = db.query(YardSlot).filter(YardSlot.aktif == True).count()
    current_dolu = db.query(ContainerSlotAssignment).filter(
        ContainerSlotAssignment.gate_out_tarihi.is_(None),
    ).count()

    projected_change = round(net_per_day * (hours / 24), 1)
    projected_dolu = max(0, min(total_slot, current_dolu + projected_change))
    projected_pct = round(projected_dolu * 100 / total_slot, 1) if total_slot else 0
    current_pct = round(current_dolu * 100 / total_slot, 1) if total_slot else 0

    return {
        "guncel_dolu": current_dolu,
        "guncel_pct": current_pct,
        "tahmin_saat": hours,
        "tahmini_dolu": int(projected_dolu),
        "tahmini_pct": projected_pct,
        "gunluk_giris_ort": round(in_per_day, 1),
        "gunluk_cikis_ort": round(out_per_day, 1),
        "net_gunluk": round(net_per_day, 1),
        "yontem": "7 gun lineer trend",
    }


def predict_gate_load(db: Session, hours: int = 4) -> dict:
    """
    Gate yoğunluk tahmini — son 30 gün aynı saat aralığı ortalaması.
    """
    now = now_utc()
    target_hour = now.hour
    month_ago = now - timedelta(days=30)

    # Son 30 gün, target_hour ± 2 saat aralığında ortalama
    same_hour_events = db.query(GateEvent).filter(
        GateEvent.zaman >= month_ago,
        func.extract("hour", GateEvent.zaman).between(
            (target_hour - 2) % 24, (target_hour + 2) % 24
        ),
    ).count()
    # 30 gün × ~4 saat = 120 örnek; ortalama saatlik
    avg_per_hour = same_hour_events / max(30 * 4, 1)
    expected_n_hours = round(avg_per_hour * hours)

    return {
        "guncel_saat": target_hour,
        "tahmin_saat": hours,
        "beklenen_hareket": expected_n_hours,
        "saatlik_ortalama": round(avg_per_hour, 1),
        "yontem": "30 gun saatlik ortalama",
    }
