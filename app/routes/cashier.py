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
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth import require_veznedar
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