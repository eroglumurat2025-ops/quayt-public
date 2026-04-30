"""
Quayt - Invoice (Fatura) API Routes
Hesaptan fatura cikarma, listele, detay, PDF/Excel export.
"""

from datetime import datetime, date as date_type
from app.utils.dt import now_utc
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field, ConfigDict

from app.database import get_db
from app.auth import get_current_user
from app.events import record_event
from app.models import (
    Calculation, CalculationItem,
    Customer, Invoice, InvoiceItem, User,
)


router = APIRouter(prefix="/api/invoices", tags=["invoices"])
calc_router = APIRouter(prefix="/api/calculations", tags=["invoices"])


# ============================================================
# Schemas
# ============================================================


class InvoiceCreateRequest(BaseModel):
    """
    Hesaptan fatura cikarma istegi.
    item_ids verilirse sadece o kalemler faturaya alinir (kismi/coklu fatura),
    verilmezse tum kalemler bir fatura olarak basilir.
    """
    item_ids: Optional[list[int]] = None
    aciklama: Optional[str] = None


class InvoiceItemResponse(BaseModel):
    id: int
    sira: int
    hizmet_kodu: str
    hizmet_adi: str
    miktar: float
    miktar_birim: str
    birim_fiyat: float
    tutar_usd: float
    tutar_tl: float
    aciklama: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class InvoiceResponse(BaseModel):
    id: int
    fatura_no: str
    calculation_id: int
    ref_no: Optional[str] = None
    tarih: datetime
    musteri_id: Optional[int] = None
    musteri_unvan: Optional[str] = None
    musteri_vergi_no: Optional[str] = None
    musteri_vergi_dairesi: Optional[str] = None
    musteri_adres: Optional[str] = None
    gemi_adi: Optional[str] = None
    sefer_no: Optional[str] = None
    kdv_pct: float
    kur_usd_tl: float
    kur_eur_usd: float
    ara_toplam_usd: float
    kdv_usd: float
    genel_toplam_usd: float
    genel_toplam_tl: float
    durum: str
    erp_durum: str = "beklemede"
    erp_fatura_no: Optional[str] = None
    erp_gonderim_tarihi: Optional[datetime] = None
    erp_referans: Optional[str] = None
    erp_yanit: Optional[str] = None
    # Acente onay akisi (yeni)
    acente_onay_durumu: str = "yok"
    acente_onay_tarihi: Optional[datetime] = None
    acente_red_sebebi: Optional[str] = None
    acente_onay_yapan: Optional[str] = None
    aciklama: Optional[str] = None
    olusturan_kullanici: Optional[str] = None
    created_at: datetime
    items: list[InvoiceItemResponse] = []

    model_config = ConfigDict(from_attributes=True)


class InvoiceSummary(BaseModel):
    id: int
    fatura_no: str
    calculation_id: int
    ref_no: Optional[str] = None
    musteri_unvan: Optional[str] = None
    tarih: datetime
    genel_toplam_usd: float
    genel_toplam_tl: float
    durum: str
    erp_durum: str = "beklemede"
    erp_fatura_no: Optional[str] = None
    erp_gonderim_tarihi: Optional[datetime] = None
    item_count: int


class MarkSentRequest(BaseModel):
    """ERP'ye gonderildigini manuel olarak isaretle (entegrasyon yapilana kadar)."""
    erp_fatura_no: Optional[str] = None
    erp_referans: Optional[str] = None
    not_: Optional[str] = Field(default=None, alias="not")

    model_config = {"populate_by_name": True}


# ============================================================
# Helpers
# ============================================================


def _next_invoice_no(db: Session) -> str:
    """Generate next invoice number FTR-YYYY-NNNN."""
    yil = now_utc().year
    prefix = f"FTR-{yil}-"
    last = (
        db.query(Invoice)
        .filter(Invoice.fatura_no.like(prefix + "%"))
        .order_by(Invoice.fatura_no.desc())
        .first()
    )
    n = 1
    if last:
        try:
            n = int(last.fatura_no.split("-")[-1]) + 1
        except (ValueError, IndexError):
            n = (
                db.query(Invoice)
                .filter(Invoice.fatura_no.like(prefix + "%"))
                .count()
                + 1
            )
    return f"{prefix}{n:04d}"


def _build_invoice_from_items(
    db: Session,
    calc: Calculation,
    items: list[CalculationItem],
    olusturan: str,
    aciklama: Optional[str] = None,
) -> Invoice:
    """Calc + secili itemlerden snapshot olarak Invoice kaydi olustur."""
    if not items:
        raise HTTPException(400, "Faturaya en az 1 kalem secilmeli")

    customer = (
        db.query(Customer).filter(Customer.id == calc.customer_id).first()
        if calc.customer_id else None
    )

    fatura_no = _next_invoice_no(db)
    kdv_pct = float(calc.kdv_pct or 0)
    kur_tl = float(calc.kur_usd_tl or 38.5)
    kur_eur = float(getattr(calc, "kur_eur_usd", 1.08) or 1.08)

    ara_toplam = round(sum(float(i.tutar_usd or 0) for i in items), 2)
    kdv = round(ara_toplam * kdv_pct / 100, 2)
    genel_usd = round(ara_toplam + kdv, 2)
    genel_tl = round(genel_usd * kur_tl, 2)

    invoice = Invoice(
        fatura_no=fatura_no,
        calculation_id=calc.id,
        tarih=now_utc(),
        musteri_id=customer.id if customer else None,
        musteri_unvan=customer.unvan if customer else None,
        musteri_vergi_no=customer.vergi_no if customer else None,
        musteri_vergi_dairesi=customer.vergi_dairesi if customer else None,
        musteri_adres=customer.adres if customer else None,
        gemi_adi=calc.gemi_adi,
        sefer_no=calc.sefer_no,
        ref_no=calc.ref_no,
        kdv_pct=kdv_pct,
        kur_usd_tl=kur_tl,
        kur_eur_usd=kur_eur,
        ara_toplam_usd=ara_toplam,
        kdv_usd=kdv,
        genel_toplam_usd=genel_usd,
        genel_toplam_tl=genel_tl,
        durum="kesinlesmis",
        aciklama=aciklama,
        olusturan_kullanici=olusturan,
    )
    db.add(invoice)
    db.flush()

    for idx, ci in enumerate(items, start=1):
        db.add(
            InvoiceItem(
                invoice_id=invoice.id,
                calculation_item_id=ci.id,
                sira=idx,
                hizmet_kodu=ci.hizmet_kodu,
                hizmet_adi=ci.hizmet_adi,
                miktar=float(ci.miktar or 0),
                miktar_birim=ci.miktar_birim or "adet",
                birim_fiyat=float(ci.birim_fiyat or 0),
                tutar_usd=float(ci.tutar_usd or 0),
                tutar_tl=float(ci.tutar_tl or 0),
                aciklama=ci.aciklama,
            )
        )

    db.flush()
    record_event(
        db,
        tip="invoice.created",
        mesaj=f"Tahakkuk {invoice.fatura_no} olustu — ${invoice.genel_toplam_usd:.2f}",
        entity_tipi="invoice", entity_id=invoice.id,
        kullanici=olusturan, seviye="success",
        detaylar={"fatura_no": invoice.fatura_no, "musteri": invoice.musteri_unvan,
                  "tutar_usd": invoice.genel_toplam_usd},
    )
    db.commit()
    db.refresh(invoice)
    return invoice


# ============================================================
# Create invoice from calculation
# ============================================================


@calc_router.post(
    "/{calc_id}/invoices",
    response_model=InvoiceResponse,
    status_code=201,
)
def create_invoice(
    calc_id: int,
    data: InvoiceCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Hesaptan fatura cikar.
    - item_ids verilmezse: hesabin TUM kalemleri tek fatura olarak basilir.
    - item_ids verilirse: sadece o kalemler faturaya alinir (parça/coklu).
    Hesap durumu 'kesinlesmis' veya 'tahsil_edildi' olmali.
    """
    calc = db.query(Calculation).filter(Calculation.id == calc_id).first()
    if not calc:
        raise HTTPException(404, "Hesap bulunamadi")

    if calc.durum == "taslak":
        raise HTTPException(400, "Once hesabi kesinlestirin")
    if calc.durum == "iptal":
        raise HTTPException(400, "Iptal edilmis hesaptan fatura cikarilmaz")

    if not calc.items:
        raise HTTPException(400, "Hesapta kalem yok")

    # Filter items
    if data.item_ids:
        items = [i for i in calc.items if i.id in set(data.item_ids)]
        if len(items) != len(set(data.item_ids)):
            raise HTTPException(
                400, "Verilen item_ids hesaba ait degil veya bulunamadi"
            )
    else:
        items = list(calc.items)

    invoice = _build_invoice_from_items(
        db, calc, items,
        olusturan=current_user.kullanici_adi,
        aciklama=data.aciklama,
    )

    return InvoiceResponse.model_validate(invoice)


# ============================================================
# List invoices
# ============================================================


@router.get("", response_model=list[InvoiceSummary])
def list_invoices(
    calculation_id: Optional[int] = None,
    customer_id: Optional[int] = None,
    durum: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Faturalari listele."""
    q = db.query(Invoice)
    if calculation_id:
        q = q.filter(Invoice.calculation_id == calculation_id)
    if customer_id:
        q = q.filter(Invoice.musteri_id == customer_id)
    if durum:
        q = q.filter(Invoice.durum == durum)

    invoices = q.order_by(Invoice.tarih.desc()).limit(limit).all()

    result = []
    for inv in invoices:
        result.append(InvoiceSummary(
            id=inv.id,
            fatura_no=inv.fatura_no,
            calculation_id=inv.calculation_id,
            ref_no=inv.ref_no,
            musteri_unvan=inv.musteri_unvan,
            tarih=inv.tarih,
            genel_toplam_usd=inv.genel_toplam_usd,
            genel_toplam_tl=inv.genel_toplam_tl,
            durum=inv.durum,
            erp_durum=inv.erp_durum or "beklemede",
            erp_fatura_no=inv.erp_fatura_no,
            erp_gonderim_tarihi=inv.erp_gonderim_tarihi,
            item_count=len(inv.items),
        ))
    return result


@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fatura detayi."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Fatura bulunamadi")
    return InvoiceResponse.model_validate(inv)


# ============================================================
# ERP integration — manual transitions (until integration is wired)
# ============================================================


@router.post("/{invoice_id}/mark-sent", response_model=InvoiceResponse)
def mark_invoice_sent(
    invoice_id: int,
    data: MarkSentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Tahakkuku ERP'ye gonderildi olarak isaretle (manuel).
    Otomatik ERP entegrasyonu yazilana kadar bu endpoint kullanilir.
    Tahakkuk durumu 'beklemede' -> 'gonderildi' olur; opsiyonel olarak
    ERP'den donen fatura no ve referans yazilabilir.
    """
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Tahakkuk bulunamadi")

    if inv.durum == "iptal":
        raise HTTPException(400, "Iptal edilmis tahakkuk gonderilemez")

    if inv.erp_durum not in ("beklemede", "reddedildi"):
        raise HTTPException(400, f"ERP durumu zaten '{inv.erp_durum}'")

    inv.erp_durum = "gonderildi"
    inv.erp_gonderim_tarihi = now_utc()
    if data.erp_fatura_no:
        inv.erp_fatura_no = data.erp_fatura_no
    if data.erp_referans:
        inv.erp_referans = data.erp_referans
    if data.not_:
        inv.erp_yanit = f"Manuel isaret ({current_user.kullanici_adi}): {data.not_}"
    else:
        inv.erp_yanit = f"Manuel olarak gonderildi olarak isaretlendi ({current_user.kullanici_adi})"

    record_event(
        db,
        tip="invoice.erp_sent",
        mesaj=f"Tahakkuk {inv.fatura_no} ERP'ye gonderildi",
        entity_tipi="invoice", entity_id=inv.id,
        kullanici=current_user.kullanici_adi, seviye="info",
        detaylar={"fatura_no": inv.fatura_no, "erp_fatura_no": inv.erp_fatura_no},
    )
    db.commit()
    db.refresh(inv)
    return InvoiceResponse.model_validate(inv)


# ============================================================
# Acente onay akisi (yeni)
# ============================================================


class AcenteRedRequest(BaseModel):
    sebep: str = Field(..., min_length=3, max_length=500)


@router.post("/{invoice_id}/acente-gonder", response_model=InvoiceResponse)
def send_to_agent_for_approval(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tarife birimi tahakkugu acente onayina gonderir.
    durum 'yok' veya 'red' -> 'beklemede'."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Tahakkuk bulunamadi")
    if inv.durum == "iptal":
        raise HTTPException(400, "Iptal tahakkuk gonderilemez")
    if inv.acente_onay_durumu == "onayli":
        raise HTTPException(400, "Bu tahakkuk zaten acente tarafindan onaylanmis")
    inv.acente_onay_durumu = "beklemede"
    inv.acente_red_sebebi = None
    record_event(
        db, tip="invoice.acente_sent",
        mesaj=f"Tahakkuk {inv.fatura_no} acente onayina gonderildi",
        entity_tipi="invoice", entity_id=inv.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit(); db.refresh(inv)
    return InvoiceResponse.model_validate(inv)


@router.post("/{invoice_id}/acente-onayla", response_model=InvoiceResponse)
def agent_approve(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Acente kullanicisi (rol=musteri, customer_id=invoice'in musterisi)
    tahakkugu onaylar. Cari kaydi bu noktada acilmis sayilir."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Tahakkuk bulunamadi")
    if inv.acente_onay_durumu != "beklemede":
        raise HTTPException(400, f"Onay icin uygun durum degil ({inv.acente_onay_durumu})")
    # Acente kullanici customer_id eslesmesi
    if current_user.rol == "musteri":
        if not current_user.customer_id or current_user.customer_id != inv.calculation.customer_id:
            raise HTTPException(403, "Bu tahakkuk size ait degil")
    inv.acente_onay_durumu = "onayli"
    inv.acente_onay_tarihi = now_utc()
    inv.acente_onay_yapan = current_user.kullanici_adi
    record_event(
        db, tip="invoice.acente_approved",
        mesaj=f"Tahakkuk {inv.fatura_no} acente tarafindan onaylandi (CARI ACILDI)",
        entity_tipi="invoice", entity_id=inv.id,
        kullanici=current_user.kullanici_adi, seviye="success",
    )
    db.commit(); db.refresh(inv)
    return InvoiceResponse.model_validate(inv)


@router.post("/{invoice_id}/acente-reddet", response_model=InvoiceResponse)
def agent_reject(
    invoice_id: int,
    data: AcenteRedRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Acente tahakkugu reddeder. Tarife duzeltir veya iptal eder."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Tahakkuk bulunamadi")
    if inv.acente_onay_durumu != "beklemede":
        raise HTTPException(400, "Bu tahakkuk zaten karara baglanmis")
    if current_user.rol == "musteri":
        if not current_user.customer_id or current_user.customer_id != inv.calculation.customer_id:
            raise HTTPException(403, "Bu tahakkuk size ait degil")
    inv.acente_onay_durumu = "red"
    inv.acente_red_sebebi = data.sebep
    inv.acente_onay_yapan = current_user.kullanici_adi
    record_event(
        db, tip="invoice.acente_rejected",
        mesaj=f"Tahakkuk {inv.fatura_no} acente tarafindan reddedildi: {data.sebep[:80]}",
        entity_tipi="invoice", entity_id=inv.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
    )
    db.commit(); db.refresh(inv)
    return InvoiceResponse.model_validate(inv)


@router.get("/cari/list")
def cari_list(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cari kayitlar (acente onayli + henuz tahsil edilmemis tahakkuklar).

    Tarife/Vezne/Finans paneli bu listeyi gorur. Her satir:
        invoice no + customer + tutar + acente onay tarihi +
        tahsil edilen + bakiye.
    """
    from app.models import Calculation, Customer, Payment
    from sqlalchemy import func

    q = (
        db.query(Invoice, Calculation, Customer)
        .join(Calculation, Invoice.calculation_id == Calculation.id)
        .outerjoin(Customer, Calculation.customer_id == Customer.id)
        .filter(Invoice.acente_onay_durumu == "onayli")
        .filter(Invoice.durum != "iptal")
        .order_by(Invoice.acente_onay_tarihi.desc())
        .limit(limit)
    )

    out = []
    for inv, calc, cust in q.all():
        # Bu calculation icin yapilan tahsilatlar (varsa) — bakiye hesabi
        tahsil = (
            db.query(func.coalesce(func.sum(Payment.tutar_usd), 0.0))
            .filter(Payment.calculation_id == calc.id)
            .filter(Payment.durum == "tamamlandi")
            .scalar() or 0.0
        )
        bakiye = round(inv.genel_toplam_usd - tahsil, 2)
        out.append({
            "invoice_id": inv.id,
            "fatura_no": inv.fatura_no,
            "calculation_id": calc.id,
            "ref_no": calc.ref_no,
            "customer_id": cust.id if cust else None,
            "customer_unvan": cust.unvan if cust else "—",
            "customer_tip": (cust.tip if cust else None),
            "genel_toplam_usd": inv.genel_toplam_usd,
            "tahsil_edilen_usd": round(tahsil, 2),
            "bakiye_usd": bakiye,
            "tarih": inv.tarih.isoformat() if inv.tarih else None,
            "acente_onay_tarihi": inv.acente_onay_tarihi.isoformat() if inv.acente_onay_tarihi else None,
            "acente_onay_yapan": inv.acente_onay_yapan,
            "tahsil_durumu": "kapali" if bakiye <= 0.01 else ("kismi" if tahsil > 0.01 else "acik"),
        })
    return out


# ============================================================
# PDF export
# ============================================================


def _render_invoice_pdf(invoice: Invoice) -> bytes:
    """ReportLab ile A4 PDF olustur. Turkce karakter destekli."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    )
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=15 * mm, bottomMargin=15 * mm,
        title=f"Tahakkuk {invoice.fatura_no}",
    )

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=18, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=11, textColor=colors.HexColor("#0A2540"), spaceAfter=2)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9, leading=12)
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=8, leading=10, textColor=colors.HexColor("#64748B"))
    right = ParagraphStyle("right", parent=body, alignment=TA_RIGHT)

    flow = []

    # Header: title + tahakkuk no/date
    erp_line = ""
    if invoice.erp_fatura_no:
        erp_line = f"<br/><b>Fatura No (ERP):</b> {invoice.erp_fatura_no}"
    elif invoice.erp_durum == "beklemede":
        erp_line = "<br/><font size='8' color='#92400E'>(ERP'ye henuz gonderilmedi)</font>"

    header_data = [
        [
            Paragraph("<b>TAHAKKUK</b><br/><font size='8' color='#64748B'>QUAYT - Terminal Operating System</font>", h1),
            Paragraph(
                f"<b>Tahakkuk No:</b> {invoice.fatura_no}<br/>"
                f"<b>Tarih:</b> {invoice.tarih.strftime('%d.%m.%Y')}<br/>"
                f"<b>Hesap Ref:</b> {invoice.ref_no or '-'}"
                f"{erp_line}",
                right,
            ),
        ]
    ]
    flow.append(Table(header_data, colWidths=[110 * mm, 70 * mm]))
    flow.append(Spacer(1, 8 * mm))

    # Customer block
    cust_lines = [f"<b>{invoice.musteri_unvan or '(musteri yok)'}</b>"]
    if invoice.musteri_vergi_no:
        vd = f" / {invoice.musteri_vergi_dairesi}" if invoice.musteri_vergi_dairesi else ""
        cust_lines.append(f"Vergi No: {invoice.musteri_vergi_no}{vd}")
    if invoice.musteri_adres:
        cust_lines.append(invoice.musteri_adres.replace("\n", "<br/>"))
    flow.append(Paragraph("ALICI", h2))
    flow.append(Paragraph("<br/>".join(cust_lines), body))
    flow.append(Spacer(1, 4 * mm))

    # Ship/voyage info if any
    if invoice.gemi_adi or invoice.sefer_no:
        gemi_line = []
        if invoice.gemi_adi:
            gemi_line.append(f"<b>Gemi:</b> {invoice.gemi_adi}")
        if invoice.sefer_no:
            gemi_line.append(f"<b>Sefer:</b> {invoice.sefer_no}")
        flow.append(Paragraph(" &nbsp;&nbsp; ".join(gemi_line), body))
        flow.append(Spacer(1, 4 * mm))

    # Items table
    flow.append(Paragraph("KALEMLER", h2))
    items_data = [
        ["#", "Hizmet", "Miktar", "Birim Fiyat", "Tutar USD", "Tutar TL"]
    ]
    for it in invoice.items:
        items_data.append([
            str(it.sira),
            Paragraph(
                f"<b>{it.hizmet_adi}</b>"
                + (f"<br/><font size='7' color='#64748B'>{it.aciklama}</font>" if it.aciklama else ""),
                body,
            ),
            f"{it.miktar:g} {it.miktar_birim}",
            f"${it.birim_fiyat:,.2f}",
            f"${it.tutar_usd:,.2f}",
            f"{it.tutar_tl:,.2f} TL",
        ])

    items_tbl = Table(
        items_data,
        colWidths=[10 * mm, 80 * mm, 22 * mm, 25 * mm, 22 * mm, 22 * mm],
        repeatRows=1,
    )
    items_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0A2540")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor("#0A2540")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#E2E8F0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    flow.append(items_tbl)
    flow.append(Spacer(1, 4 * mm))

    # Totals
    totals_data = [
        ["Ara Toplam:", f"${invoice.ara_toplam_usd:,.2f}"],
        [f"KDV (%{invoice.kdv_pct:g}):", f"${invoice.kdv_usd:,.2f}"],
        ["GENEL TOPLAM USD:", f"${invoice.genel_toplam_usd:,.2f}"],
        [f"GENEL TOPLAM TL (kur {invoice.kur_usd_tl:.4f}):", f"{invoice.genel_toplam_tl:,.2f} TL"],
    ]
    tt = Table(totals_data, colWidths=[120 * mm, 60 * mm], hAlign="RIGHT")
    tt.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("FONTNAME", (0, 2), (-1, 3), "Helvetica-Bold"),
        ("BACKGROUND", (0, 2), (-1, 3), colors.HexColor("#F5F7FA")),
        ("LINEABOVE", (0, 2), (-1, 2), 0.5, colors.HexColor("#0A2540")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    flow.append(tt)
    flow.append(Spacer(1, 6 * mm))

    # Footer
    erp_info = ""
    if invoice.erp_durum == "gonderildi" and invoice.erp_gonderim_tarihi:
        erp_info = f" ERP'ye gonderildi: {invoice.erp_gonderim_tarihi.strftime('%d.%m.%Y %H:%M')}."
    elif invoice.erp_durum == "fatura_kesildi":
        erp_info = " ERP fatura kesildi."
    elif invoice.erp_durum == "reddedildi":
        erp_info = " ERP tarafindan reddedildi."

    flow.append(Paragraph(
        f"Bu tahakkuk {invoice.olusturan_kullanici or '-'} tarafindan "
        f"{invoice.created_at.strftime('%d.%m.%Y %H:%M')} tarihinde olusturulmustur."
        f"{erp_info} "
        f"Kur: 1 USD = {invoice.kur_usd_tl:.4f} TL, 1 EUR = {invoice.kur_eur_usd:.4f} USD.",
        small,
    ))
    if invoice.aciklama:
        flow.append(Spacer(1, 2 * mm))
        flow.append(Paragraph(f"<b>Aciklama:</b> {invoice.aciklama}", small))

    doc.build(flow)
    buf.seek(0)
    return buf.read()


@router.get("/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Fatura bulunamadi")

    pdf_bytes = _render_invoice_pdf(inv)
    filename = f"{inv.fatura_no}.pdf"

    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


# ============================================================
# Excel export
# ============================================================


def _render_invoice_excel(invoice: Invoice) -> bytes:
    """openpyxl ile fatura xlsx."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Tahakkuk"

    bold = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="0A2540")
    header_font = Font(bold=True, color="FFFFFF")
    right = Alignment(horizontal="right")
    border = Side(border_style="thin", color="E2E8F0")
    box = Border(left=border, right=border, top=border, bottom=border)

    row = 1
    ws.cell(row=row, column=1, value="TAHAKKUK").font = Font(bold=True, size=18)
    row += 1
    ws.cell(row=row, column=1, value=f"Tahakkuk No: {invoice.fatura_no}").font = bold
    ws.cell(row=row, column=4, value=f"Tarih: {invoice.tarih.strftime('%d.%m.%Y')}")
    row += 1
    if invoice.erp_fatura_no:
        ws.cell(row=row, column=1, value=f"Fatura No (ERP): {invoice.erp_fatura_no}").font = bold
        row += 1
    if invoice.ref_no:
        ws.cell(row=row, column=1, value=f"Hesap Ref: {invoice.ref_no}")
        row += 1
    row += 1

    ws.cell(row=row, column=1, value="ALICI").font = bold
    row += 1
    ws.cell(row=row, column=1, value=invoice.musteri_unvan or "(musteri yok)")
    row += 1
    if invoice.musteri_vergi_no:
        vd = f" / {invoice.musteri_vergi_dairesi}" if invoice.musteri_vergi_dairesi else ""
        ws.cell(row=row, column=1, value=f"Vergi No: {invoice.musteri_vergi_no}{vd}")
        row += 1
    if invoice.musteri_adres:
        ws.cell(row=row, column=1, value=invoice.musteri_adres)
        row += 1
    if invoice.gemi_adi or invoice.sefer_no:
        gemi = invoice.gemi_adi or ""
        sefer = f" / Sefer: {invoice.sefer_no}" if invoice.sefer_no else ""
        ws.cell(row=row, column=1, value=f"Gemi: {gemi}{sefer}")
        row += 1
    row += 1

    # Items header
    headers = ["#", "Hizmet Kodu", "Hizmet", "Miktar", "Birim", "Birim Fiyat", "Tutar USD", "Tutar TL"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = box
    row += 1

    for it in invoice.items:
        ws.cell(row=row, column=1, value=it.sira).border = box
        ws.cell(row=row, column=2, value=it.hizmet_kodu).border = box
        ws.cell(row=row, column=3, value=it.hizmet_adi).border = box
        ws.cell(row=row, column=4, value=it.miktar).border = box
        ws.cell(row=row, column=5, value=it.miktar_birim).border = box
        c6 = ws.cell(row=row, column=6, value=it.birim_fiyat); c6.number_format = '"$"#,##0.00'; c6.border = box
        c7 = ws.cell(row=row, column=7, value=it.tutar_usd); c7.number_format = '"$"#,##0.00'; c7.border = box
        c8 = ws.cell(row=row, column=8, value=it.tutar_tl); c8.number_format = '#,##0.00 "TL"'; c8.border = box
        row += 1

    # Totals
    row += 1
    def total_row(label, value, is_tl=False, bold_row=False):
        nonlocal row
        lc = ws.cell(row=row, column=6, value=label)
        vc = ws.cell(row=row, column=7, value=value)
        lc.alignment = right
        vc.number_format = '#,##0.00 "TL"' if is_tl else '"$"#,##0.00'
        if bold_row:
            lc.font = bold; vc.font = bold
        row += 1

    total_row("Ara Toplam:", invoice.ara_toplam_usd)
    total_row(f"KDV (%{invoice.kdv_pct:g}):", invoice.kdv_usd)
    total_row("GENEL TOPLAM USD:", invoice.genel_toplam_usd, bold_row=True)
    total_row(f"GENEL TOPLAM TL (kur {invoice.kur_usd_tl:.4f}):", invoice.genel_toplam_tl, is_tl=True, bold_row=True)

    # Column widths
    widths = [5, 14, 40, 10, 8, 14, 14, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Footer
    row += 2
    erp_info = ""
    if invoice.erp_durum == "gonderildi" and invoice.erp_gonderim_tarihi:
        erp_info = f" • ERP gonderim: {invoice.erp_gonderim_tarihi.strftime('%d.%m.%Y %H:%M')}"
    elif invoice.erp_durum == "beklemede":
        erp_info = " • ERP'ye gonderilmedi"
    ws.cell(row=row, column=1, value=(
        f"Olusturan: {invoice.olusturan_kullanici or '-'} • "
        f"{invoice.created_at.strftime('%d.%m.%Y %H:%M')} • "
        f"Kur 1 USD = {invoice.kur_usd_tl:.4f} TL"
        f"{erp_info}"
    )).font = Font(size=8, italic=True, color="64748B")

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


@router.get("/{invoice_id}/excel")
def download_invoice_excel(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(404, "Fatura bulunamadi")

    xlsx = _render_invoice_excel(inv)
    filename = f"{inv.fatura_no}.xlsx"

    return StreamingResponse(
        BytesIO(xlsx),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
