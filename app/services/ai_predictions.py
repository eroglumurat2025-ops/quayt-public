"""
Quayt — AI Predictions (Faz 20)

Operasyonel akilli oneriler:
  1. ETA prediction — AIS pozisyon + hiz + rota'dan tahmini varis zamani
  2. Yard optimization — POD/IMO/agirlik bazli en iyi slot oneri
  3. Crane assignment — gemiye en uygun vinc atama
  4. Anomaly detection — operasyon hizi sapmasi tespit (z-score)
  5. Customer churn — son 90 gun aktif olmayan acente uyari

Mock-first yaklasim: ML model yerine rule-based heuristic. Production'da
gercek ML model entegre edilmek istenirse interface'i bozmadan upgrade.
"""
import math
import statistics
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.models import (
    Vessel, VesselPosition, VesselCall,
    StowageSlot, StowagePlan,
    Equipment, ContainerMove,
    Customer, Calculation,
    YardSlot, YardBlock, ContainerSlotAssignment, Container,
)


# ============ 1. ETA Prediction ============


def predict_eta(db: Session, vessel_id: int, target_lat: float, target_lon: float) -> dict:
    """Geminin hedef noktaya tahmini varis zamani.

    Yontem:
      - Son AIS pozisyon + hiz (knot)
      - Buyuk daire mesafesi (haversine)
      - Hava + akinti factor'leri (mock 1.05-1.15 carpani)

    Returns:
        {eta, distance_nm, current_speed_kn, confidence}
    """
    last_pos = (
        db.query(VesselPosition)
        .filter(VesselPosition.vessel_id == vessel_id)
        .order_by(desc(VesselPosition.timestamp))
        .first()
    )
    if not last_pos:
        return {"error": "AIS pozisyon yok", "vessel_id": vessel_id}

    distance_nm = _haversine_nm(
        last_pos.lat, last_pos.lon, target_lat, target_lon,
    )

    # Hiz bilgisi
    speed = last_pos.sog or 0  # knots
    if speed < 0.5:
        # Demirleme — yeniden hareket icin tahmin yapamayiz
        return {
            "vessel_id": vessel_id,
            "distance_nm": round(distance_nm, 1),
            "current_speed_kn": speed,
            "eta": None,
            "status": "anchored",
            "note": "Gemi demirde — hareket bilgisi yok",
        }

    # Pure travel time
    hours_pure = distance_nm / speed
    # Hava + akinti factor (mock)
    weather_factor = 1.10
    hours_adjusted = hours_pure * weather_factor

    eta = datetime.now(timezone.utc) + timedelta(hours=hours_adjusted)

    # Confidence — mesafeye gore (yakindaysa daha kesin)
    if distance_nm < 50:
        confidence = "high"
    elif distance_nm < 200:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "vessel_id": vessel_id,
        "distance_nm": round(distance_nm, 1),
        "current_speed_kn": speed,
        "weather_factor": weather_factor,
        "estimated_hours": round(hours_adjusted, 1),
        "eta": eta.isoformat(),
        "confidence": confidence,
        "method": "haversine + weather_factor (rule-based)",
    }


def _haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Iki nokta arasi buyuk daire mesafesi (deniz mili)."""
    R_NM = 3440.065  # Earth radius in nautical miles
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2 +
        math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
    )
    c = 2 * math.asin(math.sqrt(a))
    return R_NM * c


# ============ 2. Yard Slot Optimization ============


def suggest_yard_slot(
    db: Session,
    konteyner_no: str,
    pod: Optional[str] = None,
    iso_tip: Optional[str] = None,
    agirlik_kg: Optional[float] = None,
    tenant_id: int = 1,
) -> dict:
    """Konteyner icin en uygun yard slot'u oner.

    Heuristic:
      - Ayni POD'lu konteynerlerin yanına (yukleme kolayligi)
      - Ayni boy/tip (20'/40' karistirma)
      - Bos slotlar onceligi (yoksa stack ekleme)
      - Agir konteyner ust kata gitmemeli (alttan basla)
    """
    # Bos slot'lari bul (basit kural: assignment'i yok)
    free_slots = (
        db.query(YardSlot, YardBlock)
        .join(YardBlock, YardSlot.block_id == YardBlock.id)
        .filter(YardBlock.tenant_id == tenant_id)
        .outerjoin(
            ContainerSlotAssignment,
            (ContainerSlotAssignment.slot_id == YardSlot.id) &
            (ContainerSlotAssignment.gate_out_tarihi == None),  # noqa: E711
        )
        .filter(ContainerSlotAssignment.id == None)  # noqa: E711
        .limit(50)
        .all()
    )

    suggestions = []

    if not free_slots:
        return {
            "konteyner_no": konteyner_no,
            "suggestions": [],
            "note": "Bos slot bulunamadi — yard dolu",
        }

    # Skor hesapla
    for slot, block in free_slots:
        score = 0
        reasons = []

        # 1. Ayni POD komsulugu (en onemli)
        if pod:
            same_pod = (
                db.query(func.count(Container.id))
                .join(ContainerSlotAssignment, ContainerSlotAssignment.container_id == Container.id)
                .filter(ContainerSlotAssignment.slot_id == slot.id)
                .filter(Container.pod == pod)
                .scalar() or 0
            )
            if same_pod > 0:
                score += 50
                reasons.append(f"Ayni POD ({pod}) komsulugu")

        # 2. Block tipine gore uygunluk
        if iso_tip and slot.iso_tip and slot.iso_tip == iso_tip:
            score += 30
            reasons.append("Ayni boy/tip block")

        # 3. Agir konteyner alt kat
        if agirlik_kg and agirlik_kg > 25000:
            tier = getattr(slot, "tier", None) or 1
            if tier == 1:
                score += 20
                reasons.append("Agir konteyner -> alt kat")

        # 4. Block doluluk dengelemesi (orta seviye iyi)
        # (basit rule — gercek doluluk hesaplanabilir)

        suggestions.append({
            "slot_id": slot.id,
            "slot_kod": slot.kod if hasattr(slot, "kod") else None,
            "block_kod": block.kod,
            "score": score,
            "reasons": reasons,
        })

    # Skor'a gore sirala
    suggestions.sort(key=lambda x: x["score"], reverse=True)
    return {
        "konteyner_no": konteyner_no,
        "criteria": {"pod": pod, "iso_tip": iso_tip, "agirlik_kg": agirlik_kg},
        "suggestions": suggestions[:5],
        "total_free_slots_evaluated": len(free_slots),
    }


# ============ 3. Crane Assignment ============


def suggest_crane(
    db: Session, vessel_call_id: int, tenant_id: int = 1,
) -> dict:
    """Vessel call icin uygun vinc onerisi.

    Heuristic:
      - Aktif (busy degil) vinc'leri sec
      - Vessel'a yakin rıhtımdaki vinc'leri once (gelecek)
      - Capacity ve operasyon sayisi (yuk dengelemesi)
    """
    cranes = db.query(Equipment).filter(
        Equipment.tenant_id == tenant_id,
        Equipment.tip == "crane",
        Equipment.aktif == True,  # noqa: E712
    ).all()

    if not cranes:
        return {"vessel_call_id": vessel_call_id, "suggestions": [], "note": "Aktif vinc yok"}

    # Her vincin son 24 saatte yaptigi move sayisi
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    suggestions = []
    for crane in cranes:
        recent_moves = (
            db.query(func.count(ContainerMove.id))
            .filter(ContainerMove.equipment_id == crane.id)
            .filter(ContainerMove.timestamp >= cutoff)
            .scalar() or 0
        )

        # Skor: az kullanilmis vinc oncelikli
        score = 100 - min(recent_moves, 100)
        suggestions.append({
            "crane_id": crane.id,
            "crane_kod": crane.kod,
            "recent_moves_24h": recent_moves,
            "durum": crane.durum,
            "score": score,
        })

    suggestions.sort(key=lambda x: x["score"], reverse=True)
    return {
        "vessel_call_id": vessel_call_id,
        "suggestions": suggestions[:3],
    }


# ============ 4. Anomaly Detection ============


def detect_operation_anomalies(db: Session, vessel_call_id: int) -> dict:
    """Operasyon hizi sapma tespit (z-score).

    Vessel call icindeki container_moves zaman dagilimina bakar:
      - Son 1 saat hizi vs son 8 saat ortalama
      - z-score > 2 -> anomaly (cok yavas/cok hizli)
    """
    now = datetime.now(timezone.utc)
    last_hour_cutoff = now - timedelta(hours=1)
    last_8h_cutoff = now - timedelta(hours=8)

    # Son 8 saat moves
    moves = (
        db.query(ContainerMove)
        .filter(ContainerMove.vessel_call_id == vessel_call_id)
        .filter(ContainerMove.timestamp >= last_8h_cutoff)
        .order_by(ContainerMove.timestamp)
        .all()
    )

    if len(moves) < 10:
        return {
            "vessel_call_id": vessel_call_id,
            "anomalies": [],
            "note": f"Yeterli veri yok ({len(moves)} move) — anomaly tespit guvensiz",
        }

    # Hourly bucket sayim
    hourly_counts = {}
    for m in moves:
        h_key = m.timestamp.replace(minute=0, second=0, microsecond=0)
        hourly_counts[h_key] = hourly_counts.get(h_key, 0) + 1

    counts = list(hourly_counts.values())
    if len(counts) < 4:
        return {
            "vessel_call_id": vessel_call_id,
            "anomalies": [],
            "note": "Yeterli saatlik veri yok",
        }

    mean = statistics.mean(counts)
    stdev = statistics.stdev(counts) if len(counts) > 1 else 0

    # Son saatin sayimi
    last_hour_count = sum(1 for m in moves if m.timestamp >= last_hour_cutoff)

    anomalies = []
    if stdev > 0:
        z = (last_hour_count - mean) / stdev
        if abs(z) > 2:
            severity = "high" if abs(z) > 3 else "medium"
            anomalies.append({
                "type": "operation_speed",
                "severity": severity,
                "last_hour_count": last_hour_count,
                "mean_per_hour": round(mean, 1),
                "z_score": round(z, 2),
                "message": (
                    f"Son 1 saat operasyon ({last_hour_count}) "
                    f"ortalamadan {'yavas' if z < 0 else 'hizli'} "
                    f"(ort: {round(mean, 1)}, z={round(z, 2)})"
                ),
            })

    return {
        "vessel_call_id": vessel_call_id,
        "last_hour_count": last_hour_count,
        "mean_per_hour": round(mean, 1),
        "stdev": round(stdev, 2),
        "total_moves_8h": len(moves),
        "anomalies": anomalies,
    }


# ============ 5. Customer Churn Detection ============


def detect_inactive_customers(db: Session, days: int = 90, tenant_id: int = 1) -> dict:
    """Son N gunde aktivite olmayan musteri/acente listesi.

    Calculation tablosunda son hareketlerine bakar.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Son aktivite per customer
    customers_with_activity = (
        db.query(
            Customer.id, Customer.unvan, Customer.tip,
            func.max(Calculation.created_at).label("last_calc"),
        )
        .outerjoin(Calculation, Calculation.customer_id == Customer.id)
        .filter(Customer.tenant_id == tenant_id)
        .filter(Customer.aktif == True)  # noqa: E712
        .group_by(Customer.id, Customer.unvan, Customer.tip)
        .all()
    )

    inactive = []
    for cid, unvan, tip, last_calc in customers_with_activity:
        if last_calc is None:
            inactive.append({
                "customer_id": cid,
                "unvan": unvan,
                "tip": tip,
                "last_activity": None,
                "days_inactive": None,
                "severity": "high",  # Hic islem olmamis
            })
        else:
            days_ago = (datetime.now(timezone.utc) - last_calc.replace(tzinfo=timezone.utc)).days
            if days_ago >= days:
                severity = "high" if days_ago >= days * 2 else "medium"
                inactive.append({
                    "customer_id": cid,
                    "unvan": unvan,
                    "tip": tip,
                    "last_activity": last_calc.isoformat() if last_calc else None,
                    "days_inactive": days_ago,
                    "severity": severity,
                })

    return {
        "threshold_days": days,
        "inactive_customers": inactive,
        "count": len(inactive),
    }
