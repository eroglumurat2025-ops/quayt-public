"""
Quayt — Tahakkuk PDF (Faz 7d)

Bir Calculation kaydini "tahakkuk fisi" olarak PDF'e dokum.
ReportLab platypus kullanir; SOF/NOR PDF ile ayni stil ailesi.
"""

from datetime import datetime
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether,
)
from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER


def _styles():
    s = getSampleStyleSheet()
    s.add(ParagraphStyle(
        name='QTitle', parent=s['Title'],
        fontSize=16, alignment=TA_CENTER, spaceAfter=10,
    ))
    s.add(ParagraphStyle(
        name='QH2', parent=s['Heading2'],
        fontSize=11, spaceBefore=10, spaceAfter=4,
    ))
    s.add(ParagraphStyle(
        name='QSmall', parent=s['BodyText'],
        fontSize=8, leading=10,
    ))
    return s


def _fmt_dt(dt):
    if not dt:
        return "—"
    if isinstance(dt, str):
        return dt
    return dt.strftime("%d.%m.%Y %H:%M")


def _footer(canv, doc, ref_no: str):
    canv.saveState()
    canv.setFont('Helvetica', 7)
    canv.setFillGray(0.45)
    canv.drawString(15 * mm, 12 * mm, f"Quayt — Tahakkuk Fisi #{ref_no}")
    canv.drawRightString(
        A4[0] - 15 * mm, 12 * mm,
        f"Sayfa {doc.page} — {datetime.utcnow().strftime('%d.%m.%Y %H:%M')} UTC",
    )
    canv.restoreState()


def generate_tahakkuk_pdf(calc, items: list, customer=None, vessel=None) -> bytes:
    """Tahakkuk PDF olustur.

    Args:
        calc: Calculation instance
        items: list[CalculationItem]
        customer: Customer (optional, snapshot icin)
        vessel: Vessel (optional, gemi adi vs)
    """
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=15 * mm, bottomMargin=20 * mm,
        title=f"Tahakkuk {calc.ref_no}",
    )
    s = _styles()
    elems = []

    # Baslik
    elems.append(Paragraph("TAHAKKUK FISI", s['QTitle']))
    elems.append(Paragraph(f"Ref No: <b>{calc.ref_no}</b>", s['BodyText']))
    elems.append(Spacer(1, 4 * mm))

    # Bas bilgi tablosu
    musteri_unvan = (customer.unvan if customer else None) or "—"
    musteri_vergi = (customer.vergi_no if customer else None) or "—"
    musteri_adres = (customer.adres if customer else None) or "—"

    gemi_adi = calc.gemi_adi or (vessel.name if vessel else "—")

    bilgi = [
        ["Musteri", musteri_unvan, "Vergi No", musteri_vergi],
        ["Gemi", gemi_adi, "Sefer No", calc.sefer_no or "—"],
        ["Gemi gelis", _fmt_dt(calc.gemi_gelis), "Gemi gidis", _fmt_dt(calc.gemi_gidis)],
        ["Durum", calc.durum or "—", "Olusturulma", _fmt_dt(calc.created_at)],
    ]
    if musteri_adres and musteri_adres != "—":
        bilgi.append(["Adres", Paragraph(musteri_adres, s['QSmall']), "", ""])

    t = Table(bilgi, colWidths=[28 * mm, 70 * mm, 25 * mm, 50 * mm])
    t.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.lightgrey),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    elems.append(t)
    elems.append(Spacer(1, 6 * mm))

    # Kalemler tablosu
    elems.append(Paragraph("Hizmet Kalemleri", s['QH2']))

    head = ["#", "Hizmet", "Kapsam", "Miktar", "Birim", "B.Fiyat ($)", "Tutar ($)"]
    body = []
    for idx, it in enumerate(items, 1):
        kapsam = (it.kapsam_aciklamasi or "—")
        if len(kapsam) > 70:
            kapsam = kapsam[:67] + "..."
        body.append([
            str(idx),
            Paragraph(
                f"<b>{(it.hizmet_adi or '')[:60]}</b><br/>"
                f"<font size=7 color=grey>{(it.hizmet_kodu or '')}</font>",
                s['QSmall'],
            ),
            Paragraph(kapsam, s['QSmall']),
            f"{it.miktar:.2f}" if it.miktar else "0",
            it.miktar_birim or "adet",
            f"{(it.birim_fiyat or 0):.2f}",
            f"{(it.tutar_usd or 0):.2f}",
        ])

    if not body:
        body.append(["—", "Kalem yok", "", "", "", "", ""])

    tk = Table(
        [head] + body,
        colWidths=[10 * mm, 50 * mm, 55 * mm, 18 * mm, 16 * mm, 18 * mm, 22 * mm],
        repeatRows=1,
    )
    tk.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0E7490')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ALIGN', (3, 0), (-1, -1), 'RIGHT'),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.lightgrey),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    elems.append(tk)
    elems.append(Spacer(1, 6 * mm))

    # Toplam blok
    toplam = [
        ["Ara Toplam (USD)", f"$ {(calc.toplam_usd or 0):.2f}"],
        [f"KDV (%{(calc.kdv_pct or 0)})", f"$ {(calc.kdv_usd or 0):.2f}"],
        ["Genel Toplam (USD)", f"$ {(calc.genel_toplam_usd or 0):.2f}"],
        [f"Genel Toplam (TL @ {(calc.kur_usd_tl or 0):.2f})", f"TRY {(calc.genel_toplam_tl or 0):.2f}"],
    ]
    tt = Table(toplam, colWidths=[60 * mm, 40 * mm], hAlign='RIGHT')
    tt.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTNAME', (0, 2), (-1, 3), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('LINEABOVE', (0, 2), (-1, 2), 0.5, colors.black),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    elems.append(tt)
    elems.append(Spacer(1, 8 * mm))

    if calc.aciklama:
        elems.append(Paragraph(f"<b>Aciklama:</b> {calc.aciklama}", s['BodyText']))
        elems.append(Spacer(1, 4 * mm))

    # Bilgi notu
    elems.append(Paragraph(
        "<i>Bu belge Quayt sisteminde olusturulmus tahakkuk fisidir. "
        "Resmi fatura yerine gecmez; muhasebe icin bilgi amaclidir.</i>",
        s['QSmall'],
    ))

    def footer(canv, doc):
        _footer(canv, doc, calc.ref_no)

    doc.build(elems, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
