"""
Quayt - Dashboard / Wallboard API (Faz 2D)

Yogun KPI'lari tek bir endpoint'te toplar — wallboard auto-refresh icin.
"""

from datetime import datetime, timedelta
from app.utils.dt import now_utc
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.cache import cached, cache as _cache
from app.models import (
    Calculation, Customer, Payment, Invoice,
    YardBlock, YardSlot, ContainerSlotAssignment,
    GateEvent, BerthAllocation, Berth,
    Container, Equipment, WeighingRecord,
    EventLog, ArrivalRequest, CfsRequest,
    LiquidTank, ServiceRequest, TallyRecord,
    Vessel, VesselPosition, VesselSubscription, VesselEvent,
)


router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/kpis")
@cached(ttl=15, key_prefix="dashboard.kpis")
def kpis(db: Session = Depends(get_db)) -> dict[str, Any]:
    """
    Wallboard ve dashboard icin KPI seti.
    Tek istekte hepsi (~20 sayim) — postgres icin sub-second.

    Cache: 15 saniye TTL (Faz 15.3). Wallboard 5sn'de bir poll eder ama
    KPI'lar saniyelik degisim gerektirmiyor — DB yukunu ~2/3 azaltir.
    """
    today = now_utc().date()
    today_start = datetime.combine(today, datetime.min.time())
    yesterday = today - timedelta(days=1)
    week_ago = today - timedelta(days=7)

    # === Finans ===
    total_revenue_usd = db.query(func.coalesce(func.sum(Calculation.genel_toplam_usd), 0)).filter(
        Calculation.durum == "kesinlesmis",
    ).scalar() or 0

    today_revenue_usd = db.query(func.coalesce(func.sum(Payment.tutar_usd), 0)).filter(
        Payment.durum == "tahsil_edildi",
        Payment.tahsilat_tarihi >= today_start,
    ).scalar() or 0

    pending_invoices = db.query(Invoice).filter(Invoice.erp_durum == "beklemede").count()
    draft_calcs = db.query(Calculation).filter(Calculation.durum == "taslak").count()

    # === Yard ===
    total_blocks = db.query(YardBlock).filter(YardBlock.aktif == True).count()
    total_slots = db.query(YardSlot).filter(YardSlot.aktif == True).count()
    occupied_slots = db.query(ContainerSlotAssignment).filter(
        ContainerSlotAssignment.gate_out_tarihi.is_(None),
    ).count()
    yard_doluluk_pct = round(occupied_slots * 100.0 / total_slots, 1) if total_slots > 0 else 0

    # === Gate ===
    gate_today = db.query(GateEvent).filter(GateEvent.zaman >= today_start).count()
    gate_in_today = db.query(GateEvent).filter(
        GateEvent.zaman >= today_start, GateEvent.tip == "gate_in",
    ).count()
    gate_out_today = db.query(GateEvent).filter(
        GateEvent.zaman >= today_start, GateEvent.tip == "gate_out",
    ).count()

    # === Berth ===
    aktif_yanasma = db.query(BerthAllocation).filter(
        BerthAllocation.durum.in_(["yanasti", "yanaşti"]),
    ).count()
    bekleyen_yanasma = db.query(BerthAllocation).filter(
        BerthAllocation.durum == "planli",
    ).count()

    # === Konteynerler ===
    total_containers = db.query(Container).count()

    # === Operasyon (Faz 2C) ===
    aktif_gyt = db.query(ArrivalRequest).filter(
        ArrivalRequest.durum.in_(["acik", "onaylandi", "operasyonda"]),
    ).count()
    aktif_cfs = db.query(CfsRequest).filter(
        CfsRequest.durum.in_(["acik", "onaylandi", "operasyonda"]),
    ).count()
    acik_talep = db.query(ServiceRequest).filter(
        ServiceRequest.durum.in_(["yeni", "atandi", "islemde"]),
    ).count()

    # === Sıvı ===
    aktif_tank = db.query(LiquidTank).filter(LiquidTank.aktif == True).count()
    tank_toplam_doluluk = db.query(
        func.coalesce(func.sum(LiquidTank.mevcut_m3), 0),
        func.coalesce(func.sum(LiquidTank.kapasite_m3), 0),
    ).filter(LiquidTank.aktif == True).first()
    tank_doluluk_pct = 0
    if tank_toplam_doluluk and tank_toplam_doluluk[1]:
        tank_doluluk_pct = round(float(tank_toplam_doluluk[0]) * 100 / float(tank_toplam_doluluk[1]), 1)

    # === Tartim ===
    weighing_today = db.query(WeighingRecord).filter(
        WeighingRecord.zaman >= today_start,
    ).count()

    # === Puantor ===
    tally_today = db.query(TallyRecord).filter(TallyRecord.zaman >= today_start).count()

    # === Aktivite trendi (son 7 gun event sayisi) ===
    weekly_events = db.query(EventLog).filter(EventLog.zaman >= week_ago).count()

    return {
        "as_of": now_utc().isoformat(),
        "finans": {
            "toplam_ciro_usd": round(float(total_revenue_usd), 2),
            "bugun_tahsilat_usd": round(float(today_revenue_usd), 2),
            "bekleyen_tahakkuk": pending_invoices,
            "taslak_hesap": draft_calcs,
        },
        "yard": {
            "blok": total_blocks,
            "slot": total_slots,
            "dolu": occupied_slots,
            "doluluk_pct": yard_doluluk_pct,
        },
        "gate": {
            "bugun_toplam": gate_today,
            "bugun_giris": gate_in_today,
            "bugun_cikis": gate_out_today,
        },
        "berth": {
            "aktif": aktif_yanasma,
            "bekleyen": bekleyen_yanasma,
        },
        "konteyner": {"toplam": total_containers},
        "operasyon": {
            "aktif_gyt": aktif_gyt,
            "aktif_cfs": aktif_cfs,
            "acik_talep": acik_talep,
        },
        "sivi": {
            "aktif_tank": aktif_tank,
            "doluluk_pct": tank_doluluk_pct,
        },
        "tartim_bugun": weighing_today,
        "puantor_bugun": tally_today,
        "haftalik_olay": weekly_events,
    }


@router.get("/timeline")
def timeline(limit: int = 12, db: Session = Depends(get_db)):
    """Wallboard timeline icin son N olay."""
    rows = (
        db.query(EventLog)
        .order_by(EventLog.zaman.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "tip": r.tip,
            "mesaj": r.mesaj,
            "kullanici": r.kullanici,
            "seviye": r.seviye,
            "zaman": r.zaman.isoformat(),
        }
        for r in rows
    ]


@router.get("/active-vessels")
@cached(ttl=20, key_prefix="dashboard.active_vessels")
def active_vessels(db: Session = Depends(get_db)):
    """Aktif yanasma listesi. Cache: 20s (Faz 15.3)."""
    rows = (
        db.query(BerthAllocation, Berth)
        .join(Berth, BerthAllocation.berth_id == Berth.id)
        .filter(BerthAllocation.durum.in_(["yanasti", "yanaşti", "planli"]))
        .order_by(BerthAllocation.eta.asc().nullslast())
        .limit(10)
        .all()
    )
    return [
        {
            "id": ba.id,
            "berth_kod": berth.kod,
            "berth_ad": berth.ad,
            "gemi_adi": ba.vessel_name,
            "durum": ba.durum,
            "eta": ba.eta.isoformat() if ba.eta else None,
            "etd": ba.etd.isoformat() if ba.etd else None,
            "ata": ba.ata.isoformat() if ba.ata else None,
            "atd": ba.atd.isoformat() if ba.atd else None,
        }
        for ba, berth in rows
    ]


@router.get("/incoming-vessels")
@cached(ttl=30, key_prefix="dashboard.incoming_vessels")
def incoming_vessels(db: Session = Depends(get_db), limit: int = 15):
    # Cache: 30s — AIS pozisyonlari saniye saniye degismez, 30s yeterli
    """
    AIS takibinde olan, limana yaklasan gemiler.
    Operasyon paneli widget'i — yaklasma + demir + yanasma durumlarini
    tek listede gosterir, yanasma talebi (GYT) acmak icin auto-link sunar.

    Sirala: anchor (en yakin) -> berthed -> approaching -> far.
    """
    # Aktif takipteki vessel'lar icin son pozisyon
    subs_vessel_ids = [
        s.vessel_id
        for s in db.query(VesselSubscription)
        .filter(VesselSubscription.is_active.is_(True))
        .all()
    ]
    if not subs_vessel_ids:
        return []

    # Her vessel'in en son pozisyonu — subquery
    from sqlalchemy import desc
    out = []
    seen = set()
    for vid in subs_vessel_ids:
        if vid in seen:
            continue
        seen.add(vid)
        last_pos = (
            db.query(VesselPosition)
            .filter(VesselPosition.vessel_id == vid)
            .order_by(desc(VesselPosition.timestamp))
            .first()
        )
        if not last_pos or last_pos.zone in (None, "unknown"):
            continue
        # Sadece yakin / anchor / berthed -> dashboard ilgilensin
        if last_pos.zone not in ("far", "approaching", "anchor", "berthed"):
            continue
        vessel = db.query(Vessel).filter(Vessel.id == vid).first()
        if not vessel:
            continue
        # En son zone-change event'i (acentenin son bildirim alma zamani)
        last_event = (
            db.query(VesselEvent)
            .filter(VesselEvent.vessel_id == vid)
            .order_by(desc(VesselEvent.timestamp))
            .first()
        )
        out.append({
            "vessel_id": vid,
            "imo": vessel.imo,
            "vessel_name": vessel.name,
            "zone": last_pos.zone,
            "distance_nm": last_pos.distance_to_port_nm,
            "lat": last_pos.latitude,
            "lon": last_pos.longitude,
            "speed_knots": last_pos.speed_knots,
            "last_position_at": last_pos.timestamp.isoformat(),
            "last_event_at": last_event.timestamp.isoformat() if last_event else None,
            # GYT auto-link: anchor zone'a giren gemiler icin
            "can_open_arrival": last_pos.zone in ("anchor", "approaching"),
        })

    # Sirala
    zone_priority = {"anchor": 0, "berthed": 1, "approaching": 2, "far": 3}
    out.sort(key=lambda x: (zone_priority.get(x["zone"], 9), x["distance_nm"] or 9999))
    return out[:limit]


# ============ Faz 10e — Rol bazli dashboard ============

@router.get("/me")
def my_dashboard(db: Session = Depends(get_db)):
    """Kullaniciya ozel dashboard — tum rollere uygun widget sayilari.

    Client /api/auth/me'den kendi rolunu cekip hangi widget'leri gostereceğini
    secer. Burada sadece sayilari donuyoruz (filtreleme client tarafi).
    """
    from app.models import User as UserM, WorkOrder, VesselCall

    today = now_utc().date()
    today_start = datetime.combine(today, datetime.min.time())
    week_ago = today - timedelta(days=7)

    # Acik is emirleri sayisi (durum != onaylandi/faturali/iptal)
    acik_wo_durumlar = ("acildi", "atandi", "basladi", "duraklatildi", "tamamlandi")
    acik_wo_count = (
        db.query(func.count(WorkOrder.id))
        .filter(WorkOrder.durum.in_(acik_wo_durumlar))
        .scalar() or 0
    )
    onay_bekleyen_wo = (
        db.query(func.count(WorkOrder.id))
        .filter(WorkOrder.durum == "tamamlandi")
        .scalar() or 0
    )
    bugun_tamamlanan_wo = (
        db.query(func.count(WorkOrder.id))
        .filter(WorkOrder.tamamlandi_at >= today_start)
        .scalar() or 0
    )

    # Tahakkuk: taslakta bekleyen
    bekleyen_tahakkuk = (
        db.query(func.count(Calculation.id))
        .filter(Calculation.durum == "taslak")
        .scalar() or 0
    )

    # Bugünkü gemi (active vessel calls)
    bugun_aktif_call = (
        db.query(func.count(VesselCall.id))
        .filter(VesselCall.durum.in_(("alongside", "working", "anchored")))
        .scalar() or 0
    )

    # Locked / failed login uyarilari (admin icin)
    locked_users = (
        db.query(func.count(UserM.id))
        .filter(UserM.locked_until.isnot(None))
        .scalar() or 0
    )

    # Bugün tahsilat (veznedar/muhasebe icin)
    bugun_tahsilat = db.query(
        func.coalesce(func.sum(Payment.tutar_usd), 0)
    ).filter(
        Payment.durum == "tahsil_edildi",
        Payment.tahsilat_tarihi >= today_start,
    ).scalar() or 0

    # Bekleyen fatura
    bekleyen_fatura = (
        db.query(func.count(Invoice.id))
        .filter(Invoice.erp_durum == "beklemede")
        .scalar() or 0
    )

    # Hafta sonu ozet
    haftalik_revenue = db.query(
        func.coalesce(func.sum(Calculation.genel_toplam_usd), 0)
    ).filter(
        Calculation.durum == "kesinlesmis",
        Calculation.created_at >= week_ago,
    ).scalar() or 0

    return {
        # Operator widgets
        "acik_wo": int(acik_wo_count),
        "onay_bekleyen_wo": int(onay_bekleyen_wo),
        "bugun_tamamlanan_wo": int(bugun_tamamlanan_wo),
        "bugun_aktif_call": int(bugun_aktif_call),
        "bekleyen_tahakkuk": int(bekleyen_tahakkuk),

        # Admin widgets
        "kilitli_kullanici": int(locked_users),

        # Muhasebe / veznedar
        "bugun_tahsilat_usd": float(bugun_tahsilat),
        "bekleyen_fatura": int(bekleyen_fatura),
        "haftalik_gelir_usd": float(haftalik_revenue),

        "guncellendi": now_utc().isoformat(),
    }
