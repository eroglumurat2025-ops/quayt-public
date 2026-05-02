"""
Quayt — Operational Reports API (Faz 8)

Endpoints:
  GET  /api/vessel-calls/{id}/kpi              vessel call KPI (move/saat, idle, SLA)
  GET  /api/vessel-calls/{id}/kpi/excel        Excel export (move detay + KPI ozet)
  GET  /api/vessel-calls/{id}/kpi/pdf          KPI PDF raporu
  GET  /api/reports/operational                tenant-wide rapor (date_from/date_to)
"""

from datetime import datetime, timedelta, time
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import require_admin
from app.models import (
    VesselCall, ContainerMove, CraneAssignment, Equipment, User, Vessel,
)
from app.services.operational_kpi import (
    compute_call_kpi, compute_tenant_kpi,
)


router = APIRouter(tags=["operational-reports"])


@router.get("/api/vessel-calls/{call_id}/kpi")
def get_call_kpi(call_id: int, db: Session = Depends(get_db)):
    """Vessel call KPI — move sayilari, crane verim, SLA gostergeleri."""
    return compute_call_kpi(db, call_id)


@router.get("/api/reports/operational")
def get_operational_report(
    date_from: Optional[str] = Query(None, description="ISO date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="ISO date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tenant-wide operasyonel rapor — varsayilan: bu hafta."""
    if date_to:
        try:
            dt_to = datetime.fromisoformat(date_to)
            if dt_to.time() == time(0, 0):
                dt_to = dt_to.replace(hour=23, minute=59, second=59)
        except ValueError:
            raise HTTPException(400, "date_to gecersiz")
    else:
        dt_to = datetime.utcnow()

    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from)
        except ValueError:
            raise HTTPException(400, "date_from gecersiz")
    else:
        dt_from = dt_to - timedelta(days=7)

    if dt_from > dt_to:
        raise HTTPException(400, "date_from > date_to")

    return compute_tenant_kpi(db, current_user.tenant_id, dt_from, dt_to)


# ============ Excel Export ============

def _build_excel(call: VesselCall, kpi: dict, moves: list, db: Session) -> bytes:
    """Move detaylari + KPI ozeti Excel."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        raise HTTPException(500, "openpyxl yuklenmemis")

    wb = Workbook()

    # ---- Sheet 1: Ozet ----
    ws = wb.active
    ws.title = "KPI Ozet"
    bold = Font(bold=True)
    fill_head = PatternFill(start_color="0E7490", end_color="0E7490", fill_type="solid")
    head_font = Font(bold=True, color="FFFFFF")

    ws["A1"] = "Quayt — Operasyonel KPI Raporu"
    ws["A1"].font = Font(bold=True, size=14)
    ws.merge_cells("A1:F1")

    rows = [
        ("Sefer", f"{kpi['vessel']['ad'] if kpi.get('vessel') else '—'} / {kpi.get('sefer_no') or '—'}"),
        ("Durum", kpi.get('durum', '—')),
        ("ATA", kpi['timeline'].get('ata') or '—'),
        ("ATB", kpi['timeline'].get('atb') or '—'),
        ("ATSO", kpi['timeline'].get('atso') or '—'),
        ("ATD", kpi['timeline'].get('atd') or '—'),
        ("First line", kpi['timeline'].get('first_line') or '—'),
        ("Last line", kpi['timeline'].get('last_line') or '—'),
        ("", ""),
        ("Toplam hareket", kpi['moves'].get('total', 0)),
        ("  - Discharge", kpi['moves'].get('discharge', 0)),
        ("  - Load", kpi['moves'].get('load', 0)),
        ("  - Restow", kpi['moves'].get('restow', 0)),
        ("  - Shifting", kpi['moves'].get('shifting', 0)),
        ("", ""),
        ("Op suresi (saat)", kpi['productivity'].get('op_hours_gross') or '—'),
        ("GMpH", kpi['productivity'].get('gross_moves_per_hour') or '—'),
        ("Vinc sayisi", kpi['productivity'].get('crane_count', 0)),
        ("Vinc basina ortalama move", kpi['productivity'].get('moves_per_crane_avg') or '—'),
    ]
    for i, (k, v) in enumerate(rows, start=3):
        ws.cell(row=i, column=1, value=k).font = bold if k else None
        ws.cell(row=i, column=2, value=v)

    # SLA
    sla_start = len(rows) + 4
    ws.cell(row=sla_start, column=1, value="SLA Gostergeleri").font = Font(bold=True, size=12)
    for i, (k, v) in enumerate(kpi.get('sla', {}).items(), start=sla_start + 1):
        ws.cell(row=i, column=1, value=k).font = bold
        ws.cell(row=i, column=2, value=v if v is not None else '—')

    ws.column_dimensions['A'].width = 38
    ws.column_dimensions['B'].width = 28

    # ---- Sheet 2: Cranes ----
    ws2 = wb.create_sheet("Vincler")
    headers = ["Crane Id", "Ekipman", "Basla", "Bitis", "Sure (saat)",
               "Hareket", "Ort. saniye", "Idle (5dk+)", "Max gap dk", "MpH"]
    for i, h in enumerate(headers, start=1):
        c = ws2.cell(row=1, column=i, value=h)
        c.font = head_font
        c.fill = fill_head
    for r, cr in enumerate(kpi.get('cranes', []), start=2):
        ws2.cell(row=r, column=1, value=cr.get('crane_assignment_id'))
        ws2.cell(row=r, column=2, value=f"{cr.get('ekipman_kod') or '—'} {cr.get('ekipman_ad') or ''}")
        ws2.cell(row=r, column=3, value=cr.get('basla') or '—')
        ws2.cell(row=r, column=4, value=cr.get('bitis') or '—')
        ws2.cell(row=r, column=5, value=cr.get('sure_saat'))
        ws2.cell(row=r, column=6, value=cr.get('hareket_sayisi'))
        ws2.cell(row=r, column=7, value=cr.get('ortalama_sure_saniye'))
        ws2.cell(row=r, column=8, value=cr.get('idle_dk_5m+'))
        ws2.cell(row=r, column=9, value=cr.get('max_gap_dk'))
        ws2.cell(row=r, column=10, value=cr.get('moves_per_hour'))
    for col_letter in "ABCDEFGHIJ":
        ws2.column_dimensions[col_letter].width = 16

    # ---- Sheet 3: Moves ----
    ws3 = wb.create_sheet("Hareketler")
    head3 = ["#", "Konteyner", "Hareket", "Slot", "Crane Id",
             "Timestamp", "Sure (sn)", "Mismatch", "Beklenen", "Notlar"]
    for i, h in enumerate(head3, start=1):
        c = ws3.cell(row=1, column=i, value=h)
        c.font = head_font
        c.fill = fill_head
    for r, m in enumerate(moves, start=2):
        ws3.cell(row=r, column=1, value=m.id)
        ws3.cell(row=r, column=2, value=m.konteyner_no)
        ws3.cell(row=r, column=3, value=m.hareket)
        ws3.cell(row=r, column=4, value=m.slot_kodu)
        ws3.cell(row=r, column=5, value=m.crane_assignment_id)
        ws3.cell(row=r, column=6, value=m.timestamp.isoformat() if m.timestamp else None)
        ws3.cell(row=r, column=7, value=m.sure_saniye)
        ws3.cell(row=r, column=8, value="EVET" if m.mismatch_baplie else "")
        ws3.cell(row=r, column=9, value=m.expected_konteyner_no or "")
        ws3.cell(row=r, column=10, value=m.notlar or "")
    for col_letter in "ABCDEFGHIJ":
        ws3.column_dimensions[col_letter].width = 14

    # ---- Sheet 4: Vardiya ----
    ws4 = wb.create_sheet("Vardiya")
    h4 = ["Vardiya", "Hareket", "Discharge", "Load", "Restow"]
    for i, h in enumerate(h4, start=1):
        c = ws4.cell(row=1, column=i, value=h)
        c.font = head_font
        c.fill = fill_head
    for r, sh in enumerate(kpi.get('vardiya', []), start=2):
        ws4.cell(row=r, column=1, value=sh.get('vardiya'))
        ws4.cell(row=r, column=2, value=sh.get('hareket'))
        ws4.cell(row=r, column=3, value=sh.get('discharge'))
        ws4.cell(row=r, column=4, value=sh.get('load'))
        ws4.cell(row=r, column=5, value=sh.get('restow'))
    for col_letter in "ABCDE":
        ws4.column_dimensions[col_letter].width = 18

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/api/vessel-calls/{call_id}/kpi/excel")
def export_call_kpi_excel(
    call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """KPI Excel raporu — KPI ozeti + vinc + hareket + vardiya sheet'leri."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    kpi = compute_call_kpi(db, call_id)
    moves = (
        db.query(ContainerMove)
        .filter(ContainerMove.vessel_call_id == call_id)
        .order_by(ContainerMove.timestamp)
        .all()
    )
    blob = _build_excel(call, kpi, moves, db)
    fn = f"KPI_{call.id}_{(call.sefer_no or 'X').replace('/', '_')}.xlsx"
    return Response(
        content=blob,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fn}"},
    )


# ============ PDF KPI ============

def _build_kpi_pdf(call: VesselCall, kpi: dict) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    )
    from reportlab.lib.enums import TA_CENTER

    s = getSampleStyleSheet()
    s.add(ParagraphStyle(name='QT', parent=s['Title'], fontSize=14, alignment=TA_CENTER, spaceAfter=8))
    s.add(ParagraphStyle(name='QH', parent=s['Heading2'], fontSize=11, spaceBefore=8, spaceAfter=4))
    s.add(ParagraphStyle(name='QS', parent=s['BodyText'], fontSize=8, leading=10))

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=15 * mm, bottomMargin=15 * mm,
        title=f"KPI {call.id}",
    )
    elems = []
    elems.append(Paragraph("OPERASYONEL KPI RAPORU", s['QT']))
    elems.append(Paragraph(
        f"<b>Sefer:</b> {kpi.get('vessel', {}).get('ad') or '—'} / "
        f"{kpi.get('sefer_no') or '—'} &nbsp;&nbsp; "
        f"<b>Durum:</b> {kpi.get('durum') or '—'}",
        s['BodyText'],
    ))
    elems.append(Spacer(1, 4 * mm))

    # Timeline
    elems.append(Paragraph("Zaman Cizelgesi", s['QH']))
    tl = kpi.get('timeline', {})
    tdata = [
        ["ETA", tl.get('eta') or '—', "ATA", tl.get('ata') or '—'],
        ["ETB", tl.get('etb') or '—', "ATB", tl.get('atb') or '—'],
        ["ETSO", tl.get('etso') or '—', "ATSO", tl.get('atso') or '—'],
        ["ETD", tl.get('etd') or '—', "ATD", tl.get('atd') or '—'],
        ["First line", tl.get('first_line') or '—', "Last line", tl.get('last_line') or '—'],
        ["Pilot bord", tl.get('pilot_on_board') or '—', "Pilot indi", tl.get('pilot_off') or '—'],
    ]
    t = Table(tdata, colWidths=[20 * mm, 60 * mm, 20 * mm, 60 * mm])
    t.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.lightgrey),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    elems.append(t)
    elems.append(Spacer(1, 5 * mm))

    # Verim
    elems.append(Paragraph("Verim Ozeti", s['QH']))
    p = kpi.get('productivity', {})
    m = kpi.get('moves', {})
    vdata = [
        ["Toplam hareket", str(m.get('total', 0)), "Discharge", str(m.get('discharge', 0))],
        ["Load", str(m.get('load', 0)), "Restow", str(m.get('restow', 0))],
        ["Op suresi (saat)", str(p.get('op_hours_gross') or '—'), "GMpH", str(p.get('gross_moves_per_hour') or '—')],
        ["Vinc sayisi", str(p.get('crane_count', 0)), "Vinc/move ort.", str(p.get('moves_per_crane_avg') or '—')],
    ]
    t = Table(vdata, colWidths=[40 * mm, 50 * mm, 30 * mm, 40 * mm])
    t.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F0F9FF')),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.lightgrey),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    elems.append(t)
    elems.append(Spacer(1, 5 * mm))

    # Cranes
    elems.append(Paragraph("Vinc Bazli", s['QH']))
    cdata = [["Vinc", "Hareket", "Sure(saat)", "MpH", "Idle(dk)", "Max gap(dk)"]]
    for cr in kpi.get('cranes', []):
        cdata.append([
            f"{cr.get('ekipman_kod') or '—'}",
            str(cr.get('hareket_sayisi') or 0),
            str(cr.get('sure_saat') or '—'),
            str(cr.get('moves_per_hour') or '—'),
            str(cr.get('idle_dk_5m+') or 0),
            str(cr.get('max_gap_dk') or 0),
        ])
    if len(cdata) == 1:
        cdata.append(["—", "Vinc atamasi yok", "", "", "", ""])
    tc = Table(cdata, colWidths=[30 * mm, 25 * mm, 25 * mm, 25 * mm, 25 * mm, 30 * mm])
    tc.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0E7490')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.lightgrey),
    ]))
    elems.append(tc)
    elems.append(Spacer(1, 5 * mm))

    # SLA
    elems.append(Paragraph("SLA Gostergeleri", s['QH']))
    sla = kpi.get('sla', {})
    sla_rows = []
    for k, v in sla.items():
        sla_rows.append([k, str(v) if v is not None else '—'])
    if sla_rows:
        ts = Table(sla_rows, colWidths=[80 * mm, 40 * mm])
        ts.setStyle(TableStyle([
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        elems.append(ts)

    def footer(canv, doc):
        canv.saveState()
        canv.setFont('Helvetica', 7)
        canv.setFillGray(0.45)
        canv.drawString(15 * mm, 8 * mm, f"Quayt — KPI #{call.id}")
        canv.drawRightString(
            A4[0] - 15 * mm, 8 * mm,
            f"Sayfa {doc.page} — {datetime.utcnow().strftime('%d.%m.%Y %H:%M')} UTC",
        )
        canv.restoreState()

    doc.build(elems, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


@router.get("/api/vessel-calls/{call_id}/kpi/pdf")
def export_call_kpi_pdf(
    call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")
    kpi = compute_call_kpi(db, call_id)
    blob = _build_kpi_pdf(call, kpi)
    fn = f"KPI_{call.id}.pdf"
    return Response(
        content=blob, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={fn}"},
    )
