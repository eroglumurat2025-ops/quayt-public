"""
Quayt - Customer Portal API
Faz 2B.5: musteri kendi hesaplarini, tahakkuklarini, konteynerlerini gorur.

Yetki: require_musteri (musteri rolu, customer_id eslestirilmis).
Admin de portala erisebilir (test amacli).
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.auth import require_musteri
from app.models import (
    Customer, Calculation, Invoice, Container, Payment,
    ContainerSlotAssignment, BL, Manifesto, User,
)


router = APIRouter(prefix="/api/portal", tags=["portal"])


def _resolve_customer_id(user: User, db: Session) -> int:
    """Musteri rolu icin user.customer_id zorunlu. Admin test icin
    query parametre kullanabilir ama default user.customer_id."""
    if user.rol == "admin":
        # Admin demo amacli — test ederken query string'den alabiliriz,
        # simdilik user.customer_id varsa onu kullan, yoksa hata.
        if user.customer_id:
            return user.customer_id
        raise HTTPException(
            400,
            "Admin testi icin user'a customer_id atanmali",
        )
    if not user.customer_id:
        raise HTTPException(
            400,
            "Hesabiniz bir musteri ile eslestirilmemis. Yoneticinize basvurun.",
        )
    return user.customer_id


# ============================================================
# My account / overview
# ============================================================


@router.get("/my-account")
def my_account(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Musteri kendisi hakkindaki ozet bilgi + son aktiviteler."""
    cid = _resolve_customer_id(current_user, db)
    cust = db.query(Customer).filter(Customer.id == cid).first()
    if not cust:
        raise HTTPException(404, "Musteri kaydi bulunamadi")

    calc_count = db.query(Calculation).filter(Calculation.customer_id == cid).count()
    open_calcs = db.query(Calculation).filter(
        Calculation.customer_id == cid,
        Calculation.durum == "kesinlesmis",
    ).count()
    invoice_count = db.query(Invoice).filter(Invoice.musteri_id == cid).count()

    # Bekleyen toplam tutar (kesinlesmis hesaplardaki bakiye)
    open_calcs_q = db.query(Calculation).filter(
        Calculation.customer_id == cid,
        Calculation.durum == "kesinlesmis",
    ).all()
    bekleyen = 0.0
    for c in open_calcs_q:
        odenen = sum(p.tutar_usd for p in c.payments if p.durum == "tahsil_edildi")
        bekleyen += float(c.genel_toplam_usd or 0) - odenen

    return {
        "musteri": {
            "id": cust.id,
            "unvan": cust.unvan,
            "vergi_no": cust.vergi_no,
            "vergi_dairesi": cust.vergi_dairesi,
            "adres": cust.adres,
            "telefon": cust.telefon,
            "eposta": cust.eposta,
        },
        "ozet": {
            "toplam_hesap": calc_count,
            "acik_hesap": open_calcs,
            "toplam_tahakkuk": invoice_count,
            "bekleyen_bakiye_usd": round(bekleyen, 2),
        },
    }


@router.get("/my-calculations")
def my_calculations(
    durum: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Musteri kendi hesaplari (sadece kendi customer_id'ye ait)."""
    cid = _resolve_customer_id(current_user, db)
    q = db.query(Calculation).filter(Calculation.customer_id == cid)
    if durum:
        q = q.filter(Calculation.durum == durum)
    rows = q.order_by(desc(Calculation.created_at)).limit(limit).all()

    result = []
    for c in rows:
        odenen = sum(p.tutar_usd for p in c.payments if p.durum == "tahsil_edildi")
        bakiye = float(c.genel_toplam_usd or 0) - odenen
        result.append({
            "id": c.id,
            "ref_no": c.ref_no,
            "gemi_adi": c.gemi_adi,
            "sefer_no": c.sefer_no,
            "durum": c.durum,
            "kalem_sayisi": len(c.items),
            "genel_toplam_usd": c.genel_toplam_usd,
            "genel_toplam_tl": c.genel_toplam_tl,
            "odenen_usd": round(odenen, 2),
            "bakiye_usd": round(bakiye, 2),
            "created_at": c.created_at.isoformat(),
        })
    return result


@router.get("/my-invoices")
def my_invoices(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    cid = _resolve_customer_id(current_user, db)
    rows = (
        db.query(Invoice)
        .filter(Invoice.musteri_id == cid)
        .order_by(Invoice.tarih.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": inv.id,
            "fatura_no": inv.fatura_no,
            "ref_no": inv.ref_no,
            "tarih": inv.tarih.isoformat(),
            "gemi_adi": inv.gemi_adi,
            "ara_toplam_usd": inv.ara_toplam_usd,
            "kdv_usd": inv.kdv_usd,
            "genel_toplam_usd": inv.genel_toplam_usd,
            "genel_toplam_tl": inv.genel_toplam_tl,
            "durum": inv.durum,
            "erp_durum": inv.erp_durum,
            "erp_fatura_no": inv.erp_fatura_no,
            "kalem_sayisi": len(inv.items),
        }
        for inv in rows
    ]


@router.get("/my-containers")
def my_containers(
    only_active_yard: bool = False,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """
    Musteri konteynerleri: BL.acente musteri unvani ile eslesen tum
    konteynerler. (Tam dogru cozum BL.consignee ile musteri eslestirme,
    ama agent simdilik daha kolay bir join.)

    only_active_yard=True ise sadece su an yard'da olanlar.
    """
    cid = _resolve_customer_id(current_user, db)
    cust = db.query(Customer).filter(Customer.id == cid).first()

    # BL'lerden hangi konteynerler (basit join: BL.acente ILIKE musteri.unvan)
    q = (
        db.query(Container)
        .join(BL, Container.bl_id == BL.id)
        .filter(BL.acente.ilike(f"%{cust.unvan}%"))
    )
    rows = q.order_by(Container.id.desc()).limit(limit).all()

    out = []
    for c in rows:
        # Aktif slot atamasi var mi?
        slot = (
            db.query(ContainerSlotAssignment)
            .filter(
                ContainerSlotAssignment.container_id == c.id,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .first()
        )
        if only_active_yard and not slot:
            continue
        out.append({
            "id": c.id,
            "konteyner_no": c.konteyner_no,
            "tip": c.tip,
            "sinif": c.sinif,
            "durum": c.durum,
            "rejim": c.rejim,
            "net_agirlik_kg": c.net_agirlik_kg,
            "yard_aktif": bool(slot),
            "yard_slot_kod": slot.slot.kod if (slot and slot.slot) else None,
            "yard_gate_in": slot.gate_in_tarihi.isoformat() if slot else None,
        })
    return out


@router.get("/my-payments")
def my_payments(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Musterinin tahsilat gecmisi."""
    cid = _resolve_customer_id(current_user, db)
    rows = (
        db.query(Payment)
        .join(Calculation, Payment.calculation_id == Calculation.id)
        .filter(Calculation.customer_id == cid)
        .order_by(Payment.tahsilat_tarihi.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": p.id,
            "ref_no": p.calculation.ref_no if p.calculation else None,
            "tutar_usd": p.tutar_usd,
            "tutar_tl": p.tutar_tl,
            "odeme_birimi": p.odeme_birimi,
            "odeme_tipi": p.odeme_tipi,
            "tahsilat_tarihi": p.tahsilat_tarihi.isoformat(),
            "durum": p.durum,
            "veznedar": p.veznedar_kullanici,
        }
        for p in rows
    ]
