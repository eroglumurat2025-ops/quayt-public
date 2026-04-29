"""
Quayt - SaaS endpoints (Faz 4)

Public endpoints — login gerektirmez.
  GET  /landing       — pazarlama sayfası
  GET  /about         — marka, hakkımızda
  GET  /demo          — demo istek formu
  POST /api/saas/demo-request    — lead capture
  POST /api/saas/sign-up         — yeni tenant + admin user (trial)

Admin endpoints (login gerektirir):
  GET  /api/saas/tenants  — tüm tenant'ları listele
  GET  /api/saas/leads    — demo istekleri
"""

import re
from datetime import datetime, timedelta
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from fastapi import Request
from app.auth import hash_password, require_admin
from app.database import get_db
from app.events import record_event
from app.models import Tenant, DemoRequest, User
from app.notifications import email as mail
from app.rate_limit import limiter


router = APIRouter(prefix="/api/saas", tags=["saas"])


# ============================================================
# Schemas
# ============================================================

class DemoRequestIn(BaseModel):
    ad_soyad: str = Field(..., min_length=2, max_length=120)
    firma: Optional[str] = Field(None, max_length=200)
    eposta: str = Field(..., max_length=200)
    telefon: Optional[str] = Field(None, max_length=30)
    liman: Optional[str] = Field(None, max_length=120)
    mesaj: Optional[str] = Field(None, max_length=2000)

    @field_validator("eposta")
    @classmethod
    def validate_email(cls, v):
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("Gecerli e-posta degil")
        return v.lower().strip()


class SignUpIn(BaseModel):
    """Yeni tenant + ilk admin kullanici."""
    tenant_ad: str = Field(..., min_length=2, max_length=200)
    slug: str = Field(..., min_length=3, max_length=60)
    admin_kullanici_adi: str = Field(..., min_length=3, max_length=50)
    admin_eposta: str = Field(..., max_length=200)
    admin_parola: str = Field(..., min_length=8, max_length=200)
    admin_ad_soyad: Optional[str] = Field(None, max_length=120)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v):
        if not re.match(r"^[a-z0-9][a-z0-9-]*[a-z0-9]$", v):
            raise ValueError("Slug sadece kucuk harf, rakam, tire icerebilir")
        return v


# ============================================================
# Public endpoints
# ============================================================

@router.post("/demo-request", status_code=201)
@limiter.limit("5/hour")
def create_demo_request(request: Request, payload: DemoRequestIn, db: Session = Depends(get_db)):
    """Public — login gerektirmez. Lead capture."""
    dr = DemoRequest(
        ad_soyad=payload.ad_soyad.strip(),
        firma=(payload.firma or "").strip() or None,
        eposta=payload.eposta,
        telefon=(payload.telefon or "").strip() or None,
        liman=(payload.liman or "").strip() or None,
        mesaj=(payload.mesaj or "").strip() or None,
        durum="yeni",
    )
    db.add(dr)
    db.flush()

    # Audit log
    record_event(
        db, "saas.demo_request",
        f"Demo istegi: {payload.ad_soyad} ({payload.firma or '-'}) — {payload.eposta}",
        seviye="info", entity_tipi="demo_request", entity_id=dr.id,
        detaylar={"firma": payload.firma, "liman": payload.liman},
    )

    # Admin'e bildirim e-postası
    mail.send_email(
        db, sablon="demo_request_received",
        alici=mail.EMAIL_ADMIN,
        context={
            "ad_soyad": payload.ad_soyad, "firma": payload.firma or "-",
            "eposta": payload.eposta, "telefon": payload.telefon or "-",
            "liman": payload.liman or "-", "mesaj": payload.mesaj or "-",
        },
        entity_tipi="demo_request", entity_id=dr.id,
    )

    db.commit()

    return {
        "ok": True, "id": dr.id,
        "mesaj": "Demo isteğin alındı. En kısa sürede iletişime geçeceğiz.",
    }


@router.post("/sign-up", status_code=201)
@limiter.limit("3/hour")
def sign_up(request: Request, payload: SignUpIn, db: Session = Depends(get_db)):
    """
    Yeni tenant + ilk admin kullanici olusturur. 30 gun free trial.
    Public — login gerektirmez.
    """
    # Slug + kullanici adi unique mi?
    if db.query(Tenant).filter(Tenant.slug == payload.slug).first():
        raise HTTPException(409, f"Slug zaten kullanimda: {payload.slug}")

    if db.query(User).filter(User.kullanici_adi == payload.admin_kullanici_adi).first():
        raise HTTPException(409, f"Kullanici adi zaten kullanimda: {payload.admin_kullanici_adi}")

    # E-posta tenant icinde unique (UniqueConstraint("tenant_id","eposta"))
    # Tenant yeni oldugu icin global kontrole gerek yok

    # Tenant
    tenant = Tenant(
        slug=payload.slug,
        ad=payload.tenant_ad,
        plan="free",
        aktif=True,
        trial_bitis=now_utc() + timedelta(days=30),
        iletisim_eposta=payload.admin_eposta,
        iletisim_kisi=payload.admin_ad_soyad or payload.admin_kullanici_adi,
    )
    db.add(tenant)
    db.flush()

    # Admin user
    user = User(
        tenant_id=tenant.id,
        kullanici_adi=payload.admin_kullanici_adi,
        eposta=payload.admin_eposta,
        ad_soyad=payload.admin_ad_soyad,
        parola_hash=hash_password(payload.admin_parola),
        rol="admin",
        aktif=True,
    )
    db.add(user)
    db.flush()

    record_event(
        db, "saas.tenant_signup",
        f"Yeni tenant: {tenant.slug} ({tenant.ad}) — admin {user.kullanici_adi}",
        seviye="success",
        entity_tipi="tenant", entity_id=tenant.id,
        kullanici=user.kullanici_adi,
        detaylar={"plan": "free", "trial_bitis": tenant.trial_bitis.isoformat()},
    )

    # Hoşgeldin e-postası
    mail.send_email(
        db, sablon="tenant_signup",
        alici=user.eposta,
        context={
            "ad_soyad": user.ad_soyad or user.kullanici_adi,
            "tenant_ad": tenant.ad, "slug": tenant.slug,
            "trial_bitis": tenant.trial_bitis.strftime("%d.%m.%Y"),
        },
        entity_tipi="tenant", entity_id=tenant.id,
    )

    db.commit()

    return {
        "ok": True,
        "tenant_id": tenant.id,
        "tenant_slug": tenant.slug,
        "admin_kullanici_adi": user.kullanici_adi,
        "trial_bitis": tenant.trial_bitis.isoformat(),
        "mesaj": f"Hosgeldin {tenant.ad}! 30 gunluk trial baslatildi. /login uzerinden giris yapabilirsiniz.",
    }


# ============================================================
# Admin endpoints
# ============================================================

@router.get("/tenants")
def list_tenants(
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    """Tum tenant'lari listele (sadece admin)."""
    rows = db.query(Tenant).order_by(Tenant.created_at.desc()).all()
    return [
        {
            "id": t.id, "slug": t.slug, "ad": t.ad,
            "plan": t.plan, "aktif": t.aktif,
            "trial_bitis": t.trial_bitis.isoformat() if t.trial_bitis else None,
            "abonelik_bitis": t.abonelik_bitis.isoformat() if t.abonelik_bitis else None,
            "created_at": t.created_at.isoformat(),
            "iletisim_eposta": t.iletisim_eposta,
            "iletisim_kisi": t.iletisim_kisi,
        }
        for t in rows
    ]


@router.get("/leads")
def list_leads(
    durum: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    """Demo istekleri (lead) — durum filtreli."""
    q = db.query(DemoRequest).order_by(DemoRequest.created_at.desc())
    if durum:
        q = q.filter(DemoRequest.durum == durum)
    rows = q.limit(500).all()
    return [
        {
            "id": d.id,
            "ad_soyad": d.ad_soyad, "firma": d.firma,
            "eposta": d.eposta, "telefon": d.telefon,
            "liman": d.liman, "mesaj": d.mesaj,
            "durum": d.durum, "tenant_id": d.tenant_id,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]


@router.put("/leads/{lead_id}/durum")
def update_lead_status(
    lead_id: int,
    durum: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_admin),
):
    if durum not in ("yeni", "iletisim", "demo_yapildi", "satildi", "kayip"):
        raise HTTPException(400, f"Gecersiz durum: {durum}")
    d = db.query(DemoRequest).filter(DemoRequest.id == lead_id).first()
    if not d:
        raise HTTPException(404, "Lead bulunamadi")
    d.durum = durum
    db.commit()
    return {"ok": True, "id": lead_id, "durum": durum}
