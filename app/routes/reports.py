"""
Quayt - Reports Module (Faz 2E)

Modüler rapor altyapısı:
  - Her rapor REPORTS sözlüğüne kayıtlı
  - Her rapor: meta (ad, kategori, filtreler) + builder fonksiyonu
  - Tek endpoint hem JSON hem Excel hem CSV doner
  - Frontend dinamik tablo render eder

Kapsam:
  Finans:    kasa-gunluk, tahsilat, tahakkuk, musteri-ciro, hesap-listesi
  Operasyon: yard-doluluk, gate-hareket, konteyner-listesi, berth-kullanim
  2C:        gyt-istatistik, cfs-istatistik, sivi-operasyon, talep-listesi, puantor
  Audit:     kullanici-aktivite, sistem-olay
"""

import io
from dataclasses import dataclass, field
from datetime import datetime, timedelta, date
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Calculation, Customer, Payment, Invoice, InvoiceItem,
    YardBlock, YardSlot, ContainerSlotAssignment,
    GateEvent, BerthAllocation, Berth, Container,
    EventLog, ArrivalRequest, CfsRequest,
    LiquidTank, LiquidOperation, ServiceRequest, TallyRecord,
    PageVisit, WeighingRecord,
)


router = APIRouter(prefix="/api/reports", tags=["reports"])


# ============================================================
# Report registry / builder framework
# ============================================================

@dataclass
class FilterField:
    key: str
    label: str
    type: str = "text"  # text, date, select, number
    default: Optional[str] = None
    options: list = field(default_factory=list)  # for select


@dataclass
class ColumnDef:
    key: str
    label: str
    align: str = "left"  # left, right, center
    fmt: str = "text"  # text, money, number, date, datetime, badge


@dataclass
class ReportData:
    title: str
    columns: list[ColumnDef]
    rows: list[dict]
    summary: Optional[dict] = None
    notes: Optional[str] = None


@dataclass
class ReportDef:
    key: str
    ad: str
    kategori: str
    aciklama: str
    filters: list[FilterField]
    builder: Callable[[Session, dict], ReportData]


# ============================================================
# Helper utilities
# ============================================================

def _parse_date(s: Optional[str], default: Optional[date] = None) -> Optional[date]:
    if not s:
        return default
    try:
        return datetime.fromisoformat(s).date()
    except Exception:
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except Exception:
            return default


def _parse_datetime_range(p: dict) -> tuple[datetime, datetime]:
    """Default: son 30 gün."""
    today = datetime.utcnow().date()
    basla = _parse_date(p.get("tarih_basla"), today - timedelta(days=30))
    bitti = _parse_date(p.get("tarih_bitti"), today)
    basla_dt = datetime.combine(basla, datetime.min.time())
    bitti_dt = datetime.combine(bitti, datetime.max.time())
    return basla_dt, bitti_dt


# ============================================================
# Report Builders
# ============================================================

def build_kasa_gunluk(db: Session, p: dict) -> ReportData:
    """Belirtilen gunde kasa hareketleri (tahsilat + iade)."""
    g = _parse_date(p.get("tarih"), datetime.utcnow().date())
    g_start = datetime.combine(g, datetime.min.time())
    g_end = datetime.combine(g, datetime.max.time())

    pays = db.query(Payment).filter(
        Payment.tahsilat_tarihi >= g_start,
        Payment.tahsilat_tarihi <= g_end,
    ).order_by(Payment.tahsilat_tarihi.asc()).all()

    rows = []
    toplam_tahsil = 0.0
    toplam_iade = 0.0
    for pay in pays:
        rows.append({
            "saat": pay.tahsilat_tarihi.strftime("%H:%M"),
            "fis_no": pay.fis_no,
            "ref_no": pay.calculation.ref_no if pay.calculation else "-",
            "musteri": pay.calculation.customer.unvan if pay.calculation and pay.calculation.customer else "-",
            "yontem": pay.odeme_yontemi,
            "tutar_usd": float(pay.tutar_usd),
            "durum": pay.durum,
            "veznedar": pay.veznedar,
        })
        if pay.durum == "tahsil_edildi":
            toplam_tahsil += float(pay.tutar_usd)
        elif pay.durum == "iade_edildi":
            toplam_iade += float(pay.tutar_usd)

    return ReportData(
        title=f"Kasa Günlük Raporu — {g.strftime('%d.%m.%Y')}",
        columns=[
            ColumnDef("saat", "Saat"),
            ColumnDef("fis_no", "Fiş No"),
            ColumnDef("ref_no", "Ref No"),
            ColumnDef("musteri", "Müşteri"),
            ColumnDef("yontem", "Ödeme"),
            ColumnDef("tutar_usd", "Tutar (USD)", align="right", fmt="money"),
            ColumnDef("durum", "Durum", fmt="badge"),
            ColumnDef("veznedar", "Veznedar"),
        ],
        rows=rows,
        summary={
            "Tahsilat (USD)": round(toplam_tahsil, 2),
            "İade (USD)": round(toplam_iade, 2),
            "Net (USD)": round(toplam_tahsil - toplam_iade, 2),
            "Hareket sayısı": len(rows),
        },
    )


def build_tahsilat(db: Session, p: dict) -> ReportData:
    """Tarih aralığında tahsilat listesi."""
    basla, bitti = _parse_datetime_range(p)
    pays = db.query(Payment).filter(
        Payment.tahsilat_tarihi >= basla,
        Payment.tahsilat_tarihi <= bitti,
        Payment.durum == "tahsil_edildi",
    ).order_by(desc(Payment.tahsilat_tarihi)).all()

    rows = []
    toplam = 0.0
    for pay in pays:
        rows.append({
            "tarih": pay.tahsilat_tarihi.strftime("%d.%m.%Y %H:%M"),
            "fis_no": pay.fis_no,
            "ref_no": pay.calculation.ref_no if pay.calculation else "-",
            "musteri": pay.calculation.customer.unvan if pay.calculation and pay.calculation.customer else "-",
            "yontem": pay.odeme_yontemi,
            "tutar_usd": float(pay.tutar_usd),
            "veznedar": pay.veznedar,
        })
        toplam += float(pay.tutar_usd)

    return ReportData(
        title=f"Tahsilat Listesi — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("tarih", "Tarih"),
            ColumnDef("fis_no", "Fiş No"),
            ColumnDef("ref_no", "Ref No"),
            ColumnDef("musteri", "Müşteri"),
            ColumnDef("yontem", "Ödeme"),
            ColumnDef("tutar_usd", "Tutar (USD)", align="right", fmt="money"),
            ColumnDef("veznedar", "Veznedar"),
        ],
        rows=rows,
        summary={"Toplam (USD)": round(toplam, 2), "Tahsilat": len(rows)},
    )


def build_tahakkuk(db: Session, p: dict) -> ReportData:
    """Tahakkuk listesi (tarih + ERP durumu)."""
    basla, bitti = _parse_datetime_range(p)
    durum = (p.get("erp_durum") or "").strip()

    q = db.query(Invoice).filter(
        Invoice.created_at >= basla,
        Invoice.created_at <= bitti,
    )
    if durum:
        q = q.filter(Invoice.erp_durum == durum)
    invs = q.order_by(desc(Invoice.created_at)).all()

    rows = []
    toplam = 0.0
    for inv in invs:
        rows.append({
            "tarih": inv.created_at.strftime("%d.%m.%Y"),
            "fatura_no": inv.fatura_no,
            "ref_no": inv.calculation.ref_no if inv.calculation else "-",
            "musteri": inv.musteri_unvan,
            "tutar_usd": float(inv.genel_toplam_usd or 0),
            "erp_durum": inv.erp_durum,
            "erp_fatura_no": inv.erp_fatura_no or "-",
        })
        toplam += float(inv.genel_toplam_usd or 0)

    return ReportData(
        title=f"Tahakkuk Listesi — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("tarih", "Tarih"),
            ColumnDef("fatura_no", "Tahakkuk No"),
            ColumnDef("ref_no", "Hesap Ref"),
            ColumnDef("musteri", "Müşteri"),
            ColumnDef("tutar_usd", "Tutar (USD)", align="right", fmt="money"),
            ColumnDef("erp_durum", "ERP Durum", fmt="badge"),
            ColumnDef("erp_fatura_no", "ERP No"),
        ],
        rows=rows,
        summary={"Toplam (USD)": round(toplam, 2), "Tahakkuk": len(rows)},
    )


def build_musteri_ciro(db: Session, p: dict) -> ReportData:
    """Müşteri bazlı ciro (kesinleşen hesaplardan)."""
    basla, bitti = _parse_datetime_range(p)

    rows_q = (
        db.query(
            Customer.id, Customer.unvan,
            func.count(Calculation.id).label("hesap_sayisi"),
            func.coalesce(func.sum(Calculation.genel_toplam_usd), 0).label("toplam_usd"),
        )
        .outerjoin(Calculation, Calculation.customer_id == Customer.id)
        .filter(Calculation.created_at >= basla, Calculation.created_at <= bitti)
        .filter(Calculation.durum == "kesinlesmis")
        .group_by(Customer.id, Customer.unvan)
        .order_by(desc("toplam_usd"))
        .all()
    )

    rows = []
    toplam = 0.0
    for r in rows_q:
        rows.append({
            "musteri": r.unvan,
            "hesap_sayisi": r.hesap_sayisi,
            "toplam_usd": float(r.toplam_usd or 0),
        })
        toplam += float(r.toplam_usd or 0)

    return ReportData(
        title=f"Müşteri Bazlı Ciro — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("musteri", "Müşteri"),
            ColumnDef("hesap_sayisi", "Hesap", align="right", fmt="number"),
            ColumnDef("toplam_usd", "Ciro (USD)", align="right", fmt="money"),
        ],
        rows=rows,
        summary={"Toplam Ciro (USD)": round(toplam, 2), "Aktif Müşteri": len(rows)},
    )


def build_hesap_listesi(db: Session, p: dict) -> ReportData:
    """Tüm hesaplar (taslak/kesinleşmiş/iptal)."""
    basla, bitti = _parse_datetime_range(p)
    durum = (p.get("durum") or "").strip()

    q = db.query(Calculation).filter(
        Calculation.created_at >= basla,
        Calculation.created_at <= bitti,
    )
    if durum:
        q = q.filter(Calculation.durum == durum)
    calcs = q.order_by(desc(Calculation.created_at)).all()

    rows = []
    toplam_kesin = 0.0
    for c in calcs:
        rows.append({
            "tarih": c.created_at.strftime("%d.%m.%Y"),
            "ref_no": c.ref_no,
            "musteri": c.customer.unvan if c.customer else "-",
            "gemi": c.gemi_adi or "-",
            "durum": c.durum,
            "tutar_usd": float(c.genel_toplam_usd or 0),
        })
        if c.durum == "kesinlesmis":
            toplam_kesin += float(c.genel_toplam_usd or 0)

    return ReportData(
        title=f"Hesap Listesi — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("tarih", "Tarih"),
            ColumnDef("ref_no", "Ref No"),
            ColumnDef("musteri", "Müşteri"),
            ColumnDef("gemi", "Gemi"),
            ColumnDef("durum", "Durum", fmt="badge"),
            ColumnDef("tutar_usd", "Tutar (USD)", align="right", fmt="money"),
        ],
        rows=rows,
        summary={"Toplam Hesap": len(rows), "Kesinleşen Ciro (USD)": round(toplam_kesin, 2)},
    )


def build_yard_doluluk(db: Session, p: dict) -> ReportData:
    """Blok bazlı yard doluluk raporu."""
    blocks = db.query(YardBlock).filter(YardBlock.aktif == True).order_by(YardBlock.kod).all()
    rows = []
    total_slots = 0
    total_dolu = 0
    for b in blocks:
        slot_count = db.query(YardSlot).filter(
            YardSlot.block_id == b.id, YardSlot.aktif == True,
        ).count()
        dolu_count = (
            db.query(ContainerSlotAssignment)
            .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
            .filter(YardSlot.block_id == b.id)
            .filter(ContainerSlotAssignment.gate_out_tarihi.is_(None))
            .count()
        )
        pct = round(dolu_count * 100 / slot_count, 1) if slot_count else 0
        rows.append({
            "blok_kod": b.kod,
            "blok_ad": b.ad,
            "tip": b.tip or "-",
            "slot": slot_count,
            "dolu": dolu_count,
            "bos": slot_count - dolu_count,
            "doluluk_pct": pct,
        })
        total_slots += slot_count
        total_dolu += dolu_count

    return ReportData(
        title="Yard Doluluk Raporu",
        columns=[
            ColumnDef("blok_kod", "Blok Kod"),
            ColumnDef("blok_ad", "Blok Adı"),
            ColumnDef("tip", "Tip"),
            ColumnDef("slot", "Toplam Slot", align="right", fmt="number"),
            ColumnDef("dolu", "Dolu", align="right", fmt="number"),
            ColumnDef("bos", "Boş", align="right", fmt="number"),
            ColumnDef("doluluk_pct", "Doluluk %", align="right", fmt="number"),
        ],
        rows=rows,
        summary={
            "Toplam Slot": total_slots,
            "Dolu": total_dolu,
            "Boş": total_slots - total_dolu,
            "Genel Doluluk %": round(total_dolu * 100 / total_slots, 1) if total_slots else 0,
        },
    )


def build_gate_hareket(db: Session, p: dict) -> ReportData:
    """Gate hareketleri (gate-in/out)."""
    basla, bitti = _parse_datetime_range(p)
    tip = (p.get("tip") or "").strip()

    q = db.query(GateEvent).filter(
        GateEvent.zaman >= basla, GateEvent.zaman <= bitti,
    )
    if tip:
        q = q.filter(GateEvent.tip == tip)
    events = q.order_by(desc(GateEvent.zaman)).limit(2000).all()

    rows = []
    in_count = 0
    out_count = 0
    for e in events:
        rows.append({
            "zaman": e.zaman.strftime("%d.%m.%Y %H:%M"),
            "tip": e.tip,
            "konteyner_no": e.container.konteyner_no if e.container else "-",
            "tir_plaka": e.tir_plaka or "-",
            "surucu": e.surucu_ad or "-",
            "kapi": e.kapi_no or "-",
            "operator": e.gate_kullanici or "-",
        })
        if e.tip == "gate_in":
            in_count += 1
        elif e.tip == "gate_out":
            out_count += 1

    return ReportData(
        title=f"Gate Hareket Raporu — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("zaman", "Zaman"),
            ColumnDef("tip", "Tip", fmt="badge"),
            ColumnDef("konteyner_no", "Konteyner"),
            ColumnDef("tir_plaka", "Tır Plakası"),
            ColumnDef("surucu", "Sürücü"),
            ColumnDef("kapi", "Kapı"),
            ColumnDef("operator", "Operatör"),
        ],
        rows=rows,
        summary={"Giriş": in_count, "Çıkış": out_count, "Toplam": len(rows)},
    )


def build_konteyner_listesi(db: Session, p: dict) -> ReportData:
    """Konteyner sicil listesi."""
    durum = (p.get("durum") or "").strip()
    sinif = (p.get("sinif") or "").strip()

    q = db.query(Container)
    if durum:
        q = q.filter(Container.durum == durum)
    if sinif:
        q = q.filter(Container.sinif == sinif)
    cs = q.order_by(desc(Container.created_at)).limit(2000).all()

    rows = []
    for c in cs:
        rows.append({
            "konteyner_no": c.konteyner_no,
            "tip": c.tip or "-",
            "sinif": c.sinif or "-",
            "durum": c.durum or "-",
            "rejim": c.rejim or "-",
            "net_kg": float(c.net_agirlik_kg or 0),
            "muhur": c.muhur_no or "-",
        })

    return ReportData(
        title=f"Konteyner Listesi ({len(rows)})",
        columns=[
            ColumnDef("konteyner_no", "Konteyner"),
            ColumnDef("tip", "Tip"),
            ColumnDef("sinif", "Sınıf"),
            ColumnDef("durum", "Durum", fmt="badge"),
            ColumnDef("rejim", "Rejim"),
            ColumnDef("net_kg", "Net (kg)", align="right", fmt="number"),
            ColumnDef("muhur", "Mühür"),
        ],
        rows=rows,
        summary={"Toplam": len(rows)},
    )


def build_berth_kullanim(db: Session, p: dict) -> ReportData:
    """Pier bazlı yanaşma sayım + saat."""
    basla, bitti = _parse_datetime_range(p)

    berths = db.query(Berth).filter(Berth.aktif == True).order_by(Berth.kod).all()
    rows = []
    for b in berths:
        allocs = db.query(BerthAllocation).filter(
            BerthAllocation.berth_id == b.id,
            BerthAllocation.created_at >= basla,
            BerthAllocation.created_at <= bitti,
        ).all()
        toplam = len(allocs)
        tamamlanan = sum(1 for a in allocs if a.durum == "tamamlandi")
        # Toplam yanaşma süresi (ata-atd farkı)
        toplam_saat = 0
        for a in allocs:
            if a.ata and a.atd:
                toplam_saat += (a.atd - a.ata).total_seconds() / 3600
        rows.append({
            "berth_kod": b.kod,
            "berth_ad": b.ad,
            "toplam_yanasma": toplam,
            "tamamlanan": tamamlanan,
            "toplam_saat": round(toplam_saat, 1),
        })

    return ReportData(
        title=f"Berth Kullanım Raporu — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("berth_kod", "Pier Kod"),
            ColumnDef("berth_ad", "Pier Adı"),
            ColumnDef("toplam_yanasma", "Yanaşma", align="right", fmt="number"),
            ColumnDef("tamamlanan", "Tamamlanan", align="right", fmt="number"),
            ColumnDef("toplam_saat", "Toplam Saat", align="right", fmt="number"),
        ],
        rows=rows,
    )


def build_gyt_istatistik(db: Session, p: dict) -> ReportData:
    """GYT durum bazlı istatistik."""
    basla, bitti = _parse_datetime_range(p)
    gyts = db.query(ArrivalRequest).filter(
        ArrivalRequest.talep_tarihi >= basla, ArrivalRequest.talep_tarihi <= bitti,
    ).order_by(desc(ArrivalRequest.talep_tarihi)).all()

    rows = []
    for g in gyts:
        rows.append({
            "talep_no": g.talep_no,
            "tarih": g.talep_tarihi.strftime("%d.%m.%Y"),
            "servis_tipi": g.servis_tipi,
            "gemi": g.gemi_adi or "-",
            "durum": g.durum,
            "olusturan": g.olusturan_kullanici or "-",
        })

    by_durum = {}
    for r in rows:
        by_durum[r["durum"]] = by_durum.get(r["durum"], 0) + 1

    return ReportData(
        title=f"GYT İstatistik — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("talep_no", "Talep No"),
            ColumnDef("tarih", "Tarih"),
            ColumnDef("servis_tipi", "Servis Tipi"),
            ColumnDef("gemi", "Gemi"),
            ColumnDef("durum", "Durum", fmt="badge"),
            ColumnDef("olusturan", "Oluşturan"),
        ],
        rows=rows,
        summary={"Toplam": len(rows), **{f"{k.title()}": v for k, v in by_durum.items()}},
    )


def build_cfs_istatistik(db: Session, p: dict) -> ReportData:
    """CFS işlem listesi."""
    basla, bitti = _parse_datetime_range(p)
    cfs = db.query(CfsRequest).filter(
        CfsRequest.talep_tarihi >= basla, CfsRequest.talep_tarihi <= bitti,
    ).order_by(desc(CfsRequest.talep_tarihi)).all()

    rows = []
    for c in cfs:
        rows.append({
            "talep_no": c.talep_no,
            "tarih": c.talep_tarihi.strftime("%d.%m.%Y"),
            "tip": c.tip,
            "konteyner": c.konteyner_no or "-",
            "agirlik_kg": float(c.toplam_agirlik_kg or 0),
            "paket": c.paket_sayisi or 0,
            "durum": c.durum,
        })

    return ReportData(
        title=f"CFS İşlem Listesi — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("talep_no", "Talep No"),
            ColumnDef("tarih", "Tarih"),
            ColumnDef("tip", "Tip", fmt="badge"),
            ColumnDef("konteyner", "Konteyner"),
            ColumnDef("agirlik_kg", "Ağırlık (kg)", align="right", fmt="number"),
            ColumnDef("paket", "Paket", align="right", fmt="number"),
            ColumnDef("durum", "Durum", fmt="badge"),
        ],
        rows=rows,
        summary={"Toplam": len(rows)},
    )


def build_sivi_operasyon(db: Session, p: dict) -> ReportData:
    """Sıvı tank operasyonları (tahliye/yükleme)."""
    basla, bitti = _parse_datetime_range(p)
    ops = db.query(LiquidOperation).filter(
        LiquidOperation.created_at >= basla, LiquidOperation.created_at <= bitti,
    ).order_by(desc(LiquidOperation.created_at)).all()

    rows = []
    toplam_m3 = 0.0
    for o in ops:
        rows.append({
            "op_no": o.operasyon_no,
            "tarih": o.created_at.strftime("%d.%m.%Y"),
            "yon": o.yon,
            "tank_kod": o.tank.kod if o.tank else "-",
            "gemi": o.gemi_adi or "-",
            "akiskan": o.akiskan_tipi,
            "plan_m3": float(o.plan_miktar_m3 or 0),
            "gercek_m3": float(o.gerceklesen_m3 or 0),
            "durum": o.durum,
        })
        toplam_m3 += float(o.gerceklesen_m3 or 0)

    return ReportData(
        title=f"Sıvı Operasyon Raporu — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("op_no", "Op No"),
            ColumnDef("tarih", "Tarih"),
            ColumnDef("yon", "Yön", fmt="badge"),
            ColumnDef("tank_kod", "Tank"),
            ColumnDef("gemi", "Gemi"),
            ColumnDef("akiskan", "Akışkan"),
            ColumnDef("plan_m3", "Plan (m³)", align="right", fmt="number"),
            ColumnDef("gercek_m3", "Gerçek (m³)", align="right", fmt="number"),
            ColumnDef("durum", "Durum", fmt="badge"),
        ],
        rows=rows,
        summary={"Toplam Operasyon": len(rows), "Toplam Hacim (m³)": round(toplam_m3, 2)},
    )


def build_talep_listesi(db: Session, p: dict) -> ReportData:
    """ServiceRequest listesi."""
    basla, bitti = _parse_datetime_range(p)
    srs = db.query(ServiceRequest).filter(
        ServiceRequest.talep_tarihi >= basla, ServiceRequest.talep_tarihi <= bitti,
    ).order_by(desc(ServiceRequest.talep_tarihi)).all()

    rows = []
    for s in srs:
        rows.append({
            "talep_no": s.talep_no,
            "tarih": s.talep_tarihi.strftime("%d.%m.%Y"),
            "kategori": s.kategori,
            "baslik": s.baslik,
            "oncelik": s.oncelik,
            "durum": s.durum,
            "atanan": s.atanan_kullanici or "-",
        })

    return ReportData(
        title=f"Servis Talep Listesi — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("talep_no", "Talep No"),
            ColumnDef("tarih", "Tarih"),
            ColumnDef("kategori", "Kategori"),
            ColumnDef("baslik", "Başlık"),
            ColumnDef("oncelik", "Öncelik", fmt="badge"),
            ColumnDef("durum", "Durum", fmt="badge"),
            ColumnDef("atanan", "Atanan"),
        ],
        rows=rows,
        summary={"Toplam": len(rows)},
    )


def build_puantor(db: Session, p: dict) -> ReportData:
    """Puantor sayım kayıtları."""
    basla, bitti = _parse_datetime_range(p)
    nokta = (p.get("nokta") or "").strip()

    q = db.query(TallyRecord).filter(
        TallyRecord.zaman >= basla, TallyRecord.zaman <= bitti,
    )
    if nokta:
        q = q.filter(TallyRecord.nokta == nokta)
    rs = q.order_by(desc(TallyRecord.zaman)).all()

    rows = []
    hasarli = 0
    for r in rs:
        rows.append({
            "zaman": r.zaman.strftime("%d.%m.%Y %H:%M"),
            "nokta": r.nokta,
            "puantor": r.puantor,
            "konteyner": r.konteyner_no or "-",
            "adet": r.sayim_adet or 0,
            "agirlik_kg": float(r.sayim_agirlik_kg or 0),
            "durum_tespit": r.durum_tespit or "-",
        })
        if r.durum_tespit == "hasarli":
            hasarli += 1

    return ReportData(
        title=f"Puantor Sayım Raporu — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("zaman", "Zaman"),
            ColumnDef("nokta", "Nokta", fmt="badge"),
            ColumnDef("puantor", "Puantör"),
            ColumnDef("konteyner", "Konteyner"),
            ColumnDef("adet", "Adet", align="right", fmt="number"),
            ColumnDef("agirlik_kg", "Ağırlık (kg)", align="right", fmt="number"),
            ColumnDef("durum_tespit", "Tespit", fmt="badge"),
        ],
        rows=rows,
        summary={"Toplam Kayıt": len(rows), "Hasarlı Tespit": hasarli},
    )


def build_kullanici_aktivite(db: Session, p: dict) -> ReportData:
    """Kullanıcı bazlı sayfa ziyaret raporu (PageVisit)."""
    basla, bitti = _parse_datetime_range(p)

    rows_q = (
        db.query(
            PageVisit.kullanici, PageVisit.rol,
            func.count(PageVisit.id).label("ziyaret"),
            func.count(func.distinct(PageVisit.path)).label("modul"),
            func.max(PageVisit.zaman).label("son_zaman"),
        )
        .filter(PageVisit.zaman >= basla, PageVisit.zaman <= bitti)
        .group_by(PageVisit.kullanici, PageVisit.rol)
        .order_by(desc("ziyaret"))
        .all()
    )

    rows = []
    for r in rows_q:
        rows.append({
            "kullanici": r.kullanici or "(anonim)",
            "rol": r.rol or "-",
            "ziyaret": r.ziyaret,
            "modul": r.modul,
            "son_zaman": r.son_zaman.strftime("%d.%m.%Y %H:%M") if r.son_zaman else "-",
        })

    return ReportData(
        title=f"Kullanıcı Aktivitesi — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("kullanici", "Kullanıcı"),
            ColumnDef("rol", "Rol", fmt="badge"),
            ColumnDef("ziyaret", "Sayfa Ziyareti", align="right", fmt="number"),
            ColumnDef("modul", "Farklı Modül", align="right", fmt="number"),
            ColumnDef("son_zaman", "Son Aktivite"),
        ],
        rows=rows,
        summary={"Aktif Kullanıcı": len(rows)},
    )


def build_sistem_olay(db: Session, p: dict) -> ReportData:
    """Sistem olayları (EventLog) raporu."""
    basla, bitti = _parse_datetime_range(p)
    seviye = (p.get("seviye") or "").strip()
    tip = (p.get("tip") or "").strip()

    q = db.query(EventLog).filter(
        EventLog.zaman >= basla, EventLog.zaman <= bitti,
    )
    if seviye:
        q = q.filter(EventLog.seviye == seviye)
    if tip:
        q = q.filter(EventLog.tip.like(f"%{tip}%"))
    events = q.order_by(desc(EventLog.zaman)).limit(2000).all()

    rows = []
    by_sev = {}
    for e in events:
        rows.append({
            "zaman": e.zaman.strftime("%d.%m.%Y %H:%M:%S"),
            "tip": e.tip,
            "seviye": e.seviye,
            "mesaj": e.mesaj,
            "kullanici": e.kullanici or "-",
            "entity": f"{e.entity_tipi}:{e.entity_id}" if e.entity_tipi else "-",
        })
        by_sev[e.seviye] = by_sev.get(e.seviye, 0) + 1

    return ReportData(
        title=f"Sistem Olayları — {basla.date()} ~ {bitti.date()}",
        columns=[
            ColumnDef("zaman", "Zaman"),
            ColumnDef("tip", "Tip"),
            ColumnDef("seviye", "Seviye", fmt="badge"),
            ColumnDef("mesaj", "Mesaj"),
            ColumnDef("kullanici", "Kullanıcı"),
            ColumnDef("entity", "Entity"),
        ],
        rows=rows,
        summary={"Toplam Olay": len(rows), **{k.title(): v for k, v in by_sev.items()}},
    )


# ============================================================
# Registry
# ============================================================

_DATE_RANGE_FILTERS = [
    FilterField("tarih_basla", "Başlangıç", type="date"),
    FilterField("tarih_bitti", "Bitiş", type="date"),
]

REPORTS: dict[str, ReportDef] = {
    # Finans
    "kasa-gunluk": ReportDef(
        key="kasa-gunluk", ad="Kasa Günlük Raporu", kategori="Finans",
        aciklama="Belirtilen günde tüm tahsilat ve iade hareketleri.",
        filters=[FilterField("tarih", "Tarih", type="date")],
        builder=build_kasa_gunluk,
    ),
    "tahsilat": ReportDef(
        key="tahsilat", ad="Tahsilat Listesi", kategori="Finans",
        aciklama="Tarih aralığında yapılan tahsilatlar.",
        filters=_DATE_RANGE_FILTERS, builder=build_tahsilat,
    ),
    "tahakkuk": ReportDef(
        key="tahakkuk", ad="Tahakkuk Listesi", kategori="Finans",
        aciklama="Tarih aralığında oluşturulan tahakkuklar (ERP durumu ile).",
        filters=_DATE_RANGE_FILTERS + [
            FilterField("erp_durum", "ERP Durum", type="select",
                        options=["", "beklemede", "gonderildi", "onaylandi", "hata"]),
        ],
        builder=build_tahakkuk,
    ),
    "musteri-ciro": ReportDef(
        key="musteri-ciro", ad="Müşteri Bazlı Ciro", kategori="Finans",
        aciklama="Müşteri bazlı kesinleşen hesap toplamları.",
        filters=_DATE_RANGE_FILTERS, builder=build_musteri_ciro,
    ),
    "hesap-listesi": ReportDef(
        key="hesap-listesi", ad="Hesap Listesi", kategori="Finans",
        aciklama="Tarih aralığında tüm hesaplar (taslak/kesinleşen/iptal).",
        filters=_DATE_RANGE_FILTERS + [
            FilterField("durum", "Durum", type="select",
                        options=["", "taslak", "kesinlesmis", "iptal"]),
        ],
        builder=build_hesap_listesi,
    ),
    # Operasyon
    "yard-doluluk": ReportDef(
        key="yard-doluluk", ad="Yard Doluluk Raporu", kategori="Operasyon",
        aciklama="Blok bazlı slot doluluk yüzdeleri.",
        filters=[], builder=build_yard_doluluk,
    ),
    "gate-hareket": ReportDef(
        key="gate-hareket", ad="Gate Hareket Raporu", kategori="Operasyon",
        aciklama="Tarih aralığında gate-in / gate-out kayıtları.",
        filters=_DATE_RANGE_FILTERS + [
            FilterField("tip", "Tip", type="select",
                        options=["", "gate_in", "gate_out", "iptal"]),
        ],
        builder=build_gate_hareket,
    ),
    "konteyner-listesi": ReportDef(
        key="konteyner-listesi", ad="Konteyner Listesi", kategori="Operasyon",
        aciklama="Tüm konteyner sicili (durum/sınıf filtresi).",
        filters=[
            FilterField("durum", "Durum", type="select",
                        options=["", "dolu", "bos"]),
            FilterField("sinif", "Sınıf", type="select",
                        options=["", "gp", "hc", "rf", "oog", "tk", "fr", "ot", "bd"]),
        ],
        builder=build_konteyner_listesi,
    ),
    "berth-kullanim": ReportDef(
        key="berth-kullanim", ad="Berth Kullanım Raporu", kategori="Operasyon",
        aciklama="Pier bazlı yanaşma sayısı ve toplam saat.",
        filters=_DATE_RANGE_FILTERS, builder=build_berth_kullanim,
    ),
    # Operasyon (2C)
    "gyt-istatistik": ReportDef(
        key="gyt-istatistik", ad="GYT İstatistik", kategori="Operasyon (2C)",
        aciklama="Yanaşma talepleri (durum bazlı dağılım).",
        filters=_DATE_RANGE_FILTERS, builder=build_gyt_istatistik,
    ),
    "cfs-istatistik": ReportDef(
        key="cfs-istatistik", ad="CFS İşlem Listesi", kategori="Operasyon (2C)",
        aciklama="CFS stuffing/stripping/transit işlemleri.",
        filters=_DATE_RANGE_FILTERS, builder=build_cfs_istatistik,
    ),
    "sivi-operasyon": ReportDef(
        key="sivi-operasyon", ad="Sıvı Operasyon Raporu", kategori="Operasyon (2C)",
        aciklama="Tank tahliye/yükleme operasyonları, hacim toplamları.",
        filters=_DATE_RANGE_FILTERS, builder=build_sivi_operasyon,
    ),
    "talep-listesi": ReportDef(
        key="talep-listesi", ad="Servis Talep Listesi", kategori="Operasyon (2C)",
        aciklama="Müşteri/acente operasyon talepleri.",
        filters=_DATE_RANGE_FILTERS, builder=build_talep_listesi,
    ),
    "puantor": ReportDef(
        key="puantor", ad="Puantor Sayım Raporu", kategori="Operasyon (2C)",
        aciklama="Kapı/CFS/yard/gemi/tank kontrol kayıtları.",
        filters=_DATE_RANGE_FILTERS + [
            FilterField("nokta", "Nokta", type="select",
                        options=["", "kapi", "cfs", "yard", "gemi", "tank"]),
        ],
        builder=build_puantor,
    ),
    # Audit
    "kullanici-aktivite": ReportDef(
        key="kullanici-aktivite", ad="Kullanıcı Aktivite Raporu", kategori="Audit",
        aciklama="PageVisit'ten kullanıcı bazlı sayfa ziyaret özetleri.",
        filters=_DATE_RANGE_FILTERS, builder=build_kullanici_aktivite,
    ),
    "sistem-olay": ReportDef(
        key="sistem-olay", ad="Sistem Olayları (Audit)", kategori="Audit",
        aciklama="Tüm sistem olayları (yard, gate, vezne, tahakkuk, vs).",
        filters=_DATE_RANGE_FILTERS + [
            FilterField("seviye", "Seviye", type="select",
                        options=["", "info", "success", "warning", "danger"]),
            FilterField("tip", "Tip içerir", type="text"),
        ],
        builder=build_sistem_olay,
    ),
}


# ============================================================
# Endpoints
# ============================================================

@router.get("")
def list_reports():
    """Mevcut tüm raporları kategorize listeler."""
    return [
        {
            "key": r.key, "ad": r.ad, "kategori": r.kategori,
            "aciklama": r.aciklama,
            "filtreler": [
                {"key": f.key, "label": f.label, "type": f.type,
                 "default": f.default, "options": f.options}
                for f in r.filters
            ],
        }
        for r in REPORTS.values()
    ]


@router.get("/{key}/run")
def run_report(key: str, request: Request, db: Session = Depends(get_db)):
    """Raporu calistir ve JSON dondur. Query params -> filtreler."""
    rd = REPORTS.get(key)
    if not rd:
        raise HTTPException(404, f"Rapor bulunamadi: {key}")

    params = dict(request.query_params)
    data = rd.builder(db, params)

    return {
        "key": rd.key,
        "ad": rd.ad,
        "title": data.title,
        "columns": [
            {"key": c.key, "label": c.label, "align": c.align, "fmt": c.fmt}
            for c in data.columns
        ],
        "rows": data.rows,
        "summary": data.summary,
        "notes": data.notes,
        "row_count": len(data.rows),
        "generated_at": datetime.utcnow().isoformat(),
    }


@router.get("/{key}/excel")
def export_excel(key: str, request: Request, db: Session = Depends(get_db)):
    """Raporu Excel olarak indir."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    rd = REPORTS.get(key)
    if not rd:
        raise HTTPException(404, f"Rapor bulunamadi: {key}")

    params = dict(request.query_params)
    data = rd.builder(db, params)

    wb = Workbook()
    ws = wb.active
    ws.title = rd.ad[:30]

    # Başlık
    ws.append([data.title])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(data.columns))
    title_cell = ws.cell(row=1, column=1)
    title_cell.font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    title_cell.fill = PatternFill("solid", fgColor="0A2540")
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    # Sütun başlıkları
    headers = [c.label for c in data.columns]
    ws.append(headers)
    for col_idx, c in enumerate(data.columns, 1):
        cell = ws.cell(row=2, column=col_idx)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="334155")
        cell.alignment = Alignment(horizontal="center")

    # Satırlar
    for row in data.rows:
        ws.append([row.get(c.key, "") for c in data.columns])

    # Kolon genislikleri
    for col_idx, c in enumerate(data.columns, 1):
        lengths = [len(str(c.label))]
        for r in data.rows[:200]:
            lengths.append(len(str(r.get(c.key, ""))))
        max_len = max(lengths) if lengths else 10
        ws.column_dimensions[ws.cell(row=2, column=col_idx).column_letter].width = min(max_len + 2, 40)

    # Özet
    if data.summary:
        ws.append([])
        ws.append(["Özet"])
        title_row = ws.max_row
        ws.cell(row=title_row, column=1).font = Font(bold=True, size=12)
        for k, v in data.summary.items():
            ws.append([k, v])

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)

    filename = f"{key}_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        bio,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{key}/csv")
def export_csv(key: str, request: Request, db: Session = Depends(get_db)):
    """Raporu CSV olarak indir (UTF-8 BOM ile Türkçe destekli)."""
    import csv
    rd = REPORTS.get(key)
    if not rd:
        raise HTTPException(404, f"Rapor bulunamadi: {key}")

    params = dict(request.query_params)
    data = rd.builder(db, params)

    bio = io.StringIO()
    bio.write("﻿")  # UTF-8 BOM (Excel için)
    writer = csv.writer(bio, delimiter=";", quoting=csv.QUOTE_MINIMAL)

    writer.writerow([data.title])
    writer.writerow([c.label for c in data.columns])
    for row in data.rows:
        writer.writerow([row.get(c.key, "") for c in data.columns])

    if data.summary:
        writer.writerow([])
        writer.writerow(["Özet"])
        for k, v in data.summary.items():
            writer.writerow([k, v])

    out = bio.getvalue().encode("utf-8")
    filename = f"{key}_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.csv"
    return StreamingResponse(
        io.BytesIO(out),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
