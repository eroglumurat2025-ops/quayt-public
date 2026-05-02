"""
Quayt — e-Fatura API Routes (Faz 14a)

Endpoints:
  GET  /api/invoices/{id}/efatura/xml          UBL-TR XML preview
  POST /api/invoices/{id}/efatura/gonder       Provider'a gonder
  GET  /api/invoices/{id}/efatura/durum        GIB'den durum sorgula
  POST /api/invoices/{id}/efatura/iptal        Iptal et (sinirli)
  POST /api/efatura/webhook                    Provider callback (status update)
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import require_admin
from app.models import Invoice, InvoiceItem, Customer, User
from app.services.efatura import get_provider, EFaturaStatus
from app.services.efatura.base import EFaturaTip
from app.services.efatura.ubl_xml import generate_ubl_xml
from app.events import record_event


router = APIRouter(tags=["efatura"])


# ---- Schemas ----

class EFaturaGonderRequest(BaseModel):
    fatura_tip: Optional[str] = Field(
        None,
        pattern="^(efatura|earsiv|auto)$",
        description="auto: alici VKN'sine gore otomatik secim",
    )


class EFaturaIptalRequest(BaseModel):
    sebep: str = Field(..., min_length=3, max_length=500)


class WebhookPayload(BaseModel):
    """Provider callback — fatura durumu degisikligi bildirimi."""
    gib_uuid: str
    fatura_no: Optional[str] = None
    status: str  # 'kabul' | 'red' | 'iptal' | 'itiraz'
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    provider: Optional[str] = None


# ---- Helpers ----

def _load_invoice_with_items(db: Session, invoice_id: int) -> tuple[Invoice, list[InvoiceItem]]:
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Fatura bulunamadi")
    items = list(inv.items)
    if not items:
        raise HTTPException(400, "Faturada kalem yok — e-Fatura gonderilemez")
    return inv, items


def _resolve_fatura_tip(
    payload_tip: Optional[str], invoice: Invoice, customer: Optional[Customer],
    provider,
) -> EFaturaTip:
    """e-Fatura mi e-Arsiv mi? Kurallar:

    1. Payload'da explicit secim varsa onu kullan
    2. Auto: alici VKN'sine gore provider'a sor (mukellef mi?)
    3. 5K TL ustu B2B + alici e-fatura mukellefi -> EFATURA
    4. Aksi -> EARSIV
    """
    if payload_tip == "efatura":
        return EFaturaTip.EFATURA
    if payload_tip == "earsiv":
        return EFaturaTip.EARSIV

    # auto
    vkn = invoice.musteri_vergi_no or (customer.vergi_no if customer else "")
    if not vkn:
        return EFaturaTip.EARSIV

    if provider.is_alici_e_fatura_mukellefi(vkn):
        # Alici e-fatura mukellefi -> e-fatura
        return EFaturaTip.EFATURA
    return EFaturaTip.EARSIV


# ---- Endpoints ----

@router.get("/api/invoices/{invoice_id}/efatura/xml")
def get_efatura_xml(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """UBL-TR XML preview — gonderim oncesi gozden gecirme."""
    inv, items = _load_invoice_with_items(db, invoice_id)
    customer = db.query(Customer).filter(Customer.id == inv.musteri_id).first() \
        if inv.musteri_id else None

    xml = generate_ubl_xml(inv, items, customer)
    return Response(
        content=xml,
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": f"inline; filename=efatura_{inv.fatura_no}.xml"},
    )


@router.post("/api/invoices/{invoice_id}/efatura/gonder")
def gonder_efatura(
    invoice_id: int,
    payload: EFaturaGonderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Faturayi e-Fatura provider'a gonder."""
    inv, items = _load_invoice_with_items(db, invoice_id)

    if inv.durum != "kesinlesmis":
        raise HTTPException(400, f"Sadece 'kesinlesmis' fatura gonderilir (mevcut: {inv.durum})")

    if inv.erp_durum == "fatura_kesildi":
        raise HTTPException(400, f"Fatura zaten gonderilmis (UUID: {inv.erp_fatura_no})")

    customer = db.query(Customer).filter(Customer.id == inv.musteri_id).first() \
        if inv.musteri_id else None

    provider = get_provider()
    fatura_tip = _resolve_fatura_tip(payload.fatura_tip, inv, customer, provider)

    # XML uret
    profile = "TICARIFATURA" if fatura_tip == EFaturaTip.EFATURA else "TEMELFATURA"
    xml = generate_ubl_xml(inv, items, customer, profile=profile)

    # Provider'a gonder
    alici_vkn = inv.musteri_vergi_no or (customer.vergi_no if customer else "0000000000")
    alici_unvan = inv.musteri_unvan or (customer.unvan if customer else "—")

    result = provider.send(
        ubl_xml=xml,
        fatura_tip=fatura_tip,
        fatura_no=inv.fatura_no,
        alici_vkn_tckn=alici_vkn,
        alici_unvan=alici_unvan,
        toplam_tl=float(inv.genel_toplam_tl or 0),
    )

    # Invoice'a yaz
    inv.erp_durum = (
        "fatura_kesildi" if result.success and result.status == EFaturaStatus.KABUL
        else "gonderildi" if result.success
        else "reddedildi"
    )
    inv.erp_fatura_no = result.gib_uuid
    inv.erp_gonderim_tarihi = result.sent_at or datetime.utcnow()
    inv.erp_referans = result.provider
    inv.erp_yanit = (
        f"{result.status.value}"
        + (f" - {result.error_code}: {result.error_message}" if result.error_code else "")
    )
    db.commit()

    record_event(
        db, tip="efatura.sent",
        mesaj=(
            f"e-Fatura {inv.fatura_no} -> {result.provider}: "
            f"{result.status.value}"
            + (f" (UUID: {result.gib_uuid[:8]}...)" if result.gib_uuid else "")
        ),
        entity_tipi="invoice", entity_id=inv.id,
        kullanici=current_user.kullanici_adi,
        seviye="success" if result.success else "warning",
        detaylar={
            "fatura_no": inv.fatura_no,
            "provider": result.provider,
            "fatura_tip": fatura_tip.value,
            "status": result.status.value,
            "gib_uuid": result.gib_uuid,
        },
    )
    db.commit()

    return {
        "success": result.success,
        "fatura_no": inv.fatura_no,
        "fatura_tip": fatura_tip.value,
        "status": result.status.value,
        "gib_uuid": result.gib_uuid,
        "provider": result.provider,
        "error_code": result.error_code,
        "error_message": result.error_message,
        "erp_durum": inv.erp_durum,
    }


@router.get("/api/invoices/{invoice_id}/efatura/durum")
def durum_sorgula(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """GIB tarafindan fatura durumunu sorgula."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Fatura bulunamadi")
    if not inv.erp_fatura_no:
        raise HTTPException(400, "Fatura henuz gonderilmemis")

    provider = get_provider()
    result = provider.check_status(inv.erp_fatura_no)

    if result.success and result.status:
        # Status guncellestir
        if result.status == EFaturaStatus.KABUL:
            inv.erp_durum = "fatura_kesildi"
        elif result.status == EFaturaStatus.RED:
            inv.erp_durum = "reddedildi"
        elif result.status == EFaturaStatus.IPTAL:
            inv.erp_durum = "iptal"
        inv.erp_yanit = f"Sorgu: {result.status.value}"
        db.commit()

    return {
        "fatura_no": inv.fatura_no,
        "gib_uuid": inv.erp_fatura_no,
        "status": result.status.value if result.status else None,
        "erp_durum": inv.erp_durum,
        "provider": result.provider,
    }


@router.post("/api/invoices/{invoice_id}/efatura/iptal")
def iptal_efatura(
    invoice_id: int,
    payload: EFaturaIptalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Faturayi GIB'den iptal et (sinirli sure ve durumda)."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Fatura bulunamadi")
    if not inv.erp_fatura_no:
        raise HTTPException(400, "Fatura henuz gonderilmemis")
    if inv.durum == "iptal":
        raise HTTPException(400, "Fatura zaten iptal")

    provider = get_provider()
    result = provider.cancel(inv.erp_fatura_no, payload.sebep)

    if result.success:
        inv.durum = "iptal"
        inv.iptal_tarihi = datetime.utcnow()
        inv.iptal_sebebi = payload.sebep
        inv.iptal_yapan = current_user.kullanici_adi
        inv.erp_durum = "iptal"
        db.commit()

        record_event(
            db, tip="efatura.cancelled",
            mesaj=f"e-Fatura {inv.fatura_no} iptal edildi: {payload.sebep}",
            entity_tipi="invoice", entity_id=inv.id,
            kullanici=current_user.kullanici_adi, seviye="warning",
        )
        db.commit()

    return {
        "success": result.success,
        "fatura_no": inv.fatura_no,
        "status": result.status.value if result.status else None,
        "error_message": result.error_message,
    }


@router.post("/api/efatura/webhook")
def efatura_webhook(
    payload: WebhookPayload,
    request: Request,
    db: Session = Depends(get_db),
):
    """Provider'dan callback — fatura durumu degisti.

    PUBLIC endpoint (auth yok) cunku provider bize istek atar.
    Guvenlik: provider IP whitelist + payload imza (provider'a gore)
    Production'da X-Provider-Signature header kontrol edilmeli.
    """
    # Fatura'yi bul
    inv = (
        db.query(Invoice)
        .filter(Invoice.erp_fatura_no == payload.gib_uuid)
        .first()
    )
    if not inv:
        # Bilinmeyen UUID — log at, 200 don (provider tekrar gondermesin)
        return {"received": True, "matched": False}

    # Status update
    status_map = {
        "kabul": ("fatura_kesildi", "success"),
        "red": ("reddedildi", "warning"),
        "iptal": ("iptal", "warning"),
        "itiraz": ("itiraz", "warning"),
    }
    erp_durum, seviye = status_map.get(payload.status.lower(), ("beklemede", "info"))
    inv.erp_durum = erp_durum
    inv.erp_yanit = (
        f"Webhook: {payload.status}"
        + (f" - {payload.error_message}" if payload.error_message else "")
    )
    if payload.status.lower() == "iptal":
        inv.durum = "iptal"
        inv.iptal_tarihi = datetime.utcnow()
        inv.iptal_sebebi = payload.error_message or "GIB iptal callback"
    db.commit()

    record_event(
        db, tip="efatura.webhook",
        mesaj=(
            f"e-Fatura {inv.fatura_no} provider webhook: {payload.status}"
        ),
        entity_tipi="invoice", entity_id=inv.id,
        kullanici="system",
        seviye=seviye,
        detaylar={
            "gib_uuid": payload.gib_uuid,
            "status": payload.status,
            "provider": payload.provider,
        },
    )
    db.commit()

    return {"received": True, "matched": True, "fatura_no": inv.fatura_no}
