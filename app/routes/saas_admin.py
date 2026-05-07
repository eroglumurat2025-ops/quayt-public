"""
Quayt — SaaS Admin Endpoints (Faz 21)

Plan tier, tenant onboarding, white-label, i18n.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import require_admin, get_current_user, hash_password
from app.database import get_db
from app.models import User, Tenant
from app.services.plan_tier import (
    PLAN_FEATURES, PLAN_PRICING, get_plan_summary, upgrade_plan, all_plans_info,
)
from app.services.i18n import all_languages, get_translations


router = APIRouter(prefix="/api/saas", tags=["saas"])


# ============ Plans / Pricing ============


@router.get("/plans")
def list_plans():
    """Tum plan tanimi (public — pricing sayfasi)."""
    return all_plans_info()


@router.get("/my-plan")
def my_plan(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kullanicinin tenant plan ozeti."""
    return get_plan_summary(db, current_user.tenant_id)


# ============ Tenant Management (admin only) ============


class UpgradePlanRequest(BaseModel):
    new_plan: str = Field(..., pattern="^(free|pro|enterprise)$")


@router.post("/tenants/{tenant_id}/upgrade")
def admin_upgrade_plan(
    tenant_id: int,
    payload: UpgradePlanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tenant plan'ini degistir (admin only)."""
    result = upgrade_plan(db, tenant_id, payload.new_plan)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


class WhiteLabelRequest(BaseModel):
    logo_url: Optional[str] = None
    primary_color: Optional[str] = Field(None, pattern="^#[0-9a-fA-F]{6}$")


@router.post("/tenants/{tenant_id}/white-label")
def update_white_label(
    tenant_id: int,
    payload: WhiteLabelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """White-label ayarlarini guncelle (sadece enterprise plan)."""
    from app.services.plan_tier import can_use
    if not can_use(db, tenant_id, "white_label"):
        raise HTTPException(
            status_code=402,  # Payment Required
            detail="White-label ozelligi sadece enterprise plan'da var",
        )
    t = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tenant bulunamadi")
    if payload.logo_url is not None:
        t.logo_url = payload.logo_url
    if payload.primary_color is not None:
        t.primary_color = payload.primary_color
    db.commit()
    return {"tenant_id": t.id, "logo_url": t.logo_url, "primary_color": t.primary_color}


# ============ Onboarding Wizard ============


class OnboardingRequest(BaseModel):
    tenant_slug: str = Field(..., pattern="^[a-z0-9-]+$", min_length=3, max_length=60)
    tenant_ad: str = Field(..., min_length=2, max_length=200)
    plan: str = Field("free", pattern="^(free|pro|enterprise)$")
    iletisim_eposta: str
    iletisim_kisi: Optional[str] = None
    iletisim_telefon: Optional[str] = None
    admin_kullanici_adi: str = Field(..., min_length=3, max_length=50)
    admin_parola: str = Field(..., min_length=8)
    admin_ad_soyad: Optional[str] = None


@router.post("/onboard", status_code=201)
def onboard_new_tenant(
    payload: OnboardingRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Yeni tenant olustur + ilk admin kullanici (Faz 21.1)."""
    # Slug benzersiz mi?
    existing = db.query(Tenant).filter(Tenant.slug == payload.tenant_slug).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"'{payload.tenant_slug}' slug zaten kullanimda",
        )

    # Admin kullanici uniqueness (yeni tenant icinde)
    # (default tenant_id=1'e gore degil, yeni tenant icinde)

    # Tenant olustur
    trial_bitis = (
        datetime.now(timezone.utc) + timedelta(days=30)
        if payload.plan == "free" else None
    )
    tenant = Tenant(
        slug=payload.tenant_slug,
        ad=payload.tenant_ad,
        plan=payload.plan,
        aktif=True,
        trial_bitis=trial_bitis,
        iletisim_eposta=payload.iletisim_eposta,
        iletisim_kisi=payload.iletisim_kisi,
        iletisim_telefon=payload.iletisim_telefon,
    )
    db.add(tenant)
    db.flush()  # tenant.id alinabilsin

    # Ilk admin kullaniciyi olustur
    admin = User(
        tenant_id=tenant.id,
        kullanici_adi=payload.admin_kullanici_adi,
        ad_soyad=payload.admin_ad_soyad,
        eposta=payload.iletisim_eposta,
        rol="admin",
        parola_hash=hash_password(payload.admin_parola),
        aktif=True,
    )
    db.add(admin)
    db.commit()

    return {
        "tenant_id": tenant.id,
        "tenant_slug": tenant.slug,
        "tenant_ad": tenant.ad,
        "plan": tenant.plan,
        "trial_bitis": tenant.trial_bitis.isoformat() if tenant.trial_bitis else None,
        "admin_kullanici_adi": admin.kullanici_adi,
        "admin_user_id": admin.id,
        "next_steps": [
            "Admin kullanici ile sisteme login olun",
            "Iletisim bilgilerini gunceleyin (Tenant ayarlari)",
            "Ilk gemi/musteri kayitlarini olusturun",
        ],
    }


# ============ i18n ============


@router.get("/languages")
def list_languages():
    """Mevcut dilleri listele (UI dropdown icin)."""
    return all_languages()


@router.get("/translations/{lang}")
def translations(lang: str):
    """Belirtilen dil icin tum ceviri sozlugunu dondur."""
    return get_translations(lang)
