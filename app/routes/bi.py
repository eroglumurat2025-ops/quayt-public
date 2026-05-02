"""
Quayt - BI (Business Intelligence) endpoints

Time-series + aggregation analytics — Chart.js icin hazir veri.

Endpoints:
  GET /api/bi/revenue-trend       - günlük tahsilat trendi (son 30 gun)
  GET /api/bi/gate-heatmap        - 24h x 7gun heatmap matrisi
  GET /api/bi/yard-occupancy-trend - günlük doluluk trendi
  GET /api/bi/top-customers       - top 10 musteri ciro pie
  GET /api/bi/calc-status-pie     - hesap durum dağılımı pie
  GET /api/bi/hourly-activity     - saat bazlı sistem aktivitesi
"""

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.utils.dt import now_utc
from app.models import (
    Calculation, Customer, Payment, GateEvent,
    ContainerSlotAssignment, EventLog, PageVisit,
)


router = APIRouter(prefix="/api/bi", tags=["bi"])


@router.get("/revenue-trend")
def revenue_trend(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    """Günlük tahsilat trendi — Chart.js line chart için."""
    today = now_utc().date()
    start = today - timedelta(days=days - 1)

    rows = (
        db.query(
            func.date(Payment.tahsilat_tarihi).label("gun"),
            func.coalesce(func.sum(Payment.tutar_usd), 0).label("toplam"),
            func.count(Payment.id).label("sayi"),
        )
        .filter(Payment.tahsilat_tarihi >= datetime.combine(start, datetime.min.time()))
        .filter(Payment.durum == "tahsil_edildi")
        .group_by(func.date(Payment.tahsilat_tarihi))
        .all()
    )

    by_day = {str(r.gun): {"toplam": float(r.toplam), "sayi": r.sayi} for r in rows}

    # Eksik günler için 0 doldur
    labels = []
    values = []
    counts = []
    for i in range(days):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        labels.append(ds)
        v = by_day.get(ds, {"toplam": 0, "sayi": 0})
        values.append(round(v["toplam"], 2))
        counts.append(v["sayi"])

    return {
        "labels": labels,
        "datasets": [
            {"label": "Tahsilat (USD)", "data": values, "color": "#10B981"},
            {"label": "Fiş Sayısı", "data": counts, "color": "#0EA5E9"},
        ],
        "toplam": round(sum(values), 2),
        "ortalama_gunluk": round(sum(values) / days, 2),
    }


@router.get("/gate-heatmap")
def gate_heatmap(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db)):
    """Gate hareket 24h x 7gun heatmap — z-data array."""
    start = now_utc() - timedelta(days=days)
    events = db.query(GateEvent.zaman).filter(GateEvent.zaman >= start).all()

    # 7 günler (Pzt=0..Paz=6) × 24 saat
    matrix = [[0] * 24 for _ in range(7)]
    for (zaman,) in events:
        matrix[zaman.weekday()][zaman.hour] += 1

    return {
        "labels_y": ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"],
        "labels_x": [f"{h:02d}" for h in range(24)],
        "data": matrix,
        "max": max(max(row) for row in matrix) if matrix else 0,
    }


@router.get("/yard-occupancy-trend")
def yard_occupancy_trend(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)):
    """
    Yard doluluk trendi (gunluk ortalama).
    Mevcut snapshot için son N gun.
    """
    today = now_utc().date()
    start = today - timedelta(days=days - 1)

    # Her gün için: o gün gate-in olanlar - gate-out olanlar = net
    in_q = (
        db.query(
            func.date(ContainerSlotAssignment.gate_in_tarihi).label("gun"),
            func.count(ContainerSlotAssignment.id).label("count"),
        )
        .filter(ContainerSlotAssignment.gate_in_tarihi >= datetime.combine(start, datetime.min.time()))
        .group_by(func.date(ContainerSlotAssignment.gate_in_tarihi))
        .all()
    )
    out_q = (
        db.query(
            func.date(ContainerSlotAssignment.gate_out_tarihi).label("gun"),
            func.count(ContainerSlotAssignment.id).label("count"),
        )
        .filter(ContainerSlotAssignment.gate_out_tarihi >= datetime.combine(start, datetime.min.time()))
        .filter(ContainerSlotAssignment.gate_out_tarihi.isnot(None))
        .group_by(func.date(ContainerSlotAssignment.gate_out_tarihi))
        .all()
    )

    by_in = {str(r.gun): r.count for r in in_q}
    by_out = {str(r.gun): r.count for r in out_q}

    labels = []
    in_data = []
    out_data = []
    for i in range(days):
        d = start + timedelta(days=i)
        ds = d.isoformat()
        labels.append(ds)
        in_data.append(by_in.get(ds, 0))
        out_data.append(by_out.get(ds, 0))

    return {
        "labels": labels,
        "datasets": [
            {"label": "Giriş", "data": in_data, "color": "#10B981"},
            {"label": "Çıkış", "data": out_data, "color": "#EF4444"},
        ],
    }


@router.get("/top-customers")
def top_customers(limit: int = 10, db: Session = Depends(get_db)):
    """Top N müşteri — ciro pie chart için."""
    rows = (
        db.query(
            Customer.unvan,
            func.coalesce(func.sum(Calculation.genel_toplam_usd), 0).label("toplam"),
        )
        .join(Calculation, Calculation.customer_id == Customer.id)
        .filter(Calculation.durum == "kesinlesmis")
        .group_by(Customer.unvan)
        .order_by(desc("toplam"))
        .limit(limit)
        .all()
    )

    return {
        "labels": [r.unvan for r in rows],
        "values": [round(float(r.toplam), 2) for r in rows],
        "toplam": round(sum(float(r.toplam) for r in rows), 2),
    }


@router.get("/calc-status-pie")
def calc_status_pie(db: Session = Depends(get_db)):
    """Hesap durum dağılımı (taslak/kesinleşmiş/iptal)."""
    rows = (
        db.query(Calculation.durum, func.count(Calculation.id))
        .group_by(Calculation.durum)
        .all()
    )
    DURUM_LABEL = {"taslak": "Taslak", "kesinlesmis": "Kesinleşmiş", "iptal": "İptal"}
    DURUM_COLOR = {"taslak": "#F59E0B", "kesinlesmis": "#10B981", "iptal": "#94A3B8"}
    return {
        "labels": [DURUM_LABEL.get(r[0], r[0]) for r in rows],
        "values": [r[1] for r in rows],
        "colors": [DURUM_COLOR.get(r[0], "#0EA5E9") for r in rows],
    }


@router.get("/hourly-activity")
def hourly_activity(days: int = Query(7, ge=1, le=30), db: Session = Depends(get_db)):
    """Saat bazlı sistem aktivitesi (PageVisit + EventLog)."""
    start = now_utc() - timedelta(days=days)

    # PageVisit per saat
    pv_by_hour = (
        db.query(
            func.extract("hour", PageVisit.zaman).label("saat"),
            func.count(PageVisit.id).label("count"),
        )
        .filter(PageVisit.zaman >= start)
        .group_by("saat").all()
    )
    # EventLog per saat
    ev_by_hour = (
        db.query(
            func.extract("hour", EventLog.zaman).label("saat"),
            func.count(EventLog.id).label("count"),
        )
        .filter(EventLog.zaman >= start)
        .group_by("saat").all()
    )

    pv_dict = {int(r.saat): r.count for r in pv_by_hour}
    ev_dict = {int(r.saat): r.count for r in ev_by_hour}

    labels = [f"{h:02d}:00" for h in range(24)]
    pv_data = [pv_dict.get(h, 0) for h in range(24)]
    ev_data = [ev_dict.get(h, 0) for h in range(24)]

    return {
        "labels": labels,
        "datasets": [
            {"label": "Sayfa Ziyareti", "data": pv_data, "color": "#0EA5E9"},
            {"label": "Sistem Olayı", "data": ev_data, "color": "#8B5CF6"},
        ],
    }


# ============ Faz 10g — Patron BI ============

@router.get("/productivity-trend")
def productivity_trend(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db)):
    """Aylik verim trendi — sefer basina ortalama GMpH (gross moves per hour).

    Data point: gun bazli, o gun tamamlanan seferlerde toplam move / toplam saat.
    """
    from app.models import VesselCall, ContainerMove
    cutoff = now_utc() - timedelta(days=days)

    calls = (
        db.query(VesselCall)
        .filter(VesselCall.atd.isnot(None))
        .filter(VesselCall.atd >= cutoff)
        .filter(VesselCall.atso.isnot(None))
        .all()
    )

    by_day: dict = {}
    for c in calls:
        if not c.atso or not c.atd:
            continue
        op_hours = (c.atd - c.atso).total_seconds() / 3600.0
        if op_hours <= 0:
            continue
        # Bu sefer icin move sayisi
        n = (
            db.query(func.count(ContainerMove.id))
            .filter(ContainerMove.vessel_call_id == c.id)
            .scalar() or 0
        )
        if not n:
            continue
        gmph = n / op_hours
        day_key = c.atd.strftime("%Y-%m-%d")
        d = by_day.setdefault(day_key, {"n": 0, "gmph_total": 0.0, "moves": 0, "saat": 0.0})
        d["n"] += 1
        d["gmph_total"] += gmph
        d["moves"] += n
        d["saat"] += op_hours

    labels = sorted(by_day.keys())
    avg_gmph = [round(by_day[l]["gmph_total"] / by_day[l]["n"], 2) for l in labels]
    moves = [by_day[l]["moves"] for l in labels]

    return {
        "labels": labels,
        "datasets": [
            {"label": "Ortalama GMpH", "data": avg_gmph, "color": "#0E7490"},
            {"label": "Toplam Move", "data": moves, "color": "#10B981"},
        ],
    }


@router.get("/port-stay-trend")
def port_stay_trend(days: int = Query(60, ge=7, le=365), db: Session = Depends(get_db)):
    """Port stay (ATA->ATD saat) ortalama trendi — gun bazli."""
    from app.models import VesselCall
    cutoff = now_utc() - timedelta(days=days)

    calls = (
        db.query(VesselCall)
        .filter(VesselCall.atd.isnot(None))
        .filter(VesselCall.ata.isnot(None))
        .filter(VesselCall.atd >= cutoff)
        .all()
    )

    by_day: dict = {}
    for c in calls:
        hrs = (c.atd - c.ata).total_seconds() / 3600.0
        if hrs <= 0:
            continue
        day_key = c.atd.strftime("%Y-%m-%d")
        d = by_day.setdefault(day_key, {"n": 0, "total_hr": 0.0})
        d["n"] += 1
        d["total_hr"] += hrs

    labels = sorted(by_day.keys())
    avg_hr = [round(by_day[l]["total_hr"] / by_day[l]["n"], 1) for l in labels]
    counts = [by_day[l]["n"] for l in labels]

    return {
        "labels": labels,
        "datasets": [
            {"label": "Ortalama Port Stay (saat)", "data": avg_hr, "color": "#8B5CF6"},
            {"label": "Sefer Sayisi", "data": counts, "color": "#F59E0B"},
        ],
    }


@router.get("/service-mix")
def service_mix(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db)):
    """Hizmet tipi karisimi — son N gunun VesselService kayitlari."""
    from app.models import VesselService
    cutoff = now_utc() - timedelta(days=days)

    rows = (
        db.query(
            VesselService.hizmet_tipi,
            func.count(VesselService.id).label("adet"),
            func.coalesce(func.sum(VesselService.tutar), 0).label("toplam"),
        )
        .filter(VesselService.created_at >= cutoff)
        .filter(VesselService.durum != "iptal")
        .group_by(VesselService.hizmet_tipi)
        .order_by(desc("toplam"))
        .all()
    )

    return {
        "items": [
            {
                "hizmet_tipi": r.hizmet_tipi,
                "adet": int(r.adet),
                "toplam": float(r.toplam or 0),
            }
            for r in rows
        ],
    }


@router.get("/work-order-summary")
def work_order_summary(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db)):
    """Is emri durum dagilimi + ortalama tamamlanma suresi."""
    from app.models import WorkOrder
    cutoff = now_utc() - timedelta(days=days)

    rows = (
        db.query(
            WorkOrder.durum,
            func.count(WorkOrder.id).label("adet"),
        )
        .filter(WorkOrder.created_at >= cutoff)
        .group_by(WorkOrder.durum)
        .all()
    )

    # Ortalama tamamlanma suresi (basladi -> tamamlandi)
    completed = (
        db.query(WorkOrder)
        .filter(WorkOrder.created_at >= cutoff)
        .filter(WorkOrder.basladi_at.isnot(None))
        .filter(WorkOrder.tamamlandi_at.isnot(None))
        .all()
    )
    if completed:
        total = sum(
            (w.tamamlandi_at - w.basladi_at).total_seconds() for w in completed
        )
        avg_min = round(total / 60.0 / len(completed), 1)
    else:
        avg_min = None

    return {
        "durum_dagilimi": {r.durum: int(r.adet) for r in rows},
        "ortalama_tamamlanma_dk": avg_min,
        "tamamlanan_sayisi": len(completed),
    }


@router.get("/customer-revenue-share")
def customer_revenue_share(days: int = Query(90, ge=7, le=365), db: Session = Depends(get_db)):
    """Top 10 musteri gelir payi (kesinlesmis Calculation)."""
    cutoff = now_utc() - timedelta(days=days)

    rows = (
        db.query(
            Calculation.customer_id,
            Customer.unvan,
            func.count(Calculation.id).label("adet"),
            func.coalesce(func.sum(Calculation.genel_toplam_usd), 0).label("toplam"),
        )
        .outerjoin(Customer, Customer.id == Calculation.customer_id)
        .filter(Calculation.durum.in_(("kesinlesmis", "tahsil")))
        .filter(Calculation.created_at >= cutoff)
        .group_by(Calculation.customer_id, Customer.unvan)
        .order_by(desc("toplam"))
        .limit(10)
        .all()
    )

    grand_total = sum(float(r.toplam or 0) for r in rows)
    return {
        "items": [
            {
                "customer_id": r.customer_id,
                "unvan": r.unvan or "—",
                "adet": int(r.adet),
                "toplam": float(r.toplam or 0),
                "yuzde": round(float(r.toplam or 0) / grand_total * 100, 1) if grand_total else 0,
            }
            for r in rows
        ],
        "grand_total": grand_total,
        "donem_gun": days,
    }
