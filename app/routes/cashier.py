"""
Quayt - Cashier (Vezne) API Routes
Tahsilat ve kasa yonetimi.

Veznedar yetkileri:
  - Hesap goruntuleme (ref_no veya barcode ile)
  - Tahsilat yapma
  - Kasa raporu
  
Veznedar YAPAMAZ:
  - Hesap duzenleme
  - Kalem silme
  - Hesap iptal (admin yetkisi)
  - Iade (admin yetkisi)
"""

from datetime import datetime, date as date_type
from app.utils.dt import now_utc
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth import require_veznedar, require_admin
from app.events import record_event
from app.models import Calculation, CalculationItem, Payment, User, Customer

router = APIRouter(prefix="/api/cashier", tags=["cashier"])


# ============================================================
# Schemas
# ============================================================


class LookupResponse(BaseModel):
    """Hesap bilgisi - veznede gosterim icin."""
    id: int
    ref_no: str
    durum: str
    musteri_unvan: Optional[str] = None
    gemi_adi: Optional[str] = None
    ara_toplam_usd: float
    kdv_usd: float
    genel_toplam_usd: float
    kur_usd_tl: float
    kur_eur_usd: float
    odenen_tutar_usd: float = 0.0
    bakiye_usd: float = 0.0
    kalem_sayisi: int = 0


class CollectRequest(BaseModel):
    """Tahsilat istegi."""
    calculation_id: int
    odeme_birimi: str = Field(..., pattern="^(USD|TL|EUR)$")
    odeme_tipi: str = Field(..., pattern="^(nakit|cek|eft|havale|kredi_karti)$")
    odenen_tutar: float = Field(..., gt=0)

    cek_no: Optional[str] = None
    cek_banka: Optional[str] = None
    cek_vade_tarihi: Optional[date_type] = None
    havale_referans: Optional[str] = None
    havale_banka: Optional[str] = None
    aciklama: Optional[str] = None


# ============================================================
# Endpoints
# ============================================================


@router.get("/lookup")
def lookup_calculation(
    ref: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_veznedar),
):
    """
    Ref no ile hesap bilgilerini getir.
    Kesinlesmis veya tahsil edilmis hesaplar gosterilir.
    """
    calc = db.query(Calculation).filter(Calculation.ref_no == ref).first()
    if not calc:
        raise HTTPException(404, f"Hesap bulunamadi: {ref}")

    if calc.durum == "taslak":
        raise HTTPException(
            400,
            "Bu hesap henuz kesinlesmedi. Once 'Hesabi Kesinlestir' butonuna basin."
        )

    # Toplam odenen
    odenen = sum(
        p.tutar_usd for p in calc.payments if p.durum == "tahsil_edildi"
    )
    bakiye = float(calc.genel_toplam_usd or 0) - odenen

    # Customer bilgisi
    musteri_unvan = None
    if calc.customer_id:
        musteri = db.query(Customer).filter(Customer.id == calc.customer_id).first()
        if musteri:
            musteri_unvan = musteri.unvan

    return LookupResponse(
        id=calc.id,
        ref_no=calc.ref_no,
        durum=calc.durum,
        musteri_unvan=musteri_unvan,
        gemi_adi=getattr(calc, "gemi_adi", None),
        ara_toplam_usd=float(calc.toplam_usd or 0),
        kdv_usd=float(calc.kdv_usd or 0),
        genel_toplam_usd=float(calc.genel_toplam_usd or 0),
        kur_usd_tl=float(calc.kur_usd_tl or 38.5),
        kur_eur_usd=float(getattr(calc, "kur_eur_usd", 1.08) or 1.08),
        odenen_tutar_usd=odenen,
        bakiye_usd=bakiye,
        kalem_sayisi=len(calc.items),
    )


@router.post("/collect", status_code=201)
def collect_payment(
    data: CollectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_veznedar),
):
    """
    Tahsilat yap. Payment kaydi olusturur.
    Bakiye 0 olunca hesap durumu 'tahsil_edildi' olur.
    """
    calc = db.query(Calculation).filter(Calculation.id == data.calculation_id).first()
    if not calc:
        raise HTTPException(404, "Hesap bulunamadi")

    if calc.durum == "taslak":
        raise HTTPException(400, "Hesap kesinlesmedi")
    if calc.durum == "iptal":
        raise HTTPException(400, "Hesap iptal edilmis")

    # USD karsiligi hesapla
    kur_tl = float(calc.kur_usd_tl or 38.5)
    kur_eur_usd = float(getattr(calc, "kur_eur_usd", 1.08) or 1.08)

    if data.odeme_birimi == "USD":
        tutar_usd = data.odenen_tutar
        tutar_tl = data.odenen_tutar * kur_tl
        tutar_eur = data.odenen_tutar / kur_eur_usd
    elif data.odeme_birimi == "TL":
        tutar_tl = data.odenen_tutar
        tutar_usd = data.odenen_tutar / kur_tl
        tutar_eur = tutar_usd / kur_eur_usd
    else:  # EUR
        tutar_eur = data.odenen_tutar
        tutar_usd = data.odenen_tutar * kur_eur_usd
        tutar_tl = tutar_usd * kur_tl

    # Cek/Havale validasyonu
    if data.odeme_tipi == "cek" and not data.cek_no:
        raise HTTPException(400, "Cek no gerekli")
    if data.odeme_tipi in ("eft", "havale") and not data.havale_referans:
        raise HTTPException(400, "Referans no gerekli")

    payment = Payment(
        calculation_id=calc.id,
        tutar_usd=round(tutar_usd, 2),
        tutar_tl=round(tutar_tl, 2),
        tutar_eur=round(tutar_eur, 2),
        odeme_birimi=data.odeme_birimi,
        odeme_tipi=data.odeme_tipi,
        odenen_tutar=data.odenen_tutar,
        cek_no=data.cek_no,
        cek_banka=data.cek_banka,
        cek_vade_tarihi=(
            datetime.combine(data.cek_vade_tarihi, datetime.min.time())
            if data.cek_vade_tarihi else None
        ),
        havale_referans=data.havale_referans,
        havale_banka=data.havale_banka,
        kur_usd_tl=kur_tl,
        kur_eur_usd=kur_eur_usd,
        veznedar_kullanici=current_user.kullanici_adi,
        durum="tahsil_edildi",
        aciklama=data.aciklama,
    )
    db.add(payment)
    db.flush()
    db.refresh(calc)

    # Yeni bakiye hesapla — flush sonrasi calc.payments yeni kaydi da iceriyor
    toplam_odenen = sum(
        p.tutar_usd for p in calc.payments if p.durum == "tahsil_edildi"
    )

    yeni_bakiye = float(calc.genel_toplam_usd or 0) - toplam_odenen

    # Bakiye 0'a yakinsa (1 dolar tolerans), durum guncelle
    if yeni_bakiye <= 0.01:
        calc.durum = "tahsil_edildi"

    record_event(
        db,
        tip="vezne.payment_collected",
        mesaj=f"{calc.ref_no}: ${payment.tutar_usd:.2f} {payment.odeme_tipi} tahsil",
        entity_tipi="calculation", entity_id=calc.id,
        kullanici=current_user.kullanici_adi, seviye="success",
        detaylar={"ref_no": calc.ref_no, "tutar_usd": payment.tutar_usd,
                  "odeme_tipi": payment.odeme_tipi, "yeni_bakiye": round(yeni_bakiye, 2)},
    )
    db.commit()
    db.refresh(payment)

    return {
        "payment_id": payment.id,
        "tutar_usd": payment.tutar_usd,
        "tutar_tl": payment.tutar_tl,
        "yeni_bakiye_usd": round(yeni_bakiye, 2),
        "hesap_durum": calc.durum,
        "tahsilat_tarihi": payment.tahsilat_tarihi.isoformat(),
    }


@router.get("/payments")
def list_payments(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_veznedar),
):
    """Son tahsilatlari listele."""
    payments = (
        db.query(Payment)
        .order_by(Payment.tahsilat_tarihi.desc())
        .limit(limit)
        .all()
    )
    result = []
    for p in payments:
        calc = db.query(Calculation).filter(Calculation.id == p.calculation_id).first()
        result.append({
            "id": p.id,
            "ref_no": calc.ref_no if calc else "?",
            "tutar_usd": p.tutar_usd,
            "tutar_tl": p.tutar_tl,
            "odeme_birimi": p.odeme_birimi,
            "odeme_tipi": p.odeme_tipi,
            "veznedar": p.veznedar_kullanici,
            "tahsilat_tarihi": p.tahsilat_tarihi.isoformat(),
            "durum": p.durum,
        })
    return result


@router.post("/finalize/{calculation_id}")
def finalize_calculation(
    calculation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_veznedar),
):
    """
    Hesabi kesinlestir (taslak -> kesinlesmis).
    Kesinlesmis hesap artik vezne tarafindan tahsil edilebilir.
    """
    calc = db.query(Calculation).filter(Calculation.id == calculation_id).first()
    if not calc:
        raise HTTPException(404, "Hesap bulunamadi")

    if calc.durum != "taslak":
        raise HTTPException(400, f"Hesap zaten '{calc.durum}' durumda")

    if not calc.items or len(calc.items) == 0:
        raise HTTPException(400, "Hesap bos, kalem ekleyin")

    if not calc.genel_toplam_usd or calc.genel_toplam_usd <= 0:
        raise HTTPException(400, "Hesap toplami sifir veya negatif")

    calc.durum = "kesinlesmis"
    db.commit()

    return {
        "id": calc.id,
        "ref_no": calc.ref_no,
        "durum": calc.durum,
        "genel_toplam_usd": float(calc.genel_toplam_usd or 0),
    }


# ============================================================
# Refund (Iade) — admin only
# ============================================================


class RefundRequest(BaseModel):
    iade_sebebi: str = Field(..., min_length=3, max_length=500)


@router.post("/payments/{payment_id}/refund")
def refund_payment(
    payment_id: int,
    data: RefundRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Tahsilati iade et — sadece admin yetkisi.
    Payment durumu 'iade_edildi' olur; iade_sebebi/iade_yapan/iade_tarihi
    kaydedilir. Ilgili hesap tamamen iade edilirse 'tahsil_edildi' durumundan
    'kesinlesmis' durumuna geri doner (vezne yeniden tahsil edebilir).
    """
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(404, "Tahsilat bulunamadi")

    if payment.durum == "iade_edildi":
        tarih_str = payment.iade_tarihi.date().isoformat() if payment.iade_tarihi else "?"
        raise HTTPException(400, f"Bu tahsilat zaten iade edilmis ({tarih_str})")

    payment.durum = "iade_edildi"
    payment.iade_sebebi = data.iade_sebebi
    payment.iade_yapan = current_user.kullanici_adi
    payment.iade_tarihi = now_utc()

    # Hesap durumu yeniden hesapla
    calc = db.query(Calculation).filter(Calculation.id == payment.calculation_id).first()
    if calc and calc.durum == "tahsil_edildi":
        toplam_aktif = sum(
            p.tutar_usd for p in calc.payments if p.durum == "tahsil_edildi"
        )
        if toplam_aktif < float(calc.genel_toplam_usd or 0) - 0.01:
            calc.durum = "kesinlesmis"

    record_event(
        db,
        tip="vezne.payment_refunded",
        mesaj=f"{calc.ref_no if calc else '?'}: ${payment.tutar_usd:.2f} iade edildi",
        entity_tipi="payment", entity_id=payment.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
        detaylar={"sebep": data.iade_sebebi, "tutar_usd": payment.tutar_usd},
    )
    db.commit()
    db.refresh(payment)

    return {
        "payment_id": payment.id,
        "durum": payment.durum,
        "iade_yapan": payment.iade_yapan,
        "iade_tarihi": payment.iade_tarihi.isoformat(),
        "iade_sebebi": payment.iade_sebebi,
        "hesap_id": calc.id if calc else None,
        "hesap_durum": calc.durum if calc else None,
    }


# ============================================================
# Cash report (Kasa Raporu) — gunluk veznedar ozeti
# ============================================================


@router.get("/cash-report")
def cash_report(
    tarih: Optional[date_type] = None,
    veznedar: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_veznedar),
):
    """
    Belirli bir tarih (default bugun) icin veznedar kasa raporu.
    - Veznedar rolu: yalnizca kendi raporunu goruntuleyebilir
    - Admin: 'veznedar' parametresiyle istenen kullanicinin raporu
            (parametre verilmezse tum veznedarlar gelir)
    """
    if tarih is None:
        tarih = date_type.today()

    # Veznedar kendi adina kilitlenir
    if current_user.rol != "admin":
        veznedar = current_user.kullanici_adi

    q = db.query(Payment).filter(func.date(Payment.tahsilat_tarihi) == tarih)
    if veznedar:
        q = q.filter(Payment.veznedar_kullanici == veznedar)

    payments = q.order_by(Payment.tahsilat_tarihi).all()

    aktif = [p for p in payments if p.durum == "tahsil_edildi"]
    iade = [p for p in payments if p.durum == "iade_edildi"]

    # (para_birimi, odeme_tipi) kirilimi
    by_key: dict[tuple[str, str], dict] = {}
    for p in aktif:
        key = (p.odeme_birimi, p.odeme_tipi)
        if key not in by_key:
            by_key[key] = {"adet": 0, "tutar_orijinal": 0.0, "tutar_usd": 0.0, "tutar_tl": 0.0}
        by_key[key]["adet"] += 1
        by_key[key]["tutar_orijinal"] += p.odenen_tutar
        by_key[key]["tutar_usd"] += p.tutar_usd
        by_key[key]["tutar_tl"] += p.tutar_tl

    ozet = []
    for (birim, tipi), v in sorted(by_key.items()):
        ozet.append({
            "para_birimi": birim,
            "odeme_tipi": tipi,
            "adet": v["adet"],
            "tutar_orijinal": round(v["tutar_orijinal"], 2),
            "tutar_usd": round(v["tutar_usd"], 2),
            "tutar_tl": round(v["tutar_tl"], 2),
        })

    hareketler = []
    for p in payments:
        ref_no = None
        if p.calculation:
            ref_no = p.calculation.ref_no
        hareketler.append({
            "id": p.id,
            "tahsilat_tarihi": p.tahsilat_tarihi.isoformat(),
            "calculation_id": p.calculation_id,
            "ref_no": ref_no,
            "veznedar": p.veznedar_kullanici,
            "odeme_birimi": p.odeme_birimi,
            "odeme_tipi": p.odeme_tipi,
            "odenen_tutar": p.odenen_tutar,
            "tutar_usd": p.tutar_usd,
            "tutar_tl": p.tutar_tl,
            "durum": p.durum,
            "iade_tarihi": p.iade_tarihi.isoformat() if p.iade_tarihi else None,
            "iade_yapan": p.iade_yapan,
            "iade_sebebi": p.iade_sebebi,
        })

    return {
        "tarih": tarih.isoformat(),
        "veznedar": veznedar,
        "tahsilat_adet": len(aktif),
        "iade_adet": len(iade),
        "toplam_usd": round(sum(p.tutar_usd for p in aktif), 2),
        "toplam_tl": round(sum(p.tutar_tl for p in aktif), 2),
        "iade_toplam_usd": round(sum(p.tutar_usd for p in iade), 2),
        "iade_toplam_tl": round(sum(p.tutar_tl for p in iade), 2),
        "ozet": ozet,
        "hareketler": hareketler,
    }


# ============================================================
# Faz 13d — Bekleyen 3. sahis talepleri (vezne icin)
# ============================================================

@router.get("/pending-3sahis")
def pending_3sahis_requests(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_veznedar),
):
    """Vezne dashboard — odeme bekleyen 3. sahis talepleri.

    Veznedar bu listeyi gorur, musteri parayi getirince /odeme-onay ile
    onaylar -> CFS otomatik acilir, operasyon basliyor.
    """
    from app.models import ServiceRequest

    # Bekleyen 3.sahis talepleri (musteri tipi acente degil + odeme beklemede)
    rows = (
        db.query(ServiceRequest, Customer)
        .outerjoin(Customer, Customer.id == ServiceRequest.customer_id)
        .filter(ServiceRequest.odeme_durumu == "beklemede")
        .filter(ServiceRequest.durum != "iptal")
        .order_by(ServiceRequest.talep_tarihi.desc())
        .limit(200)
        .all()
    )

    out = []
    for sr, cust in rows:
        cust_tip = (cust.tip if cust else "1_sahis") or "1_sahis"
        # Sadece 3. sahis ve 1. sahis (acente'nin odemesi farkli akista)
        if cust_tip == "acente":
            continue
        out.append({
            "id": sr.id,
            "talep_no": sr.talep_no,
            "kategori": sr.kategori,
            "baslik": sr.baslik,
            "musteri_id": sr.customer_id,
            "musteri_unvan": cust.unvan if cust else "—",
            "musteri_tip": cust_tip,
            "iletisim_telefon": sr.iletisim_telefon,
            "iletisim_eposta": sr.iletisim_eposta,
            "planlanan_tarih": sr.planlanan_tarih.isoformat() if sr.planlanan_tarih else None,
            "talep_tarihi": sr.talep_tarihi.isoformat(),
            "konteyner_no": None,  # SR'da yok, talep formundan geliyor
            "bl_no": sr.bl_no,
            "aciklama": sr.aciklama,
        })
    return {
        "toplam": len(out),
        "items": out,
    }