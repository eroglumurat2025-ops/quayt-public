"""
Quayt — NOR / SOF PDF Generator (ReportLab)

NOR (Notice of Readiness):
  Tek sayfa, formal — gemi kaptaninin tendered ettigi (verdigi) ve
  terminalin kabul ettigi (accepted) "operasyona hazir" beyan belgesi.

SOF (Statement of Facts):
  Cok sayfa, operasyon olaylarinin tam zaman cizelgesi — laytime
  hesabinda hukuki dogrulama icin kullanilir. VesselCallEvent + ContainerMove
  + VesselService kayitlarini birlestirir.
"""

from datetime import datetime
from io import BytesIO
from typing import Iterable, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
    Image,
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT


def _styles():
    s = getSampleStyleSheet()
    s.add(ParagraphStyle(
        name='QuaytTitle', parent=s['Title'],
        fontSize=18, leading=22, alignment=TA_CENTER, spaceAfter=8,
    ))
    s.add(ParagraphStyle(
        name='QuaytH', parent=s['Heading2'],
        fontSize=11, leading=14, spaceBefore=8, spaceAfter=4,
        textColor=colors.HexColor('#0A2540'),
    ))
    s.add(ParagraphStyle(
        name='QuaytLabel', parent=s['Normal'],
        fontSize=8, textColor=colors.HexColor('#64748B'),
        leading=10, spaceAfter=2,
    ))
    s.add(ParagraphStyle(
        name='QuaytValue', parent=s['Normal'],
        fontSize=10, leading=13,
    ))
    s.add(ParagraphStyle(
        name='QuaytSmall', parent=s['Normal'],
        fontSize=8, leading=10, textColor=colors.HexColor('#475569'),
    ))
    s.add(ParagraphStyle(
        name='QuaytFoot', parent=s['Normal'],
        fontSize=7, leading=9, alignment=TA_CENTER,
        textColor=colors.HexColor('#94A3B8'),
    ))
    return s


def _footer_canvas_factory(belge_tipi: str, belge_id: int):
    """Sayfa altinda footer ile canvas wrapper."""
    def _on_each_page(canv, doc):
        canv.saveState()
        canv.setFont('Helvetica', 7)
        canv.setFillColor(colors.HexColor('#94A3B8'))
        # Sayfa numarasi
        canv.drawRightString(
            doc.pagesize[0] - 1.5 * cm, 1 * cm,
            f"{belge_tipi} #{belge_id} · Sayfa {canv.getPageNumber()}"
        )
        # Quayt brand
        canv.drawString(
            1.5 * cm, 1 * cm,
            "Quayt — Intelligence that moves ports"
        )
        canv.restoreState()
    return _on_each_page


def _fmt_dt(dt) -> str:
    if not dt:
        return "—"
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace('Z', '+00:00'))
        except Exception:
            return dt
    return dt.strftime("%d.%m.%Y %H:%M")


def generate_nor_pdf(call, vessel, agent, nor) -> bytes:
    """Notice of Readiness — tek sayfa formal PDF."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
        title=f"NOR #{nor.id}",
    )
    s = _styles()
    elems = []

    # Header
    elems.append(Paragraph("NOTICE OF READINESS", s['QuaytTitle']))
    elems.append(Paragraph(
        f"<para alignment='center'><b>(Operasyon Hazir Bildirimi)</b></para>",
        s['QuaytSmall'],
    ))
    elems.append(Spacer(1, 8 * mm))

    # Vessel info table
    vname = (vessel.name if vessel else None) or '—'
    vimo = (vessel.imo if vessel else None) or '—'
    vmmsi = (vessel.mmsi if vessel else None) or '—'
    vflag = (vessel.flag if vessel else None) or '—'
    vessel_data = [
        ['VESSEL', vname,
         'IMO', str(vimo)],
        ['VOYAGE', call.voyage_no or call.sefer_no or '—',
         'FLAG', vflag],
        ['MASTER', call.master_name or '—',
         'CALL SIGN', '—'],
        ['POL', call.port_of_origin or '—',
         'POD', call.port_of_destination or '—'],
        ['AGENT', (agent.unvan if agent else None) or '—',
         '', ''],
    ]
    t = Table(vessel_data, colWidths=[2.5 * cm, 5.5 * cm, 2.5 * cm, 5.5 * cm])
    t.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#64748B')),
        ('TEXTCOLOR', (2, 0), (2, -1), colors.HexColor('#64748B')),
        ('LINEBELOW', (0, 0), (-1, -1), 0.3, colors.HexColor('#E2E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
    ]))
    elems.append(t)
    elems.append(Spacer(1, 8 * mm))

    # NOR Body
    body_text = f"""
    <para fontSize='10' leading='14'>
    The Master of the above-named Vessel hereby gives <b>NOTICE OF READINESS</b> to the
    Charterers / Receivers / Terminal that the Vessel arrived at the Port of {call.port_of_destination or '__________'}
    on <b>{_fmt_dt(nor.tendered_at)}</b> and is in all respects ready to commence loading / discharging
    of the cargo as per Charter Party.
    </para>
    """
    elems.append(Paragraph(body_text, s['Normal']))
    elems.append(Spacer(1, 6 * mm))

    # Tendered/Accepted block
    tend_data = [
        ['NOR TENDERED', _fmt_dt(nor.tendered_at)],
        ['TENDERED BY', nor.tendered_by or '—'],
        ['NOR ACCEPTED', _fmt_dt(nor.accepted_at) if nor.accepted_at else 'Pending'],
        ['ACCEPTED BY', f'User #{nor.accepted_by_user_id}' if nor.accepted_by_user_id else '—'],
    ]
    if nor.rejected_at:
        tend_data.append(['NOR REJECTED', _fmt_dt(nor.rejected_at)])
        tend_data.append(['REJECT REASON', nor.reject_reason or '—'])

    t2 = Table(tend_data, colWidths=[5 * cm, 11 * cm])
    t2.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#0A2540')),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#CBD5E1')),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#F8FAFC')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
    ]))
    elems.append(t2)
    elems.append(Spacer(1, 8 * mm))

    if nor.notlar:
        elems.append(Paragraph("<b>Notlar:</b>", s['QuaytH']))
        elems.append(Paragraph(nor.notlar, s['Normal']))
        elems.append(Spacer(1, 6 * mm))

    # Imza alanlari
    elems.append(Spacer(1, 14 * mm))
    sig_data = [
        ['', ''],
        ['_________________________', '_________________________'],
        ['Master / Vessel', 'Terminal / Receiver'],
        ['Date: __________________', 'Date: __________________'],
    ]
    t3 = Table(sig_data, colWidths=[8 * cm, 8 * cm])
    t3.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TEXTCOLOR', (0, 2), (-1, 2), colors.HexColor('#64748B')),
        ('TEXTCOLOR', (0, 3), (-1, 3), colors.HexColor('#64748B')),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
    ]))
    elems.append(t3)

    doc.build(
        elems,
        onFirstPage=_footer_canvas_factory("NOR", nor.id),
        onLaterPages=_footer_canvas_factory("NOR", nor.id),
    )
    return buf.getvalue()


def generate_sof_pdf(call, vessel, agent, sof, events, moves, services) -> bytes:
    """Statement of Facts — operasyon timeline'inin tam PDF raporu."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm,
        title=f"SOF #{sof.id}",
    )
    s = _styles()
    elems = []

    # Header
    elems.append(Paragraph("STATEMENT OF FACTS", s['QuaytTitle']))
    elems.append(Paragraph(
        "<para alignment='center'><b>(Sefer Olay Cizelgesi)</b></para>",
        s['QuaytSmall'],
    ))
    elems.append(Spacer(1, 6 * mm))

    # Vessel info
    vname = (vessel.name if vessel else None) or '—'
    vimo = (vessel.imo if vessel else None) or '—'
    vessel_data = [
        ['VESSEL', vname, 'IMO', str(vimo)],
        ['VOYAGE', call.voyage_no or call.sefer_no or '—', 'FLAG', (vessel.flag if vessel else None) or '—'],
        ['MASTER', call.master_name or '—', 'AGENT', (agent.unvan if agent else None) or '—'],
        ['POL', call.port_of_origin or '—', 'POD', call.port_of_destination or '—'],
        ['ETA / ATA', f"{_fmt_dt(call.eta)} / {_fmt_dt(call.ata)}", 'ETB / ATB', f"{_fmt_dt(call.etb)} / {_fmt_dt(call.atb)}"],
        ['ETD / ATD', f"{_fmt_dt(call.etd)} / {_fmt_dt(call.atd)}", 'PREPARED', _fmt_dt(sof.hazirlanan_tarih)],
    ]
    t = Table(vessel_data, colWidths=[2.5 * cm, 6 * cm, 2.5 * cm, 6 * cm])
    t.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#64748B')),
        ('TEXTCOLOR', (2, 0), (2, -1), colors.HexColor('#64748B')),
        ('LINEBELOW', (0, 0), (-1, -2), 0.3, colors.HexColor('#E2E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
    ]))
    elems.append(t)
    elems.append(Spacer(1, 6 * mm))

    # Olay timeline
    elems.append(Paragraph("OLAY ZAMAN ÇIZELGESI", s['QuaytH']))
    timeline = [['Zaman', 'Olay', 'Aciklama']]
    # event'lerden timeline
    for e in events:
        ts = _fmt_dt(e.timestamp if hasattr(e, 'timestamp') else e.get('timestamp'))
        et = e.event_type if hasattr(e, 'event_type') else e.get('event_type', '')
        nt = (e.notlar if hasattr(e, 'notlar') else e.get('notlar', '')) or ''
        if hasattr(e, 'from_durum') and hasattr(e, 'to_durum') and e.from_durum != e.to_durum:
            et = f"{et} ({e.from_durum} → {e.to_durum})"
        timeline.append([ts, et, nt[:80] if nt else ''])

    t2 = Table(timeline, colWidths=[3 * cm, 4.5 * cm, 10 * cm], repeatRows=1)
    t2.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 7.5),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0A2540')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.2, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
    ]))
    elems.append(t2)
    elems.append(Spacer(1, 6 * mm))

    # Move ozeti
    if moves:
        elems.append(Paragraph("OPERASYON OZETI (Container Moves)", s['QuaytH']))
        # Tip bazli sayim
        from collections import Counter
        c = Counter(m.hareket if hasattr(m, 'hareket') else m.get('hareket') for m in moves)
        moves_summary = [['Hareket Tipi', 'Adet']]
        for k, v in c.most_common():
            moves_summary.append([k, str(v)])
        ts = Table(moves_summary, colWidths=[6 * cm, 4 * cm])
        ts.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F8FAFC')),
            ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#CBD5E1')),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
        ]))
        elems.append(ts)
        elems.append(Spacer(1, 6 * mm))

    # Yardimci hizmet ozeti
    if services:
        elems.append(Paragraph("YARDIMCI HIZMETLER", s['QuaytH']))
        svc_data = [['Tip', 'Tedarikci', 'Basla', 'Bitis', 'Tutar']]
        for sv in services:
            tip = sv.hizmet_tipi if hasattr(sv, 'hizmet_tipi') else sv.get('hizmet_tipi', '')
            tedarikci = sv.tedarikci_unvan if hasattr(sv, 'tedarikci_unvan') else sv.get('tedarikci_unvan', '') or '—'
            basla = _fmt_dt(sv.basla if hasattr(sv, 'basla') else sv.get('basla'))
            bitis = _fmt_dt(sv.bitis if hasattr(sv, 'bitis') else sv.get('bitis'))
            tutar = sv.tutar if hasattr(sv, 'tutar') else sv.get('tutar')
            para = sv.para_birimi if hasattr(sv, 'para_birimi') else sv.get('para_birimi', 'TRY')
            tutar_str = f"{tutar:,.2f} {para}" if tutar else '—'
            svc_data.append([tip, tedarikci, basla, bitis, tutar_str])
        sv_table = Table(svc_data, colWidths=[3 * cm, 5 * cm, 3 * cm, 3 * cm, 3.5 * cm], repeatRows=1)
        sv_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 7.5),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0A2540')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.2, colors.HexColor('#CBD5E1')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (4, 1), (4, -1), 'RIGHT'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
        ]))
        elems.append(sv_table)
        elems.append(Spacer(1, 6 * mm))

    # Imza alani
    elems.append(Spacer(1, 12 * mm))
    sig_data = [
        ['_________________________', '_________________________'],
        ['Master / Vessel', 'Terminal / Agent'],
    ]
    t3 = Table(sig_data, colWidths=[8 * cm, 8 * cm])
    t3.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TEXTCOLOR', (0, 1), (-1, 1), colors.HexColor('#64748B')),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
    ]))
    elems.append(t3)

    doc.build(
        elems,
        onFirstPage=_footer_canvas_factory("SOF", sof.id),
        onLaterPages=_footer_canvas_factory("SOF", sof.id),
    )
    return buf.getvalue()
