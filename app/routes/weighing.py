"""
Quayt - Kantar / VGM API

Resmi T.C. DGM Konteyner Dogrulanmis Brut Agirlik (VGM) belgesi
yonetimi: kantar firma master data + tartim kaydi + PDF ciktisi.

Endpoint'ler:
    GET    /api/weighing/firms                 — kantar firmalari (master data)
    POST   /api/weighing/firms                 — yeni kantar firmasi
    PATCH  /api/weighing/firms/{id}            — guncelle
    GET    /api/weighing/tickets               — tartim listesi (filtreli)
    POST   /api/weighing/tickets               — yeni tartim kaydi
    GET    /api/weighing/tickets/{id}          — tek tartim detay
    PATCH  /api/weighing/tickets/{id}/iptal    — iptal et
    GET    /api/weighing/tickets/{id}/pdf      — VGM resmi PDF cikti
"""

from datetime import datetime, timedelta
from typing import List, Optional
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, and_, or_

from app.database import get_db
from app.auth import require_operator, get_current_user
from app.models import (
    KantarFirma, WeighingTicket, Container, User, BL, Manifesto,
)
from app.utils.dt import now_utc


router = APIRouter(prefix="/api/weighing", tags=["weighing-vgm"])


# ====================================================================
# Pydantic Schemas
# ====================================================================


class KantarFirmaIn(BaseModel):
    vergi_no: str = Field(..., max_length=20)
    unvan: str = Field(..., max_length=200)
    operator_no: str = Field(..., max_length=50)
    kantar_no: str = Field(..., max_length=20)
    lokasyon: Optional[str] = Field(None, max_length=100)
    yontem: str = Field("yontem1", pattern="^(yontem1|yontem2)$")
    aktif: bool = True


class KantarFirmaOut(KantarFirmaIn):
    id: int

    class Config:
        from_attributes = True


class TicketCreate(BaseModel):
    kantar_firma_id: int
    konteyner_no: str = Field(..., max_length=20)
    container_id: Optional[int] = None
    dogrulanmis_brut_kg: int = Field(..., gt=0, le=100000)
    pay_load_kg: Optional[int] = Field(None, gt=0)
    dara_kg: Optional[int] = Field(None, gt=0)
    yuklenecegi_terminal: Optional[str] = Field(None, max_length=200)
    yukleten_vergi_no: Optional[str] = Field(None, max_length=20)
    yukleten_unvan: Optional[str] = Field(None, max_length=200)
    operator_tc: Optional[str] = Field(None, max_length=11)
    operator_ad: Optional[str] = Field(None, max_length=100)
    arac_plaka: str = Field(..., max_length=50)
    arac_bos_kg: Optional[int] = Field(None, gt=0)
    notlar: Optional[str] = None
    tartim_tarihi: Optional[str] = None  # ISO; verilmezse now()


class TicketOut(BaseModel):
    id: int
    dba_belge_no: str
    tartim_tarihi: str
    kantar_unvan: str
    kantar_no: str
    kantar_operator_no: str
    yontem: str
    lokasyon: Optional[str]
    konteyner_no: str
    pay_load_kg: Optional[int]
    dara_kg: Optional[int]
    dogrulanmis_brut_kg: int
    yuklenecegi_terminal: Optional[str]
    yukleten_vergi_no: Optional[str]
    yukleten_unvan: Optional[str]
    operator_tc: Optional[str]
    operator_ad: Optional[str]
    arac_plaka: str
    arac_bos_kg: Optional[int]
    durum: str
    olusturan_kullanici: Optional[str]
    notlar: Optional[str]


# ====================================================================
# Helper: DBA Belge No uretici
# ====================================================================


def _next_dba_belge_no(db: Session, kantar_no: str) -> str:
    """DBA Belge No: kantar_no + YYYYMMDD + 4-haneli sira."""
    today = now_utc()
    prefix = f"{kantar_no}{today.strftime('%Y%m%d')}"
    last = (
        db.query(WeighingTicket)
        .filter(WeighingTicket.dba_belge_no.like(f"{prefix}%"))
        .order_by(desc(WeighingTicket.id))
        .first()
    )
    if last and last.dba_belge_no.startswith(prefix):
        try:
            sira = int(last.dba_belge_no[len(prefix):]) + 1
        except ValueError:
            sira = 1
    else:
        sira = 1
    return f"{prefix}{sira:04d}"


# ====================================================================
# Kantar Firma master data
# ====================================================================


@router.get("/firms", response_model=List[KantarFirmaOut])
def list_firms(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """Tum kantar firmalari listesi."""
    rows = db.query(KantarFirma).order_by(KantarFirma.unvan).all()
    return rows


@router.post("/firms", response_model=KantarFirmaOut, status_code=201)
def create_firm(
    payload: KantarFirmaIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_operator),
):
    """Yeni kantar firmasi tanimla (admin/operator)."""
    f = KantarFirma(**payload.model_dump())
    db.add(f)
    db.commit()
    db.refresh(f)
    return f


@router.patch("/firms/{firma_id}", response_model=KantarFirmaOut)
def update_firm(
    firma_id: int,
    payload: KantarFirmaIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_operator),
):
    f = db.query(KantarFirma).filter(KantarFirma.id == firma_id).first()
    if not f:
        raise HTTPException(404, "Kantar firmasi bulunamadi")
    for k, v in payload.model_dump().items():
        setattr(f, k, v)
    db.commit()
    db.refresh(f)
    return f


# ====================================================================
# Tartim kayitlari
# ====================================================================


@router.get("/tickets")
def list_tickets(
    konteyner_no: Optional[str] = None,
    arac_plaka: Optional[str] = None,
    dba_belge_no: Optional[str] = None,
    tarih_basla: Optional[str] = None,
    tarih_bitti: Optional[str] = None,
    durum: Optional[str] = None,
    limit: int = Query(100, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Tartim kayitlari — filtreli liste."""
    q = db.query(WeighingTicket)
    if konteyner_no:
        q = q.filter(WeighingTicket.konteyner_no.ilike(f"%{konteyner_no.upper()}%"))
    if arac_plaka:
        q = q.filter(WeighingTicket.arac_plaka.ilike(f"%{arac_plaka.upper()}%"))
    if dba_belge_no:
        q = q.filter(WeighingTicket.dba_belge_no.ilike(f"%{dba_belge_no}%"))
    if durum:
        q = q.filter(WeighingTicket.durum == durum)
    if tarih_basla:
        try:
            d = datetime.fromisoformat(tarih_basla)
            q = q.filter(WeighingTicket.tartim_tarihi >= d)
        except ValueError:
            pass
    if tarih_bitti:
        try:
            d = datetime.fromisoformat(tarih_bitti)
            q = q.filter(WeighingTicket.tartim_tarihi <= d + timedelta(days=1))
        except ValueError:
            pass

    rows = q.order_by(desc(WeighingTicket.tartim_tarihi)).limit(limit).all()

    return [
        {
            "id": r.id,
            "dba_belge_no": r.dba_belge_no,
            "tartim_tarihi": r.tartim_tarihi.isoformat(),
            "konteyner_no": r.konteyner_no,
            "arac_plaka": r.arac_plaka,
            "dogrulanmis_brut_kg": r.dogrulanmis_brut_kg,
            "kantar_unvan": r.kantar_unvan,
            "kantar_no": r.kantar_no,
            "yontem": r.yontem,
            "yukleten_unvan": r.yukleten_unvan,
            "operator_ad": r.operator_ad,
            "durum": r.durum,
        }
        for r in rows
    ]


@router.get("/tickets/{ticket_id}", response_model=TicketOut)
def get_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    t = db.query(WeighingTicket).filter(WeighingTicket.id == ticket_id).first()
    if not t:
        raise HTTPException(404, "Tartim kaydi bulunamadi")
    return TicketOut(
        id=t.id,
        dba_belge_no=t.dba_belge_no,
        tartim_tarihi=t.tartim_tarihi.isoformat(),
        kantar_unvan=t.kantar_unvan,
        kantar_no=t.kantar_no,
        kantar_operator_no=t.kantar_operator_no,
        yontem=t.yontem,
        lokasyon=t.lokasyon,
        konteyner_no=t.konteyner_no,
        pay_load_kg=t.pay_load_kg,
        dara_kg=t.dara_kg,
        dogrulanmis_brut_kg=t.dogrulanmis_brut_kg,
        yuklenecegi_terminal=t.yuklenecegi_terminal,
        yukleten_vergi_no=t.yukleten_vergi_no,
        yukleten_unvan=t.yukleten_unvan,
        operator_tc=t.operator_tc,
        operator_ad=t.operator_ad,
        arac_plaka=t.arac_plaka,
        arac_bos_kg=t.arac_bos_kg,
        durum=t.durum,
        olusturan_kullanici=t.olusturan_kullanici,
        notlar=t.notlar,
    )


@router.post("/tickets", status_code=201)
def create_ticket(
    payload: TicketCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Yeni VGM tartim kaydi olustur."""
    firma = db.query(KantarFirma).filter(KantarFirma.id == payload.kantar_firma_id).first()
    if not firma or not firma.aktif:
        raise HTTPException(404, "Kantar firmasi bulunamadi veya pasif")

    # Konteyner FK opsiyonel kontrol
    container = None
    if payload.container_id:
        container = (
            db.query(Container).filter(Container.id == payload.container_id).first()
        )

    # Tartim tarihi
    tt = now_utc()
    if payload.tartim_tarihi:
        try:
            tt = datetime.fromisoformat(payload.tartim_tarihi.replace("Z", "+00:00"))
        except ValueError:
            pass

    # DBA belge no auto
    dba = _next_dba_belge_no(db, firma.kantar_no)

    t = WeighingTicket(
        dba_belge_no=dba,
        tartim_tarihi=tt,
        kantar_firma_id=firma.id,
        kantar_vergi_no=firma.vergi_no,
        kantar_unvan=firma.unvan,
        kantar_operator_no=firma.operator_no,
        kantar_no=firma.kantar_no,
        yontem=firma.yontem,
        lokasyon=firma.lokasyon,
        container_id=container.id if container else None,
        konteyner_no=payload.konteyner_no.upper(),
        pay_load_kg=payload.pay_load_kg,
        dara_kg=payload.dara_kg,
        dogrulanmis_brut_kg=payload.dogrulanmis_brut_kg,
        yuklenecegi_terminal=payload.yuklenecegi_terminal,
        yukleten_vergi_no=payload.yukleten_vergi_no,
        yukleten_unvan=payload.yukleten_unvan,
        operator_tc=payload.operator_tc,
        operator_ad=payload.operator_ad,
        arac_plaka=payload.arac_plaka.upper(),
        arac_bos_kg=payload.arac_bos_kg,
        notlar=payload.notlar,
        durum="kesin",
        olusturan_kullanici=current_user.kullanici_adi,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return {"id": t.id, "dba_belge_no": t.dba_belge_no, "durum": t.durum}


class IptalRequest(BaseModel):
    sebep: str = Field(..., min_length=3, max_length=500)


@router.patch("/tickets/{ticket_id}/iptal")
def iptal_ticket(
    ticket_id: int,
    payload: IptalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    t = db.query(WeighingTicket).filter(WeighingTicket.id == ticket_id).first()
    if not t:
        raise HTTPException(404, "Tartim kaydi bulunamadi")
    if t.durum == "iptal":
        raise HTTPException(400, "Bu kayit zaten iptal")
    t.durum = "iptal"
    t.iptal_eden = current_user.kullanici_adi
    t.iptal_sebebi = payload.sebep
    db.commit()
    return {"id": t.id, "durum": t.durum}


# ====================================================================
# PDF Cikti — Resmi T.C. DBA Belgesi format
# ====================================================================


@router.get("/tickets/{ticket_id}/pdf")
def ticket_pdf(
    ticket_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """T.C. DBA Belgesi resmi PDF ciktisi."""
    t = db.query(WeighingTicket).filter(WeighingTicket.id == ticket_id).first()
    if not t:
        raise HTTPException(404, "Tartim kaydi bulunamadi")

    pdf_bytes = _build_vgm_pdf(t)
    filename = f"VGM-{t.dba_belge_no}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


def _build_vgm_pdf(t: WeighingTicket) -> bytes:
    """ReportLab ile resmi DBA belgesi PDF olustur."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether,
    )
    from reportlab.lib.enums import TA_CENTER, TA_LEFT

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
        title=f"VGM Belgesi {t.dba_belge_no}",
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="HeaderTitle", fontName="Helvetica-Bold", fontSize=14,
        alignment=TA_CENTER, textColor=colors.HexColor("#0A2540"),
    ))
    styles.add(ParagraphStyle(
        name="HeaderSub", fontName="Helvetica-Bold", fontSize=11,
        alignment=TA_CENTER, textColor=colors.HexColor("#0A2540"),
    ))
    styles.add(ParagraphStyle(
        name="VgmHighlight", fontName="Helvetica-Bold", fontSize=14,
        alignment=TA_LEFT, textColor=colors.HexColor("#00A0A4"),
    ))
    styles.add(ParagraphStyle(
        name="LabelStyle", fontName="Helvetica-Bold", fontSize=9,
        textColor=colors.HexColor("#475569"),
    ))
    styles.add(ParagraphStyle(
        name="ValueStyle", fontName="Helvetica", fontSize=10,
        textColor=colors.HexColor("#0A2540"),
    ))

    story = []

    # Header
    story.append(Paragraph("T.C.", styles["HeaderTitle"]))
    story.append(Paragraph("ULAŞTIRMA VE ALTYAPI BAKANLIĞI", styles["HeaderTitle"]))
    story.append(Paragraph("DENİZCİLİK GENEL MÜDÜRLÜĞÜ", styles["HeaderSub"]))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(
        '<font color="#DC2626"><b>KONTEYNER DOĞRULANMIŞ BRÜT AĞIRLIK BELGESİ</b></font>',
        styles["HeaderTitle"],
    ))
    story.append(Spacer(1, 6 * mm))

    # Helper: row builder
    def label_value(label, value):
        return [
            Paragraph(f"<b>{label}</b>", styles["LabelStyle"]),
            Paragraph(str(value or "—"), styles["ValueStyle"]),
        ]

    tt_str = t.tartim_tarihi.strftime("%d.%m.%Y %H:%M:%S") if t.tartim_tarihi else "—"

    # Kantar bilgi tablosu
    kantar_data = [
        label_value("DBA Belge No:", t.dba_belge_no),
        label_value("Tartım Tarih/Saat:", tt_str),
        label_value("Kantar Firma Vergi No:", t.kantar_vergi_no),
        label_value("Kantar Firma Ünvan:", t.kantar_unvan),
        label_value("Operatör No:", t.kantar_operator_no),
        label_value("Kantar No:", t.kantar_no),
        label_value("Türü:", "Yöntem 1" if t.yontem == "yontem1" else "Yöntem 2"),
    ]
    tbl = Table(kantar_data, colWidths=[55 * mm, 120 * mm])
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#94A3B8")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 4 * mm))

    # Konteyner tablosu
    pay_str = f"{t.pay_load_kg:,} KG".replace(",", ".") if t.pay_load_kg else "—"
    dara_str = f"{t.dara_kg:,} KG".replace(",", ".") if t.dara_kg else "—"
    cont_data = [
        label_value("Konteyner No:", t.konteyner_no),
        label_value("Konteyner Pay Load:", pay_str),
        label_value("Konteyner Dara:", dara_str),
    ]
    tbl = Table(cont_data, colWidths=[55 * mm, 120 * mm])
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#94A3B8")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 2 * mm))

    # ⭐ Doğrulanmış Brüt Ağırlık (highlight)
    vgm_str = f"{t.dogrulanmis_brut_kg:,} KG".replace(",", ".")
    vgm_data = [[
        Paragraph("<b>Doğrulanmış Brüt Ağırlık:</b>", styles["LabelStyle"]),
        Paragraph(f"<b>{vgm_str}</b>", styles["VgmHighlight"]),
    ]]
    tbl = Table(vgm_data, colWidths=[55 * mm, 120 * mm])
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F0F9FA")),
        ("BOX", (0, 0), (-1, -1), 1.5, colors.HexColor("#00A0A4")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 4 * mm))

    # Yukleme bilgileri
    yukle_data = [
        label_value("Yükleneceği Yurtiçi:", t.yuklenecegi_terminal),
        label_value("Yükleten Vergi No:", t.yukleten_vergi_no),
        label_value("Yükleten Ünvan:", t.yukleten_unvan),
    ]
    tbl = Table(yukle_data, colWidths=[55 * mm, 120 * mm])
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#94A3B8")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 3 * mm))

    # Operator
    op_str = f"{t.operator_tc or ''} / {t.operator_ad or ''}".strip(" /") or "—"
    op_data = [label_value("Operatör Tc No / Ad:", op_str)]
    tbl = Table(op_data, colWidths=[55 * mm, 120 * mm])
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#94A3B8")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 3 * mm))

    # Arac
    arac_bos_str = f"{t.arac_bos_kg:,} KG".replace(",", ".") if t.arac_bos_kg else "—"
    arac_data = [
        label_value("Araç Plaka:", t.arac_plaka),
        label_value("Araç Boş Ağırlık:", arac_bos_str),
    ]
    tbl = Table(arac_data, colWidths=[55 * mm, 120 * mm])
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#94A3B8")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 6 * mm))

    # Iptal uyarisi
    if t.durum == "iptal":
        iptal_data = [[Paragraph(
            f'<b><font color="#DC2626">⚠ BU BELGE İPTAL EDİLMİŞTİR</font></b><br/>'
            f'<font size="8">{t.iptal_sebebi or ""}</font>',
            styles["ValueStyle"],
        )]]
        tbl = Table(iptal_data, colWidths=[175 * mm])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEE2E2")),
            ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#DC2626")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 4 * mm))

    # Footer notu
    story.append(Paragraph(
        '<i><font size="8">Bu belge Quayt TOS uzerinden uretilmistir. '
        'Doğrulama icin DBA Belge No ile sorgulayiniz.</font></i>',
        styles["ValueStyle"],
    ))

    doc.build(story)
    return buf.getvalue()
