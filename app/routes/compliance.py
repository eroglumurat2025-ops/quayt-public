"""
Quayt — Compliance Endpoints (Faz 17)

KVKK + ISO 27001 + ISPS endpoint'leri.

Endpoints (admin-only):
  GET  /api/admin/compliance/retention-report  KVKK retention durum raporu
  POST /api/admin/compliance/retention-cleanup KVKK retention cleanup (DRY/REAL)
  GET  /api/admin/compliance/user-export/{id}  KVKK Md.11 — kullanici verisi export
  POST /api/admin/compliance/user-anonymize/{id} KVKK Md.7 — anonimlestirme
  GET  /api/admin/compliance/secret-rotation   ISO 27001 secret rotation durum
  POST /api/admin/compliance/isps-visitor      ISPS ziyaretci kayit
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import require_admin
from app.database import get_db
from app.models import User
from app.services.compliance import (
    cleanup_expired_records, export_user_data, anonymize_user,
    secret_rotation_status, isps_log_visitor, RETENTION_POLICY,
)


router = APIRouter(prefix="/api/admin/compliance", tags=["compliance"])


@router.get("/retention-policy")
def get_retention_policy(current_user: User = Depends(require_admin)):
    """KVKK veri saklama politikasi (gun cinsinden)."""
    return {
        "policy": RETENTION_POLICY,
        "kvkk_note": (
            "KVKK Md.7 — amac sona erince 6 ay; mali kayitlar "
            "VUK Md.253 ile 5 yil; ISPS audit 10 yil."
        ),
    }


@router.get("/retention-report")
def get_retention_report(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Sureleri dolan kayitlarin sayim raporu (DRY RUN — silmez)."""
    report = cleanup_expired_records(db, dry_run=True)
    return {"dry_run": True, "report": report}


class RetentionCleanupRequest(BaseModel):
    confirm: bool = Field(False, description="True olmadikca silmez (guvenlik)")


@router.post("/retention-cleanup")
def run_retention_cleanup(
    payload: RetentionCleanupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Sureleri dolan kayitlari KALICI olarak sil (KVKK uyum).

    Body: {"confirm": true}
    """
    if not payload.confirm:
        raise HTTPException(
            status_code=400,
            detail="confirm=true gerekli. Bu islem geri alinamaz.",
        )
    report = cleanup_expired_records(db, dry_run=False)
    return {"dry_run": False, "report": report, "triggered_by": current_user.kullanici_adi}


@router.get("/user-export/{user_id}")
def export_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """KVKK Md.11 — kullanici kisisel verilerini JSON olarak export et."""
    data = export_user_data(db, user_id)
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return data


class AnonymizeRequest(BaseModel):
    confirm: bool = Field(False, description="True olmadikca anonimlestirmez")
    reason: Optional[str] = Field(None, description="Neden (audit icin)")


@router.post("/user-anonymize/{user_id}")
def anonymize_user_endpoint(
    user_id: int,
    payload: AnonymizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """KVKK Md.7 — Right to be Forgotten.

    Kullanicinin PII'sini ANON-{id} ile degistirir. Kayitlar audit icin
    silinmez ama anonim olur.
    """
    if not payload.confirm:
        raise HTTPException(
            status_code=400,
            detail="confirm=true gerekli. Bu islem geri alinamaz.",
        )
    result = anonymize_user(
        db, user_id, triggered_by=current_user.kullanici_adi,
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/secret-rotation")
def get_secret_rotation_status(current_user: User = Depends(require_admin)):
    """ISO 27001 — Secret rotation hatirlatici."""
    return secret_rotation_status()


class IspsVisitorRequest(BaseModel):
    visitor_name: str
    visitor_id_no: str
    purpose: str
    company: Optional[str] = None


@router.post("/isps-visitor")
def log_isps_visitor(
    payload: IspsVisitorRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """ISPS Code — Liman ziyaretcisi kaydi."""
    return isps_log_visitor(
        db,
        visitor_name=payload.visitor_name,
        visitor_id_no=payload.visitor_id_no,
        purpose=payload.purpose,
        company=payload.company,
        triggered_by=current_user.kullanici_adi,
        tenant_id=current_user.tenant_id,
    )
