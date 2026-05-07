"""
Quayt — Sektor Raporlari Endpoints (Faz 22)

Hazir gumruk + sektor sablonlari + custom BI exports.
NOT: Mevcut routes/reports.py finans/operasyon raporlarini icerir.
Bu modul Faz 22 sektor (gumruk/GTHB) sablonlarina odaklanir.
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import Response, JSONResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.models import User
from app.services.report_builder import (
    report_gumruk_konteyner, report_gumruk_yuk,
    report_sektor_aylik, report_acente_summary,
    to_csv, to_json,
)


router = APIRouter(prefix="/api/sector-reports", tags=["sector-reports"])


def _parse_date(s: str) -> datetime:
    """ISO date string -> datetime (UTC)."""
    if "T" not in s:
        s = s + "T00:00:00Z"
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _format_response(data, fmt: str, filename_prefix: str):
    if fmt == "csv":
        if isinstance(data, dict):
            data = [data]
        csv_str = to_csv(data)
        filename = f"{filename_prefix}_{datetime.now().strftime('%Y%m%d')}.csv"
        return Response(
            content=csv_str.encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return JSONResponse(content=data)


@router.get("/templates")
def list_templates():
    """Mevcut hazir sektor rapor sablonlari."""
    return [
        {
            "key": "gumruk_konteyner",
            "name": "Gumruk — Konteyner Hareket Dokumu",
            "description": "Gate-in/out kayitlari + konteyner detay (tarih araligi)",
            "params": ["baslangic", "bitis", "format"],
        },
        {
            "key": "gumruk_yuk",
            "name": "Gumruk — Yuk/BL Dokumu",
            "description": "BL bazli yuk + manifesto + yukleyici/alici",
            "params": ["baslangic", "bitis", "format"],
        },
        {
            "key": "sektor_aylik",
            "name": "Sektor — Aylik Istatistik",
            "description": "Sefer + gate + tahakkuk aylik sayim",
            "params": ["yil", "ay"],
        },
        {
            "key": "acente_summary",
            "name": "Acente — Operasyon Ozeti",
            "description": "Acente bazli tahakkuk + fatura sayim",
            "params": ["baslangic", "bitis", "format"],
        },
    ]


@router.get("/gumruk-konteyner")
def gumruk_konteyner(
    baslangic: str = Query(..., description="ISO date YYYY-MM-DD"),
    bitis: str = Query(..., description="ISO date YYYY-MM-DD"),
    format: str = Query("json", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gumruk konteyner hareket dokumu (CSV ya da JSON)."""
    try:
        b = _parse_date(baslangic)
        e = _parse_date(bitis)
    except Exception as ex:
        raise HTTPException(status_code=400, detail=f"Tarih hatali: {ex}")

    rows = report_gumruk_konteyner(db, b, e, tenant_id=current_user.tenant_id)
    return _format_response(rows, format, "gumruk_konteyner")


@router.get("/gumruk-yuk")
def gumruk_yuk(
    baslangic: str = Query(...),
    bitis: str = Query(...),
    format: str = Query("json", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gumruk BL/yuk dokumu."""
    b = _parse_date(baslangic)
    e = _parse_date(bitis)
    rows = report_gumruk_yuk(db, b, e, tenant_id=current_user.tenant_id)
    return _format_response(rows, format, "gumruk_yuk")


@router.get("/sektor-aylik")
def sektor_aylik(
    yil: int = Query(..., ge=2020, le=2050),
    ay: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Aylik sektor istatistik."""
    return report_sektor_aylik(db, yil, ay, tenant_id=current_user.tenant_id)


@router.get("/acente-summary")
def acente_summary(
    baslangic: str = Query(...),
    bitis: str = Query(...),
    format: str = Query("json", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Acente bazli ozet — admin only."""
    b = _parse_date(baslangic)
    e = _parse_date(bitis)
    rows = report_acente_summary(db, b, e, tenant_id=current_user.tenant_id)
    return _format_response(rows, format, "acente_summary")
