"""
Quayt — Acente Toplu Faturalama (Faz 12c/d)

Bir gemi seferi kalktiginda (atd set), o sefer altindaki tum acente
taslak Calculation'lari toplanip TEK toplu fatura olarak kesilir.

Endpoints:
  GET  /api/vessel-calls/{id}/acente-tahakkuklar
       Sefer altindaki acente taslak tahakkuk listesi (toplam ozet)

  POST /api/vessel-calls/{id}/acente-toplu-fatura
       Tum taslaklari kesinlestirip TEK Invoice olustur (multi-Calculation)
       Onayli vermeden fatura kesilmez (kullanici onay verir)
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc, func

from app.database import get_db
from app.auth import require_admin
from app.models import (
    Calculation, CalculationItem, Customer, VesselCall, Vessel, User,
    Invoice, InvoiceItem,
)
from app.utils.dt import now_utc
from app.services.cfs_calculation import check_already_paid


router = APIRouter(tags=["acente-billing"])


# ---- Schemas ----

class AcenteToppluFaturaRequest(BaseModel):
    customer_id: int = Field(..., description="Acente customer_id")
    cift_odeme_filtrele: bool = Field(
        default=True,
        description="True: 3.sahis tarafindan odenmis kalemler dusulur",
    )
    onay: bool = Field(default=False, description="True olmadan fatura kesilmez")


# ---- Endpoints ----

@router.get("/api/vessel-calls/{call_id}/acente-tahakkuklar")
def list_acente_tahakkuklar(
    call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Sefer altindaki acente taslak tahakkuk listesi."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Sefer bulunamadi")

    # Sefer altindaki tum taslak Calculation'lari + acente customer'lari
    rows = (
        db.query(Calculation, Customer)
        .outerjoin(Customer, Customer.id == Calculation.customer_id)
        .filter(Calculation.vessel_call_id == call_id)
        .filter(Calculation.durum == "taslak")
        .order_by(Customer.unvan, desc(Calculation.created_at))
        .all()
    )

    # Acente bazli grupla
    by_customer: dict = {}
    for calc, cust in rows:
        # Sadece acente VEYA 1.sahis (3.sahis pesin odeme yapip kesinlesmis durumda olmali)
        cust_tip = (cust.tip if cust else "1_sahis") or "1_sahis"
        if cust_tip == "3_sahis":
            continue
        cid = calc.customer_id or 0
        bucket = by_customer.setdefault(cid, {
            "customer_id": cid,
            "unvan": cust.unvan if cust else "—",
            "tip": cust_tip,
            "tahakkuk_sayisi": 0,
            "toplam_usd": 0.0,
            "kdv_usd": 0.0,
            "genel_toplam_usd": 0.0,
            "tahakkuklar": [],
        })
        bucket["tahakkuk_sayisi"] += 1
        bucket["toplam_usd"] += float(calc.toplam_usd or 0)
        bucket["kdv_usd"] += float(calc.kdv_usd or 0)
        bucket["genel_toplam_usd"] += float(calc.genel_toplam_usd or 0)
        bucket["tahakkuklar"].append({
            "id": calc.id,
            "ref_no": calc.ref_no,
            "aciklama": calc.aciklama,
            "kalem_sayisi": len(calc.items),
            "toplam_usd": calc.toplam_usd,
            "genel_toplam_usd": calc.genel_toplam_usd,
            "created_at": calc.created_at.isoformat() if calc.created_at else None,
        })

    return {
        "vessel_call_id": call_id,
        "vessel_durum": call.durum,
        "atd": call.atd.isoformat() if call.atd else None,
        "kalktimi": call.atd is not None,
        "acenteler": list(by_customer.values()),
        "toplam_acente": len(by_customer),
        "genel_toplam_usd": sum(b["genel_toplam_usd"] for b in by_customer.values()),
    }


@router.post("/api/vessel-calls/{call_id}/acente-toplu-fatura", status_code=201)
def acente_toplu_fatura(
    call_id: int,
    payload: AcenteToppluFaturaRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Sefer altindaki acente taslak tahakkuklarini topla + TEK fatura kes.

    Cift odeme filtreli: 3.sahis tarafindan odenmis (CalculationItem.kapsam_aciklamasi
    ile match) kalemler atlanir, faturaya dahil edilmez.
    """
    if not payload.onay:
        raise HTTPException(400, "Onay gerekli (onay=true)")

    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Sefer bulunamadi")

    customer = db.query(Customer).filter(Customer.id == payload.customer_id).first()
    if not customer:
        raise HTTPException(404, "Acente bulunamadi")

    # Tum taslak Calculation'lari cek
    calcs = (
        db.query(Calculation)
        .filter(Calculation.vessel_call_id == call_id)
        .filter(Calculation.customer_id == payload.customer_id)
        .filter(Calculation.durum == "taslak")
        .all()
    )
    if not calcs:
        raise HTTPException(400, "Faturalanacak taslak tahakkuk yok")

    # Tum kalemleri topla, cift odemeyi filtrele
    invoice_items_data = []
    skipped_items = []
    sira = 1

    for calc in calcs:
        for item in calc.items:
            kont_no = None
            if item.ek_bilgi and isinstance(item.ek_bilgi, dict):
                kont_no = item.ek_bilgi.get("konteyner_no")
            if not kont_no and item.kapsam_aciklamasi:
                # "Konteyner: XXXXXX" gibi pattern'den cek
                import re
                m = re.search(r'Konteyner:\s*([A-Z]{3,4}\d{6,7})', item.kapsam_aciklamasi)
                if m:
                    kont_no = m.group(1)

            # Cift odeme kontrolu — sadece konteynerli kalemler icin
            if payload.cift_odeme_filtrele and kont_no:
                already = check_already_paid(
                    db, kont_no, item.hizmet_kodu,
                    exclude_calculation_id=calc.id,
                )
                if already:
                    skipped_items.append({
                        "calc_id": calc.id,
                        "item_id": item.id,
                        "konteyner_no": kont_no,
                        "hizmet_kodu": item.hizmet_kodu,
                        "sebep": f"Onceden odenmis (CalcItem#{already.id})",
                    })
                    continue

            invoice_items_data.append((sira, calc, item))
            sira += 1

    if not invoice_items_data:
        raise HTTPException(
            400,
            f"Tum kalemler cift odeme nedeniyle filtrelendi ({len(skipped_items)} skip)",
        )

    # Yeni Invoice olustur
    yil = datetime.utcnow().year
    last_inv = (
        db.query(Invoice)
        .filter(Invoice.fatura_no.like(f"FTR-{yil}-%"))
        .order_by(desc(Invoice.id))
        .first()
    )
    next_n = 1
    if last_inv:
        try:
            next_n = int(last_inv.fatura_no.rsplit("-", 1)[1]) + 1
        except Exception:
            next_n = (last_inv.id or 0) + 1
    fatura_no = f"FTR-{yil}-{next_n:04d}"

    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    gemi_adi = vessel.name if vessel else None

    # Calculation'in birinden header bilgisi al (hepsi ayni acente)
    main_calc = calcs[0]

    inv = Invoice(
        tenant_id=current_user.tenant_id,
        fatura_no=fatura_no,
        calculation_id=main_calc.id,  # ana hesap referansi (snapshot — diger calcs ek)
        tarih=now_utc(),
        musteri_id=customer.id,
        musteri_unvan=customer.unvan,
        musteri_vergi_no=customer.vergi_no,
        musteri_vergi_dairesi=customer.vergi_dairesi,
        musteri_adres=customer.adres,
        gemi_adi=gemi_adi,
        sefer_no=call.sefer_no,
        ref_no=", ".join(c.ref_no for c in calcs[:5]) + (
            f" + {len(calcs) - 5} fazla" if len(calcs) > 5 else ""
        ),
        kdv_pct=main_calc.kdv_pct or 20.0,
        kur_usd_tl=main_calc.kur_usd_tl or 38.5,
        kur_eur_usd=main_calc.kur_eur_usd or 1.08,
        durum="kesinlesmis",
        aciklama=(
            f"Sefer #{call_id} ({gemi_adi or '—'}) acente toplu fatura. "
            f"{len(calcs)} tahakkuk, {len(invoice_items_data)} kalem"
            + (f", {len(skipped_items)} cift odeme atlandi" if skipped_items else "")
        ),
        olusturan_kullanici=current_user.kullanici_adi,
    )
    db.add(inv)
    db.flush()

    # Items
    toplam_usd = 0.0
    for sira, calc, item in invoice_items_data:
        ii = InvoiceItem(
            invoice_id=inv.id,
            calculation_item_id=item.id,
            sira=sira,
            hizmet_kodu=item.hizmet_kodu,
            hizmet_adi=item.hizmet_adi,
            miktar=item.miktar,
            miktar_birim=item.miktar_birim or "adet",
            birim_fiyat=item.birim_fiyat or 0.0,
            tutar_usd=item.tutar_usd or 0.0,
            tutar_tl=item.tutar_tl or 0.0,
            aciklama=(item.aciklama or "") + f" [Tahakkuk: {calc.ref_no}]",
        )
        db.add(ii)
        toplam_usd += float(item.tutar_usd or 0)

    # Totals
    inv.ara_toplam_usd = round(toplam_usd, 2)
    inv.kdv_usd = round(toplam_usd * (inv.kdv_pct / 100.0), 2)
    inv.genel_toplam_usd = round(inv.ara_toplam_usd + inv.kdv_usd, 2)
    inv.genel_toplam_tl = round(inv.genel_toplam_usd * inv.kur_usd_tl, 2)

    # Tum Calculation'lari kesinlestir
    for calc in calcs:
        calc.durum = "kesinlesmis"

    db.commit()
    db.refresh(inv)

    # Faz 14c — Notification: acente toplu fatura
    try:
        from app.services.notification import notify
        notify(
            db=db,
            template="invoice.acente_toplu",
            context={
                "musteri_unvan": customer.unvan,
                "fatura_no": inv.fatura_no,
                "kalem_sayisi": len(invoice_items_data),
                "tutar_tl": f"{inv.genel_toplam_tl:.2f}",
                "gemi_adi": gemi_adi or "—",
                "sefer_no": call.sefer_no or "—",
                "pdf_url": f"https://tos.quayt.io/api/invoices/{inv.id}/pdf",
            },
            email=customer.eposta,
            phone=customer.telefon,
        )
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Acente toplu fatura notif: {e}")

    return {
        "invoice_id": inv.id,
        "fatura_no": inv.fatura_no,
        "musteri_unvan": inv.musteri_unvan,
        "kalem_sayisi": len(invoice_items_data),
        "skipped_count": len(skipped_items),
        "skipped_items": skipped_items,
        "ara_toplam_usd": inv.ara_toplam_usd,
        "kdv_usd": inv.kdv_usd,
        "genel_toplam_usd": inv.genel_toplam_usd,
        "genel_toplam_tl": inv.genel_toplam_tl,
        "calculations_finalized": [c.id for c in calcs],
    }
