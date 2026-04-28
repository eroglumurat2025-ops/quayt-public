"""
Quayt - Notifications API

Admin endpoint:
  GET /api/notifications/email-status  - adapter durumu
  GET /api/notifications/email-logs    - gönderilen e-postalar
  POST /api/notifications/test-email   - test e-posta gönder
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_admin
from app.database import get_db
from app.models import EmailLog
from app.notifications import email as mail


router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("/email-status")
def email_status():
    return mail.email_status()


@router.get("/email-logs")
def email_logs(
    durum: Optional[str] = None,
    sablon: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    q = db.query(EmailLog).order_by(EmailLog.olusturulma.desc())
    if durum:
        q = q.filter(EmailLog.durum == durum)
    if sablon:
        q = q.filter(EmailLog.sablon == sablon)
    rows = q.limit(min(limit, 500)).all()
    return [
        {
            "id": r.id,
            "alici": r.alici, "cc": r.cc,
            "konu": r.konu, "sablon": r.sablon,
            "durum": r.durum, "hata": r.hata_mesaji,
            "provider": r.provider,
            "olusturulma": r.olusturulma.isoformat(),
            "gonderim_zamani": r.gonderim_zamani.isoformat() if r.gonderim_zamani else None,
        }
        for r in rows
    ]


class TestEmailIn(BaseModel):
    alici: str
    sablon: str = "tenant_signup"


@router.post("/test-email")
def test_email(
    payload: TestEmailIn,
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    """Test e-posta — admin için debug aracı."""
    if payload.sablon not in mail.TEMPLATES:
        raise HTTPException(400, f"Bilinmeyen sablon: {payload.sablon}. "
                                  f"Gecerli: {list(mail.TEMPLATES.keys())}")
    log = mail.send_email(
        db, sablon=payload.sablon, alici=payload.alici,
        context={
            "ad_soyad": "Test Kullanici", "firma": "Test Firma",
            "eposta": payload.alici, "telefon": "0532 000 00 00",
            "liman": "Test Liman", "mesaj": "Test mesaj",
            "tenant_ad": "Test Tenant", "slug": "test",
            "trial_bitis": "2026-12-31",
            "gun": 5,
            "fatura_no": "TEST-0001", "musteri": "Test AS",
            "tutar": "1234.56", "hata": "Test hatasi",
            "ref_no": "TEST-CALC-001", "gemi": "MS TEST",
        },
        entity_tipi="test", entity_id=0,
    )
    db.commit()
    return {
        "ok": True,
        "log_id": log.id,
        "durum": log.durum,
        "provider": log.provider,
        "hata": log.hata_mesaji,
    }
