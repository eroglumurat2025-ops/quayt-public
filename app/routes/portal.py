"""
Quayt - Customer Portal API
Faz 2B.5: musteri kendi hesaplarini, tahakkuklarini, konteynerlerini gorur.

Yetki: require_musteri (musteri rolu, customer_id eslestirilmis).
Admin de portala erisebilir (test amacli).
"""

from contextvars import ContextVar
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Request

# ContextVar: middleware her istegin Request'ini buraya koyar.
# _resolve_customer_id() oradan ?customer_id=X parametresini okur.
# Boylelikle 50+ endpoint imzasini degistirmeye gerek kalmaz.
_active_request: ContextVar[Optional[Request]] = ContextVar(
    "_active_request", default=None,
)
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc, distinct, func, or_

from app.database import get_db
from app.auth import require_musteri
from app.models import (
    Customer, Calculation, Invoice, Container, Payment,
    ContainerSlotAssignment, BL, Manifesto, User,
    BerthAllocation, Vessel, VesselSubscription, VesselPosition, VesselEvent,
    ServiceRequest,
)
from app.utils.dt import now_utc


router = APIRouter(prefix="/api/portal", tags=["portal"])


@router.get("/equipment-list")
def portal_equipment_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Portal kullanicisi icin ekipman master listesi.

    Talep formunda 'ekipman secimi' gerekli kategoriler (ic_bosaltma vs.)
    icin liman'in mevcut ekipmanlarini listeler.
    """
    from app.models import Equipment
    rows = (
        db.query(Equipment)
        .filter(Equipment.tenant_id == current_user.tenant_id)
        .filter(Equipment.aktif.is_(True))
        .order_by(Equipment.tip, Equipment.kod)
        .all()
    )
    return [
        {
            "id": e.id, "kod": e.kod, "ad": e.ad, "tip": e.tip,
            "marka": e.marka, "model": e.model,
            "kapasite": e.kapasite, "kapasite_birimi": e.kapasite_birimi,
        }
        for e in rows
    ]


@router.get("/warehouses-list")
def portal_warehouses_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Portal kullanicisi icin kapali depo master listesi (teslim yeri secimi)."""
    from app.models import ClosedWarehouse
    rows = (
        db.query(ClosedWarehouse)
        .filter(ClosedWarehouse.tenant_id == current_user.tenant_id)
        .filter(ClosedWarehouse.aktif.is_(True))
        .order_by(ClosedWarehouse.tip, ClosedWarehouse.kod)
        .all()
    )
    return [
        {
            "id": w.id, "kod": w.kod, "ad": w.ad, "tip": w.tip,
            "alan_m2": w.alan_m2, "kapasite": w.kapasite,
            "kapasite_birimi": w.kapasite_birimi,
        }
        for w in rows
    ]


@router.get("/yard-blocks-list")
def portal_yard_blocks_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Portal kullanicisi icin yard block listesi (acik saha teslim yeri)."""
    from app.models import YardBlock
    rows = (
        db.query(YardBlock)
        .filter(YardBlock.tenant_id == current_user.tenant_id)
        .filter(YardBlock.aktif.is_(True))
        .order_by(YardBlock.kod)
        .all()
    )
    return [
        {"id": b.id, "kod": b.kod, "ad": b.ad if hasattr(b, "ad") else b.kod}
        for b in rows
    ]


def _resolve_customer_id(user: User, db: Session, request=None) -> int:
    """Musteri rolu icin user.customer_id zorunlu.

    Admin: query string ?customer_id=X ZORUNLU. Aksi halde 400 + frontend'de
    secim sayfasi gosterilir (rastgele 'ilk musteri' hatasi onceden vardi —
    yanlislikla baska musterinin verisini gostermek guvenlik riski).
      1. Query string ?customer_id=X -> belirtilen musteri
      2. user.customer_id varsa -> onu kullan (admin'e atanmis demo musteri)
      3. Yoksa -> HTTP 400 (frontend redirect yapar)
    """
    if user.rol == "admin":
        # 1. Query param oncelik (request -> ContextVar fallback)
        req = request or _active_request.get()
        if req is not None:
            cid_qp = req.query_params.get("customer_id")
            if cid_qp:
                try:
                    return int(cid_qp)
                except (ValueError, TypeError):
                    pass

        # 2. user.customer_id (admin'e atanmis musteri varsa, opsiyonel)
        if user.customer_id:
            return user.customer_id

        # 3. Secim yapilmamis — frontend secim sayfasi gostersin
        raise HTTPException(
            status_code=400,
            detail={
                "error": "admin_customer_secim_gerekli",
                "message": "Admin olarak portal'a girmek icin musteri secimi gerekli.",
            },
        )

    # Normal musteri rolu
    if not user.customer_id:
        raise HTTPException(
            400,
            "Hesabiniz bir musteri ile eslestirilmemis. Yoneticinize basvurun.",
        )
    return user.customer_id


# ============================================================
# My account / overview
# ============================================================


@router.get("/admin/customers")
def admin_list_customers(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Admin icin tum aktif musteri listesi (portal'a girmek icin secim).

    Admin disindakiler 403.
    Sadece basit listeleme — id, unvan, tip, kayit tarihi.
    """
    if current_user.rol != "admin":
        raise HTTPException(403, "Bu endpoint admin'e ozel.")

    rows = (
        db.query(Customer)
        .filter(Customer.aktif.is_(True))
        .order_by(Customer.unvan)
        .all()
    )
    return [
        {
            "id": c.id,
            "unvan": c.unvan,
            "tip": c.tip,
            "vergi_no": c.vergi_no,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in rows
    ]


@router.get("/admin/active-customer")
def admin_active_customer(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Admin icin: su an portal'da aktif olan musterinin ozet bilgisi.

    Frontend banner / dropdown gostermek icin kullanir.
    """
    if current_user.rol != "admin":
        raise HTTPException(403, "Bu endpoint admin'e ozel.")
    cid_qp = request.query_params.get("customer_id")
    if not cid_qp:
        return {"selected": False}
    try:
        cid = int(cid_qp)
    except (ValueError, TypeError):
        return {"selected": False, "error": "gecersiz customer_id"}
    cust = db.query(Customer).filter(Customer.id == cid).first()
    if not cust:
        return {"selected": False, "error": "musteri bulunamadi"}
    return {
        "selected": True,
        "customer": {
            "id": cust.id,
            "unvan": cust.unvan,
            "tip": cust.tip,
            "aktif": cust.aktif,
        },
    }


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


@router.get("/pending-approval-invoices")
def pending_approval_invoices(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """
    Acente onayina gonderilmis tahakkuklar — acente onaylar/reddeder.
    Sadece acente kullanicisina ait (customer_id eslesen).
    """
    cid = _resolve_customer_id(current_user, db)
    rows = (
        db.query(Invoice, Calculation)
        .join(Calculation, Invoice.calculation_id == Calculation.id)
        .filter(Calculation.customer_id == cid)
        .filter(Invoice.acente_onay_durumu == "beklemede")
        .filter(Invoice.durum != "iptal")
        .order_by(desc(Invoice.created_at))
        .all()
    )
    return [
        {
            "id": inv.id,
            "fatura_no": inv.fatura_no,
            "calculation_id": calc.id,
            "ref_no": calc.ref_no,
            "tarih": inv.tarih.isoformat(),
            "gemi_adi": calc.gemi_adi,
            "sefer_no": calc.sefer_no,
            "kalem_sayisi": len(inv.items),
            "ara_toplam_usd": inv.ara_toplam_usd,
            "kdv_usd": inv.kdv_usd,
            "genel_toplam_usd": inv.genel_toplam_usd,
            "kur_usd_tl": inv.kur_usd_tl,
            "aciklama": inv.aciklama,
            "olusturan_kullanici": inv.olusturan_kullanici,
        }
        for inv, calc in rows
    ]


@router.post("/invoices/{invoice_id}/approve")
def approve_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Acente tahakkugu onaylar. Cari kaydi acilir."""
    cid = _resolve_customer_id(current_user, db)
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Tahakkuk bulunamadi")
    calc = db.query(Calculation).filter(Calculation.id == inv.calculation_id).first()
    if not calc or calc.customer_id != cid:
        raise HTTPException(403, "Bu tahakkuk size ait degil")
    if inv.acente_onay_durumu != "beklemede":
        raise HTTPException(400, f"Onay icin uygun degil ({inv.acente_onay_durumu})")
    inv.acente_onay_durumu = "onayli"
    inv.acente_onay_tarihi = now_utc()
    inv.acente_onay_yapan = current_user.kullanici_adi
    db.commit()
    return {"id": inv.id, "fatura_no": inv.fatura_no, "durum": "onayli"}


class _AcenteRed(BaseModel):
    sebep: str = Field(..., min_length=3, max_length=500)


@router.post("/invoices/{invoice_id}/tekrar-kontrol")
def tekrar_kontrol_invoice(
    invoice_id: int,
    payload: _AcenteRed,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Acente tahakkugu icin 'tekrar kontrol' talebinde bulunur.

    User feedback: 'Acente portalinda tahakkuk kisminda Onayla/Reddet/
    Tekrar Kontrol Et ekle.'

    Tekrar kontrol = tutar/kalem dogru gibi gorunuyor ama acente
    'finans/tarife tarafindan bir kez daha bakilmasini istiyor'.
    Onay askida kalir, sebep kayda gecer.
    """
    cid = _resolve_customer_id(current_user, db)
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Tahakkuk bulunamadi")
    calc = db.query(Calculation).filter(Calculation.id == inv.calculation_id).first()
    if not calc or calc.customer_id != cid:
        raise HTTPException(403, "Bu tahakkuk size ait degil")
    if inv.acente_onay_durumu not in ("beklemede", "tekrar_kontrol"):
        raise HTTPException(
            400, f"Tekrar kontrol icin uygun degil ({inv.acente_onay_durumu})"
        )
    inv.acente_onay_durumu = "tekrar_kontrol"
    inv.acente_red_sebebi = payload.sebep  # ayni alani kullan (sebep aciklamasi)
    inv.acente_onay_yapan = current_user.kullanici_adi
    inv.acente_onay_tarihi = now_utc()
    db.commit()
    return {
        "id": inv.id,
        "fatura_no": inv.fatura_no,
        "durum": "tekrar_kontrol",
        "sebep": payload.sebep,
    }


@router.post("/invoices/{invoice_id}/reject")
def reject_invoice(
    invoice_id: int,
    payload: _AcenteRed,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Acente tahakkugu reddeder."""
    cid = _resolve_customer_id(current_user, db)
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Tahakkuk bulunamadi")
    calc = db.query(Calculation).filter(Calculation.id == inv.calculation_id).first()
    if not calc or calc.customer_id != cid:
        raise HTTPException(403, "Bu tahakkuk size ait degil")
    if inv.acente_onay_durumu != "beklemede":
        raise HTTPException(400, "Bu tahakkuk zaten karara baglanmis")
    inv.acente_onay_durumu = "red"
    inv.acente_red_sebebi = payload.sebep
    inv.acente_onay_yapan = current_user.kullanici_adi
    db.commit()
    return {"id": inv.id, "fatura_no": inv.fatura_no, "durum": "red"}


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
            "acente_onay_durumu": inv.acente_onay_durumu,
            "acente_onay_tarihi": inv.acente_onay_tarihi.isoformat() if inv.acente_onay_tarihi else None,
            "acente_red_sebebi": inv.acente_red_sebebi if hasattr(inv, "acente_red_sebebi") else None,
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


# ============================================================
# YENI: Gemi listesi (musteri konteynerlerinin oldugu gemiler)
# ============================================================


@router.get("/my-vessels")
def my_vessels(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """
    Musterinin konteynerlerinin oldugu gemilerin listesi.
    Vessel detayi: ad, IMO, ETA/ETD, kac konteyneri var, yanasma durumu.
    """
    try:
        cid = _resolve_customer_id(current_user, db)

        # Musterinin konteynerlerinin baglandigi unique gemiler (manifest > BL > container)
        vessel_rows = (
            db.query(
                Manifesto.id,
                Manifesto.gemi_adi,
                Manifesto.sefer_no,
                Manifesto.gemi_gelis,
                Manifesto.gemi_gidis,
                func.count(distinct(Container.id)).label("konteyner_sayisi"),
            )
            .join(BL, BL.manifesto_id == Manifesto.id)
            .join(Container, Container.bl_id == BL.id)
            .filter(BL.musteri_id == cid)
            .group_by(
                Manifesto.id, Manifesto.gemi_adi,
                Manifesto.sefer_no, Manifesto.gemi_gelis, Manifesto.gemi_gidis,
            )
            .order_by(desc(Manifesto.gemi_gelis))
            .all()
        )

        # Her gemi icin son berth allocation (yanasma durumu)
        out = []
        for v in vessel_rows:
            alloc = (
                db.query(BerthAllocation)
                .filter(BerthAllocation.vessel_name.ilike(f"%{v.gemi_adi}%"))
                .order_by(desc(BerthAllocation.basla))
                .first()
            ) if v.gemi_adi else None

            out.append({
                "manifesto_id": v.id,
                "gemi_adi": v.gemi_adi,
                "imo_no": None,
                "sefer_no": v.sefer_no,
                "gelis_tarihi": v.gemi_gelis.isoformat() if v.gemi_gelis else None,
                "cikis_tarihi": v.gemi_gidis.isoformat() if v.gemi_gidis else None,
                "konteyner_sayisi": v.konteyner_sayisi,
                "yanasma": ({
                    "berth_id": alloc.berth_id,
                    "basla": alloc.basla.isoformat() if alloc.basla else None,
                    "bitis": alloc.bitis.isoformat() if alloc.bitis else None,
                    "durum": alloc.durum,
                } if alloc else None),
            })
        return out
    except HTTPException:
        raise
    except Exception as e:
        # Frontend "Internal S..." JSON parse hatasi yerine asil hatayi gor
        import traceback
        tb = traceback.format_exc()
        raise HTTPException(
            status_code=500,
            detail=f"my-vessels patladi: {type(e).__name__}: {e}",
        )


# ============================================================
# YENI: Aktif operasyon canli durumu
# ============================================================


@router.get("/my-operations")
def my_operations(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """
    Aktif (su an operasyondaki) gemiler ve ilerlemesi.
    Yanasma durumu: 'planlanmis' | 'yanasti' | 'cikti' | 'iptal' | 'demir'
    Aktif olanlar: 'yanasti' veya 'demir' veya bugun-yarin 'planlanmis'.
    """
    try:
        cid = _resolve_customer_id(current_user, db)

        # Musterinin konteynerlerinin oldugu manifestolar (= gemiler) — gemi_adi
        musteri_gemi_adlari = (
            db.query(distinct(Manifesto.gemi_adi))
            .join(BL, BL.manifesto_id == Manifesto.id)
            .join(Container, Container.bl_id == BL.id)
            .filter(BL.musteri_id == cid, Manifesto.gemi_adi.isnot(None))
            .all()
        )
        gemi_adlari = [r[0] for r in musteri_gemi_adlari if r[0]]

        if not gemi_adlari:
            return []

        # Bu gemilere ait aktif berth allocation'lar (vessel_name ile match)
        allocs = (
            db.query(BerthAllocation, Vessel)
            .join(Vessel, BerthAllocation.vessel_id == Vessel.id, isouter=True)
            .filter(
                or_(*[BerthAllocation.vessel_name.ilike(f"%{ad}%") for ad in gemi_adlari])
            )
            .filter(BerthAllocation.durum.in_(["yanasti", "demir", "planlanmis"]))
            .order_by(desc(BerthAllocation.basla))
            .all()
        )

        out = []
        for alloc, vessel in allocs:
            manifesto = (
                db.query(Manifesto)
                .filter(Manifesto.gemi_adi == alloc.vessel_name)
                .order_by(desc(Manifesto.gemi_gelis))
                .first()
            )

            toplam_kont = 0
            kalan_kont = 0
            if manifesto:
                kont_q = (
                    db.query(Container)
                    .join(BL, Container.bl_id == BL.id)
                    .filter(BL.manifesto_id == manifesto.id, BL.musteri_id == cid)
                )
                toplam_kont = kont_q.count()
                kalan_kont = (
                    kont_q.join(
                        ContainerSlotAssignment,
                        ContainerSlotAssignment.container_id == Container.id,
                    )
                    .filter(ContainerSlotAssignment.gate_out_tarihi.is_(None))
                    .count()
                )

            ilerleme = 0
            if toplam_kont > 0:
                cikan = toplam_kont - kalan_kont
                ilerleme = round((cikan / toplam_kont) * 100)

            out.append({
                "alloc_id": alloc.id,
                "gemi_adi": alloc.vessel_name,
                "imo_no": vessel.imo if vessel else None,
                "berth_id": alloc.berth_id,
                "durum": alloc.durum,
                "basla": alloc.basla.isoformat() if alloc.basla else None,
                "bitis": alloc.bitis.isoformat() if alloc.bitis else None,
                "konteyner_toplam": toplam_kont,
                "konteyner_kalan": kalan_kont,
                "ilerleme_yuzde": ilerleme,
            })
        return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"my-operations patladi: {type(e).__name__}: {e}",
        )


# ============================================================
# YENI: Musteri talep girisi + listesi
# ============================================================


class TalepCreate(BaseModel):
    kategori: str = Field(
        ...,
        pattern="^(ic_bosaltma|ic_dolum|dolu_cikis|muayene|tam_tespit|aktarma_kapali_depo|ilaclama|yikama|tamir|numune_alma|ekipman|izin|rapor|ozel_islem|sikayet|diger|stuffing|stripping|gemi_yanasma|posta_talebi)$",
    )
    baslik: str = Field(..., min_length=3, max_length=200)
    aciklama: Optional[str] = Field(None, max_length=2000)
    oncelik: str = Field("normal", pattern="^(dusuk|normal|yuksek|acil)$")
    container_id: Optional[int] = None
    konteyner_no: Optional[str] = Field(None, max_length=20)
    bl_no: Optional[str] = Field(None, max_length=50)
    planlanan_tarih: Optional[str] = None  # ISO format YYYY-MM-DD veya tam datetime
    iletisim_telefon: Optional[str] = Field(None, max_length=50)

    # Sprint 16 — Acente zorunlu alanlari
    yuk_cinsi: Optional[str] = Field(None, max_length=150)
    paketleme_tipi: Optional[str] = Field(None, max_length=150)
    kap_adet: Optional[int] = Field(None, ge=0)
    tonaj_kg: Optional[float] = Field(None, ge=0)
    # Acente konteyner detayi (Sprint 16 ek)
    konteyner_adet: Optional[int] = Field(None, ge=0)
    konteyner_tipi: Optional[str] = Field(None, pattern="^(20|40|45)$")
    iso_kod: Optional[str] = Field(None, max_length=10)

    # Sprint 16 — 3.sahis konteyner secimi (Container.id listesi)
    secili_konteynerler: Optional[list[int]] = None

    # Sprint 16 Faz III — Vardiya secimi
    #   '1' -> 08:00-16:00 (1.vardiya)
    #   '2' -> 16:00-24:00 (2.vardiya)
    vardiya: Optional[str] = Field(None, pattern="^(1|2)$")

    # Sprint 16 Faz V ek — Acente gemi operasyon talebi (kategori=gemi_operasyon)
    vessel_call_id: Optional[int] = None
    operasyon_tipi: Optional[str] = Field(None, pattern="^(tahliye|yukleme|her_ikisi)$")
    tahliye_adet: Optional[int] = Field(None, ge=0)
    yukleme_adet: Optional[int] = Field(None, ge=0)
    vinc_sayisi: Optional[int] = Field(None, ge=1, le=8)
    ek_hizmetler: Optional[dict] = None
    # Sprint 16 Faz V ek2 — Tarih aralig (posta talebi)
    tarih_basla: Optional[str] = None  # ISO datetime
    tarih_bitis: Optional[str] = None

    # Faz 22+ — Manuel gemi yanasma (sefer kaydi henuz yokken)
    manuel_gemi_adi: Optional[str] = Field(None, max_length=200)
    manuel_imo: Optional[str] = Field(None, max_length=20)
    manuel_eta: Optional[str] = None  # ISO datetime
    manuel_acente: Optional[str] = Field(None, max_length=200)
    manuel_sefer_no: Optional[str] = Field(None, max_length=50)


@router.get("/my-requests")
def my_requests(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Musterinin gonderdigi talepler + bagli CFS + fatura takibi.

    3.sahis musteri: talep -> CFS -> tamamlandi -> Calculation kesinlesmis -> Invoice (pesin)
    Acente: talep -> CFS -> tamamlandi -> Calculation taslak (sefer kalkisinda toplu)
    """
    from app.models import CfsRequest, Calculation, Invoice

    cid = _resolve_customer_id(current_user, db)
    rows = (
        db.query(ServiceRequest)
        .filter(ServiceRequest.customer_id == cid)
        .order_by(desc(ServiceRequest.talep_tarihi))
        .limit(limit)
        .all()
    )
    sr_ids = [r.id for r in rows]

    # Bagli CFS'leri map'le
    cfs_map: dict = {}
    if sr_ids:
        for c in (
            db.query(CfsRequest)
            .filter(CfsRequest.service_request_id.in_(sr_ids))
            .all()
        ):
            cfs_map[c.service_request_id] = c

    # Bagli Calculation + Invoice'lari da map'le (CFS'in kaynagi olarak)
    cfs_ids = [c.id for c in cfs_map.values()]
    calc_map: dict = {}
    inv_map: dict = {}
    if cfs_ids:
        # CFS bazli Calculation match: kapsam_aciklamasi + ek_bilgi.cfs_id
        # CalculationItem.kaynak_tip='cfs' + kaynak_id mucalasi
        from app.models import CalculationItem
        rows_ci = (
            db.query(Calculation, CalculationItem)
            .join(CalculationItem, CalculationItem.calculation_id == Calculation.id)
            .filter(CalculationItem.kaynak_tip == "cfs")
            .filter(CalculationItem.kaynak_id.in_(cfs_ids))
            .all()
        )
        for calc, item in rows_ci:
            calc_map[item.kaynak_id] = calc

        calc_ids = [c.id for c in calc_map.values()]
        if calc_ids:
            for inv in (
                db.query(Invoice)
                .filter(Invoice.calculation_id.in_(calc_ids))
                .filter(Invoice.durum == "kesinlesmis")
                .all()
            ):
                inv_map[inv.calculation_id] = inv

    out = []
    for r in rows:
        cfs = cfs_map.get(r.id)
        calc = calc_map.get(cfs.id) if cfs else None
        inv = inv_map.get(calc.id) if calc else None

        out.append({
            "id": r.id,
            "talep_no": r.talep_no,
            "kategori": r.kategori,
            "durum": r.durum,
            "odeme_durumu": r.odeme_durumu,
            "oncelik": r.oncelik,
            "baslik": r.baslik,
            "aciklama": r.aciklama,
            "yanit": r.yanit,
            "planlanan_tarih": r.planlanan_tarih.isoformat() if r.planlanan_tarih else None,
            "talep_tarihi": r.talep_tarihi.isoformat(),
            "tamamlanma_tarihi": r.tamamlanma_tarihi.isoformat() if r.tamamlanma_tarihi else None,
            "atanan_kullanici": r.atanan_kullanici,
            "cfs": {
                "id": cfs.id,
                "talep_no": cfs.talep_no,
                "tip": cfs.tip,
                "durum": cfs.durum,
            } if cfs else None,
            "tahakkuk": {
                "id": calc.id,
                "ref_no": calc.ref_no,
                "durum": calc.durum,
                "tutar_usd": calc.genel_toplam_usd,
            } if calc else None,
            "fatura": {
                "id": inv.id,
                "fatura_no": inv.fatura_no,
                "tutar_usd": inv.genel_toplam_usd,
                "tutar_tl": inv.genel_toplam_tl,
                "pdf_url": f"/api/invoices/{inv.id}/pdf",
            } if inv else None,
        })
    return out


@router.post("/talep-hizmet-hesabi")
def talep_hizmet_hesabi(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Sprint 16 — 3.sahis musteri talep formu hizmet hesaplama.

    Body:
      {
        "kategori": "ic_bosaltma" | "stripping" | ...,
        "secili_konteynerler": [container_id, ...]  veya
        "bl_no": "BL-123",
        "talep_tarihi": "2026-05-04"  (opsiyonel, default bugun)
      }

    Returns:
      {
        "kalemler": [...],          # hesaba katilan
        "odenmis_kalemler": [...],  # gosterim — hesaba katilmaz
        "ara_toplam_usd": ...,
        "genel_toplam_usd": ...,
        "container_sayisi": ...,
      }
    """
    from app.services.hizmet_hesabi import hesapla_3sahis_hizmetler
    from datetime import datetime as _dt

    cid = _resolve_customer_id(current_user, db)

    kategori = payload.get("kategori", "")
    secili = payload.get("secili_konteynerler") or []
    bl_no = payload.get("bl_no")
    bl_id = payload.get("bl_id")
    talep_tarihi_str = payload.get("talep_tarihi")
    talep_tarihi = None
    if talep_tarihi_str:
        try:
            if "T" in talep_tarihi_str:
                talep_tarihi = _dt.fromisoformat(talep_tarihi_str)
            else:
                talep_tarihi = _dt.fromisoformat(talep_tarihi_str + "T00:00:00")
        except ValueError:
            pass

    if not kategori:
        raise HTTPException(400, "kategori gerekli")
    if not secili and not bl_no and not bl_id:
        raise HTTPException(400, "secili_konteynerler veya bl_no gerekli")

    # Sadece kendi konteynerlerini secebilir (musteri rolu icin)
    if secili and current_user.rol == "musteri":
        from app.models import Container
        my_conts = (
            db.query(Container.id)
            .join(BL, Container.bl_id == BL.id)
            .filter(BL.musteri_id == cid)
            .filter(Container.id.in_(secili))
            .all()
        )
        my_ids = {row[0] for row in my_conts}
        invalid = set(secili) - my_ids
        if invalid:
            raise HTTPException(403, f"Bu konteynerler size ait degil: {sorted(invalid)}")

    return hesapla_3sahis_hizmetler(
        db,
        customer_id=cid,
        kategori=kategori,
        secili_container_ids=secili if secili else None,
        bl_id=bl_id,
        bl_no=bl_no,
        talep_tarihi=talep_tarihi,
    )


@router.post("/talep-fiyat-tahmin")
def talep_fiyat_tahmin(
    payload: TalepCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Faz 13c — Talep formu icinden fiyat tahmini (DB'ye yazmadan).

    Musteri talep gondermeden ne odeyecegini gorur. 3.sahis icin onemli
    cunku odeme yaparak talebi onaylar; pesin tutari onceden bilmek lazim.

    Mantik:
      - kategori -> hizmet_kodu prefix mapping (cfs_calculation.py ile ayni)
      - Service.hizmet_kodu match
      - ServiceRate (yil + opsiyonel kont_tip) -> birim_fiyat
      - miktar = paket_sayisi varsa o, yoksa 1
      - tutar = miktar * birim_fiyat
      - kdv = %20 varsayim
    """
    from app.services.cfs_calculation import (
        SR_KATEGORI_HIZMET_MAP, _find_service_by_kod, _service_rate_for,
    )
    from app.models import Container

    cid = _resolve_customer_id(current_user, db)
    cust = db.query(Customer).filter(Customer.id == cid).first()
    cust_tip = (cust.tip if cust else "1_sahis") or "1_sahis"

    # Hizmet kodu mapping
    hizmet_kodu_prefix = SR_KATEGORI_HIZMET_MAP.get(payload.kategori)
    if not hizmet_kodu_prefix:
        return {
            "tahmin_yapilamadi": True,
            "sebep": f"'{payload.kategori}' kategorisi icin fiyat tahmini yapilamiyor",
            "musteri_tip": cust_tip,
        }

    service = _find_service_by_kod(db, hizmet_kodu_prefix)
    if not service:
        return {
            "tahmin_yapilamadi": True,
            "sebep": f"Hizmet katalogunda eslesme yok ({hizmet_kodu_prefix})",
            "musteri_tip": cust_tip,
            "hizmet_kodu_aranan": hizmet_kodu_prefix,
        }

    # Konteyner varsa kont_tip al
    cont = None
    if payload.container_id:
        cont = (
            db.query(Container)
            .join(BL, Container.bl_id == BL.id)
            .filter(
                Container.id == payload.container_id,
                BL.musteri_id == cid,
            )
            .first()
        )

    rate = _service_rate_for(db, service, cont.tip if cont else None)
    if not rate:
        return {
            "tahmin_yapilamadi": True,
            "sebep": "Bu hizmet icin guncel tarife bulunamadi",
            "hizmet_adi": service.hizmet_adi,
            "musteri_tip": cust_tip,
        }

    miktar = 1.0
    birim_fiyat = float(rate.birim_fiyat_usd or 0)
    tutar_usd = round(miktar * birim_fiyat, 2)
    kdv_pct = 20.0
    kdv_usd = round(tutar_usd * (kdv_pct / 100.0), 2)
    genel_usd = round(tutar_usd + kdv_usd, 2)
    kur_usd_tl = 38.5  # TODO: Faz 14'te ayar tablosundan
    genel_tl = round(genel_usd * kur_usd_tl, 2)

    return {
        "tahmin_yapilamadi": False,
        "musteri_tip": cust_tip,
        "hizmet_adi": service.hizmet_adi,
        "hizmet_kodu": service.hizmet_kodu,
        "kont_tip": cont.tip if cont else None,
        "miktar": miktar,
        "miktar_birim": "adet",
        "birim_fiyat_usd": birim_fiyat,
        "ara_toplam_usd": tutar_usd,
        "kdv_pct": kdv_pct,
        "kdv_usd": kdv_usd,
        "genel_toplam_usd": genel_usd,
        "genel_toplam_tl": genel_tl,
        "uyari": (
            "Bu fiyat tahmindir; kesin tutar talep onaylandiktan sonra olusur. "
            + ("3. sahis musteri olarak pesin odeme yapmaniz gerekir." if cust_tip == "3_sahis" else "")
        ),
    }


@router.post("/request", status_code=201)
def create_request(
    payload: TalepCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Musteri yeni operasyon/hizmet talebi gonderir.

    Musteri tipi kurallari:
        acente: stuffing/stripping kategorilerinde bl_no zorunlu
        1_sahis: stripping / dolu_cikis serbest, planlanan_tarih bugun+0
        3_sahis: planlanan_tarih en erken bugun+1; saat>=17:00 ise bugun+2.
                  odeme_durumu='beklemede' baslar (operator tarafindan
                  onaylanana kadar talep programa alinmaz).
    """
    from datetime import datetime, timedelta, time

    cid = _resolve_customer_id(current_user, db)
    cust = db.query(Customer).filter(Customer.id == cid).first()
    cust_tip = (cust.tip if cust else "1_sahis") or "1_sahis"

    # Container FK kontrolu (varsa kendi konteynerimi olmali)
    if payload.container_id:
        cont = (
            db.query(Container)
            .join(BL, Container.bl_id == BL.id)
            .filter(Container.id == payload.container_id, BL.musteri_id == cid)
            .first()
        )
        if not cont:
            raise HTTPException(403, "Bu konteyner size ait degil")

    # Operasyon hizmet talepleri: 10 yeni kategori
    OPERASYON_KATEGORILERI = {
        "ic_bosaltma", "ic_dolum", "dolu_cikis", "muayene", "tam_tespit",
        "aktarma_kapali_depo", "ilaclama", "yikama", "tamir", "numune_alma",
        "stuffing", "stripping",
    }

    # ============ Sprint 16 — Musteri tipine gore zorunlu alanlar ============

    # ACENTE: BL no + yuk + paketleme + kap + tonaj + konteyner adet/tipi zorunlu
    if cust_tip == "acente" and payload.kategori in OPERASYON_KATEGORILERI:
        eksik = []
        if not payload.bl_no:
            eksik.append("BL numarasi")
        if not payload.yuk_cinsi:
            eksik.append("yuk cinsi")
        if not payload.paketleme_tipi:
            eksik.append("paketleme tipi")
        if not payload.kap_adet or payload.kap_adet <= 0:
            eksik.append("kap adet")
        if not payload.tonaj_kg or payload.tonaj_kg <= 0:
            eksik.append("tonaj (kg)")
        # Sprint 16 ek: konteyner detayi
        if not payload.konteyner_adet or payload.konteyner_adet <= 0:
            eksik.append("konteyner adedi")
        if not payload.konteyner_tipi:
            eksik.append("konteyner tipi (20/40/45)")
        # ISO kod opsiyonel — onerilir ama zorunlu degil
        if eksik:
            raise HTTPException(
                400,
                f"Acente talebi icin zorunlu alanlar: {', '.join(eksik)}",
            )

    # GEMI YANASMA: ya vessel_call_id (mevcut sefer) ya manuel_gemi_adi
    # (yeni gemi, sefer kaydi yok) zorunlu
    if payload.kategori == "gemi_yanasma":
        if not payload.vessel_call_id and not (payload.manuel_gemi_adi or "").strip():
            raise HTTPException(
                400,
                "Gemi yanasma talebi icin Sefer secimi VEYA Manuel gemi adi zorunlu.",
            )

    # 3. SAHIS: BL no VEYA secili konteyner ZORUNLU (en az biri)
    if cust_tip == "3_sahis" and payload.kategori in OPERASYON_KATEGORILERI:
        has_secili = bool(payload.secili_konteynerler)
        has_bl = bool(payload.bl_no)
        has_konteyner = bool(payload.konteyner_no or payload.container_id)
        if not (has_secili or has_bl or has_konteyner):
            raise HTTPException(
                400,
                "3.sahis talebi icin BL numarasi VEYA secili konteyner(ler) zorunlu",
            )

    # 1. SAHIS: konteyner_no veya bl_no'dan en az biri (eski kural)
    if (
        cust_tip == "1_sahis"
        and payload.kategori in OPERASYON_KATEGORILERI
        and not payload.konteyner_no
        and not payload.bl_no
        and not payload.container_id
    ):
        raise HTTPException(
            400,
            "Konteyner numarasi VEYA BL numarasi zorunlu",
        )

    # 3. sahis tarih kurali
    now = now_utc()
    planlanan = None
    if payload.planlanan_tarih:
        try:
            # YYYY-MM-DD veya tam ISO formati kabul
            if "T" in payload.planlanan_tarih:
                planlanan = datetime.fromisoformat(payload.planlanan_tarih)
            else:
                planlanan = datetime.fromisoformat(payload.planlanan_tarih + "T00:00:00")
        except ValueError:
            raise HTTPException(400, "Gecersiz planlanan_tarih formati (YYYY-MM-DD)")

    odeme_durumu = "onaylandi"
    if cust_tip == "3_sahis":
        # Yeni kural: 'talep yapildigi gun sonuna kadar (23:59) odeme'.
        # Ertesi gun programa girer. Operator '/api/service-requests/
        # {id}/odeme-onay' ile durumu 'onaylandi' yapinca talep aktif.
        odeme_durumu = "beklemede"
        bugun = now.date()
        min_tarih = bugun + timedelta(days=1)  # Her zaman yarin (en erken)
        kural_msg = (
            "3. sahis talebi en erken yarin icin acilabilir. "
            "Bugun 23:59'a kadar odeme yapilmazsa talep iptal edilir."
        )
        if not planlanan:
            planlanan = datetime.combine(min_tarih, time())
        elif planlanan.date() < min_tarih:
            raise HTTPException(400, kural_msg)

    # Talep no uret: TLP-YYYYMMDD-XXX
    today = now_utc()
    sayac = (
        db.query(ServiceRequest)
        .filter(func.date(ServiceRequest.talep_tarihi) == today.date())
        .count()
    ) + 1
    talep_no = f"TLP-{today.strftime('%Y%m%d')}-{sayac:03d}"

    # Sprint 16 — Master kayitlara yuk cinsi + paketleme tipi ekle (idempotent)
    yuk_cinsi_str = payload.yuk_cinsi.strip() if payload.yuk_cinsi else None
    paketleme_tipi_str = payload.paketleme_tipi.strip() if payload.paketleme_tipi else None

    if yuk_cinsi_str:
        try:
            from app.services.master_helpers import upsert_yuk_cinsi
            upsert_yuk_cinsi(db, yuk_cinsi_str, current_user)
        except Exception:
            pass  # Master tablosuna yazimi talep akisini engellemesin

    if paketleme_tipi_str:
        try:
            from app.services.master_helpers import upsert_paketleme_tipi
            upsert_paketleme_tipi(db, paketleme_tipi_str, current_user)
        except Exception:
            pass

    # 3.sahis icin hizmet hesabi snapshot
    hizmet_snapshot = None
    if cust_tip == "3_sahis" and payload.kategori in OPERASYON_KATEGORILERI:
        try:
            from app.services.hizmet_hesabi import hesapla_3sahis_hizmetler
            hizmet_snapshot = hesapla_3sahis_hizmetler(
                db,
                customer_id=cid,
                kategori=payload.kategori,
                secili_container_ids=payload.secili_konteynerler,
                bl_no=payload.bl_no,
                talep_tarihi=planlanan or now,
            )
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Hizmet hesabi: {e}")

    sr = ServiceRequest(
        talep_no=talep_no,
        kategori=payload.kategori,
        baslik=payload.baslik,
        aciklama=payload.aciklama,
        oncelik=payload.oncelik,
        durum="yeni",
        customer_id=cid,
        bl_no=payload.bl_no.strip() if payload.bl_no else None,
        planlanan_tarih=planlanan,
        odeme_durumu=odeme_durumu,
        iletisim_adi=cust.unvan if cust else None,
        iletisim_telefon=payload.iletisim_telefon,
        iletisim_eposta=current_user.eposta,
        container_id=payload.container_id,
        olusturan_kullanici=current_user.kullanici_adi,
        # Sprint 16 yeni alanlar
        yuk_cinsi=yuk_cinsi_str,
        paketleme_tipi=paketleme_tipi_str,
        kap_adet=payload.kap_adet,
        tonaj_kg=payload.tonaj_kg,
        konteyner_adet=payload.konteyner_adet,
        konteyner_tipi=payload.konteyner_tipi,
        iso_kod=payload.iso_kod.upper().strip() if payload.iso_kod else None,
        secili_konteynerler=payload.secili_konteynerler,
        hizmet_hesabi_snapshot=hizmet_snapshot,
        # Sprint 16 Faz III — Vardiya secimi
        vardiya=payload.vardiya,
        # Sprint 16 Faz V ek — Gemi operasyon talebi
        vessel_call_id=payload.vessel_call_id,
        operasyon_tipi=payload.operasyon_tipi,
        tahliye_adet=payload.tahliye_adet,
        yukleme_adet=payload.yukleme_adet,
        vinc_sayisi=payload.vinc_sayisi,
        ek_hizmetler=payload.ek_hizmetler,
        # Sprint 16 Faz V ek2 — Tarih araligi (posta talebi)
        tarih_basla=(
            datetime.fromisoformat(payload.tarih_basla.replace("Z", "+00:00"))
            if payload.tarih_basla else None
        ),
        tarih_bitis=(
            datetime.fromisoformat(payload.tarih_bitis.replace("Z", "+00:00"))
            if payload.tarih_bitis else None
        ),
        # Faz 22+ — Manuel gemi yanasma alanlari
        manuel_gemi_adi=payload.manuel_gemi_adi,
        manuel_imo=payload.manuel_imo,
        manuel_eta=(
            datetime.fromisoformat(payload.manuel_eta.replace("Z", "+00:00"))
            if payload.manuel_eta else None
        ),
        manuel_acente=payload.manuel_acente,
        manuel_sefer_no=payload.manuel_sefer_no,
    )
    db.add(sr)
    db.flush()  # sr.id atansin

    # 3.sahis icin payment_amount = hizmet hesabindan
    if hizmet_snapshot and hizmet_snapshot.get("genel_toplam_usd"):
        # USD -> TL (38.5 default kur)
        usd = hizmet_snapshot["genel_toplam_usd"]
        sr.payment_amount = round(usd * 38.5, 2)

    # Faz 11a — Stuffing/stripping kategorili talep odeme onayli ise otomatik CFS
    cfs_no = None
    if sr.odeme_durumu == "onaylandi":
        from app.services.cfs_auto import auto_create_cfs_for_request
        cfs = auto_create_cfs_for_request(db, sr, created_by_user=current_user)
        if cfs:
            cfs_no = cfs.talep_no

    # Faz 14c — Notification: talep alindi
    try:
        from app.services.notification import notify
        template = "request.received_paid" if cfs_no else "request.received"
        notify(
            db=db,
            template=template,
            context={
                "musteri_unvan": cust.unvan if cust else "Musteri",
                "talep_no": sr.talep_no,
                "kategori": sr.kategori,
                "baslik": sr.baslik,
                "cfs_no": cfs_no or "—",
                "planlanan_tarih": (
                    sr.planlanan_tarih.strftime("%d.%m.%Y") if sr.planlanan_tarih else "—"
                ),
            },
            email=current_user.eposta,
            phone=sr.iletisim_telefon,
        )
    except Exception as e:
        # Notification basarisiz olsa bile talep akisi devam etsin
        import logging
        logging.getLogger(__name__).warning(f"Talep notification hatasi: {e}")

    db.commit()
    db.refresh(sr)
    return {
        "id": sr.id,
        "talep_no": sr.talep_no,
        "durum": sr.durum,
        "odeme_durumu": sr.odeme_durumu,
        "planlanan_tarih": sr.planlanan_tarih.isoformat() if sr.planlanan_tarih else None,
        "talep_tarihi": sr.talep_tarihi.isoformat(),
        "cfs_no": cfs_no,
        "uyari": (
            "Talep alindi. Odeme onayi sonrasi programa alinacak. "
            "Bir gun oncesi 17:00'a kadar odeme yapilmayan talepler iptal edilir."
            if odeme_durumu == "beklemede" else None
        ),
    }


# Customer tip bilgisi — UI form kurallarini ayarlamak icin
@router.get("/my-customer-info")
def my_customer_info(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Musteri tipi + sirket bilgisi — frontend talep formunu buna gore ayarlar."""
    cid = _resolve_customer_id(current_user, db)
    cust = db.query(Customer).filter(Customer.id == cid).first()
    if not cust:
        raise HTTPException(404, "Musteri bilgisi bulunamadi")
    return {
        "id": cust.id,
        "unvan": cust.unvan,
        "tip": cust.tip or "1_sahis",
        "vergi_no": cust.vergi_no,
    }


# =========================================================
# AIS Tracking — Acente Gemi Takip
# =========================================================


class TrackVesselCreate(BaseModel):
    imo: int = Field(..., ge=1000000, le=9999999, description="7 hane IMO")
    mmsi: Optional[int] = Field(
        None, ge=100000000, le=999999999,
        description="9 hane MMSI (aisstream.io filtresi icin onerilir)",
    )
    name: Optional[str] = Field(None, max_length=100)
    notify_perimeter: bool = True   # 50 NM yaklasma
    notify_near: bool = True        # 20 NM yakin
    notify_anchor: bool = True      # demir alaninda
    notify_berthing: bool = True    # yanasti
    notify_departure: bool = False  # cikti
    notes: Optional[str] = Field(None, max_length=500)


@router.post("/track-vessel", status_code=201)
def track_vessel(
    payload: TrackVesselCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """
    Acente / musteri yeni bir gemiyi takibe alir.
    IMO numarasi DB'de yoksa Vessel kaydi otomatik yaratilir.
    Mevcut subscription varsa update edilir (idempotent).
    """
    cid = _resolve_customer_id(current_user, db)

    # Vessel kaydini bul veya yarat
    vessel = db.query(Vessel).filter(Vessel.imo == payload.imo).first()
    if not vessel:
        vessel = Vessel(
            imo=payload.imo,
            mmsi=payload.mmsi,  # aisstream filtresi icin gerekli
            name=payload.name or f"IMO {payload.imo}",
        )
        db.add(vessel)
        db.flush()
    else:
        # Mevcut vessel — kullanici MMSI girdiyse ve eski kayitta yoksa, ekle
        if payload.mmsi and not vessel.mmsi:
            vessel.mmsi = payload.mmsi
        if payload.name and not vessel.name.startswith("IMO ") and vessel.name != payload.name:
            # ad guncelleme — sadece ilk yaratilanda 'IMO XXX' default'a karsi
            pass
        elif payload.name and vessel.name.startswith("IMO "):
            vessel.name = payload.name

    # Mevcut subscription var mi (ayni customer + vessel)?
    sub = (
        db.query(VesselSubscription)
        .filter(
            VesselSubscription.vessel_id == vessel.id,
            VesselSubscription.customer_id == cid,
        )
        .first()
    )
    if sub:
        # Update
        sub.notify_perimeter = payload.notify_perimeter
        sub.notify_near = payload.notify_near
        sub.notify_anchor = payload.notify_anchor
        sub.notify_berthing = payload.notify_berthing
        sub.notify_departure = payload.notify_departure
        sub.notes = payload.notes
        sub.is_active = True
        durum = "guncellendi"
    else:
        cust = db.query(Customer).filter(Customer.id == cid).first()
        sub = VesselSubscription(
            vessel_id=vessel.id,
            customer_id=cid,
            user_id=current_user.id,
            subscriber_name=cust.unvan if cust else current_user.kullanici_adi,
            subscriber_email=current_user.eposta or "",
            notify_perimeter=payload.notify_perimeter,
            notify_near=payload.notify_near,
            notify_anchor=payload.notify_anchor,
            notify_berthing=payload.notify_berthing,
            notify_departure=payload.notify_departure,
            notes=payload.notes,
            is_active=True,
        )
        db.add(sub)
        durum = "olusturuldu"

    db.commit()
    db.refresh(sub)
    return {
        "id": sub.id,
        "vessel_id": vessel.id,
        "imo": vessel.imo,
        "vessel_name": vessel.name,
        "durum": durum,
    }


@router.get("/my-tracked-vessels")
def my_tracked_vessels(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Acentenin / musterinin takip ettigi gemiler + son pozisyon + zone."""
    cid = _resolve_customer_id(current_user, db)

    subs = (
        db.query(VesselSubscription)
        .filter(
            VesselSubscription.customer_id == cid,
            VesselSubscription.is_active.is_(True),
        )
        .order_by(VesselSubscription.created_at.desc())
        .all()
    )

    out = []
    for sub in subs:
        v = sub.vessel
        # Son pozisyon
        last_pos = (
            db.query(VesselPosition)
            .filter(VesselPosition.vessel_id == v.id)
            .order_by(VesselPosition.timestamp.desc())
            .first()
        )
        out.append({
            "subscription_id": sub.id,
            "vessel_id": v.id,
            "imo": v.imo,
            "mmsi": v.mmsi,
            "name": v.name,
            "flag": v.flag,
            "tracked_since": sub.created_at.isoformat(),
            "is_active": sub.is_active,
            "last_position": ({
                "lat": last_pos.latitude,
                "lon": last_pos.longitude,
                "speed_knots": last_pos.speed_knots,
                "course_deg": last_pos.course_deg,
                "zone": last_pos.zone,
                "distance_to_port_nm": last_pos.distance_to_port_nm,
                "timestamp": last_pos.timestamp.isoformat(),
            } if last_pos else None),
            "notify_preferences": {
                "perimeter": sub.notify_perimeter,
                "near": sub.notify_near,
                "anchor": sub.notify_anchor,
                "berthing": sub.notify_berthing,
                "departure": sub.notify_departure,
            },
            "notes": sub.notes,
        })
    return out


@router.delete("/track-vessel/{subscription_id}", status_code=204)
def untrack_vessel(
    subscription_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """Takipten cikar (soft delete: is_active=False)."""
    cid = _resolve_customer_id(current_user, db)
    sub = (
        db.query(VesselSubscription)
        .filter(
            VesselSubscription.id == subscription_id,
            VesselSubscription.customer_id == cid,
        )
        .first()
    )
    if not sub:
        raise HTTPException(404, "Takip kaydi bulunamadi")
    sub.is_active = False
    db.commit()
    return None


@router.get("/my-vessel-events")
def my_vessel_events(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_musteri),
):
    """
    Acentenin takip ettigi gemilerin son zone transition event'leri.
    Email/in-app bildirim gectikten sonra event'ler bu listede gozukur
    (acente kendi 'bildirim gecmisi'ni gorur).
    """
    cid = _resolve_customer_id(current_user, db)

    # Acentenin takip ettigi vessel_id'ler
    vessel_ids = [
        s.vessel_id for s in db.query(VesselSubscription)
        .filter(VesselSubscription.customer_id == cid)
        .all()
    ]
    if not vessel_ids:
        return []

    events = (
        db.query(VesselEvent, Vessel)
        .join(Vessel, VesselEvent.vessel_id == Vessel.id)
        .filter(VesselEvent.vessel_id.in_(vessel_ids))
        .order_by(VesselEvent.timestamp.desc())
        .limit(limit)
        .all()
    )

    zone_label_map = {
        "far": "Limana yaklaşıyor (50 NM)",
        "approaching": "Yakın bölgede (20 NM)",
        "anchor": "Demir alanında",
        "berthed": "Rıhtıma yanaştı",
        "departed": "Limandan ayrıldı",
    }

    return [
        {
            "id": e.id,
            "vessel_id": v.id,
            "imo": v.imo,
            "vessel_name": v.name,
            "event_type": e.event_type,
            "zone_from": e.zone_from,
            "zone_to": e.zone_to,
            "zone_label": zone_label_map.get(e.zone_to, e.zone_to),
            "distance_nm": e.distance_nm,
            "lat": e.latitude,
            "lon": e.longitude,
            "timestamp": e.timestamp.isoformat(),
            "notified": e.notifications_sent,
        }
        for e, v in events
    ]
