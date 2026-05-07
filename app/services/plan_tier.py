"""
Quayt — SaaS Plan Tier (Faz 21)

Plan bazli ozellik kapilari (feature gating).

Planlar:
  free        — 30 gun trial, 1 kullanici, 100 kayit, basic ozellikler
  pro         — aylik abonelik, 10 kullanici, sinirsiz kayit, gelismis
  enterprise  — ozel anlasma, sinirsiz, white-label, custom domain
"""
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Tenant


# Feature flag matrisi
PLAN_FEATURES = {
    "free": {
        "max_users": 1,
        "max_records": 100,            # konteyner/sefer toplam
        "max_vessels": 5,
        "max_containers_per_month": 100,
        "ai_predictions": False,        # ETA, yard suggest, vs.
        "edi_erp_outbox": False,
        "advanced_reports": False,
        "white_label": False,
        "push_notifications": False,
        "api_access": False,
        "support": "community",
    },
    "pro": {
        "max_users": 10,
        "max_records": -1,              # sinirsiz
        "max_vessels": -1,
        "max_containers_per_month": -1,
        "ai_predictions": True,
        "edi_erp_outbox": True,
        "advanced_reports": True,
        "white_label": False,
        "push_notifications": True,
        "api_access": True,
        "support": "email",
    },
    "enterprise": {
        "max_users": -1,
        "max_records": -1,
        "max_vessels": -1,
        "max_containers_per_month": -1,
        "ai_predictions": True,
        "edi_erp_outbox": True,
        "advanced_reports": True,
        "white_label": True,            # logo + renk + custom domain
        "push_notifications": True,
        "api_access": True,
        "support": "dedicated",
    },
}


# Aylik fiyat (TL) — yaklasik
PLAN_PRICING = {
    "free": {"monthly_try": 0, "currency": "TRY"},
    "pro": {"monthly_try": 4900, "currency": "TRY"},
    "enterprise": {"monthly_try": None, "note": "ozel teklif"},
}


def get_tenant_plan(db: Session, tenant_id: int) -> Optional[str]:
    """Tenant'in mevcut plan'ini dondur."""
    t = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    return t.plan if t else None


def can_use(db: Session, tenant_id: int, feature: str) -> bool:
    """Tenant verilen ozelligi kullanabilir mi?

    Ornek:
        if not can_use(db, tid, 'ai_predictions'):
            raise HTTPException(403, "AI ozelligi pro plan gerektiriyor")
    """
    plan = get_tenant_plan(db, tenant_id) or "free"
    features = PLAN_FEATURES.get(plan, PLAN_FEATURES["free"])
    val = features.get(feature, False)
    # int (limit) veya bool — bool'a normalize
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        # -1 = unlimited, 0 = yok, >0 = limit var (specific check ayrica)
        return val != 0
    return False


def get_limit(db: Session, tenant_id: int, limit_name: str) -> int:
    """Plan limitini dondur. -1 = sinirsiz."""
    plan = get_tenant_plan(db, tenant_id) or "free"
    features = PLAN_FEATURES.get(plan, PLAN_FEATURES["free"])
    val = features.get(limit_name)
    if not isinstance(val, int):
        return 0
    return val


def get_plan_summary(db: Session, tenant_id: int) -> dict:
    """Tenant'in plan ozeti — UI'da gosterim icin."""
    t = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not t:
        return {"error": "Tenant bulunamadi"}

    plan = t.plan or "free"
    return {
        "tenant_id": t.id,
        "tenant_name": t.ad,
        "plan": plan,
        "plan_name": plan.upper(),
        "features": PLAN_FEATURES.get(plan, {}),
        "pricing": PLAN_PRICING.get(plan, {}),
        "trial_bitis": t.trial_bitis.isoformat() if t.trial_bitis else None,
        "abonelik_bitis": t.abonelik_bitis.isoformat() if t.abonelik_bitis else None,
        "branding": {
            "logo_url": t.logo_url,
            "primary_color": t.primary_color,
        },
    }


def upgrade_plan(db: Session, tenant_id: int, new_plan: str) -> dict:
    """Plan'i degistir (admin operation)."""
    if new_plan not in PLAN_FEATURES:
        return {"error": f"Gecersiz plan: {new_plan}"}

    t = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not t:
        return {"error": "Tenant bulunamadi"}

    old_plan = t.plan
    t.plan = new_plan
    db.commit()

    return {
        "tenant_id": tenant_id,
        "old_plan": old_plan,
        "new_plan": new_plan,
        "success": True,
    }


def all_plans_info() -> dict:
    """Tum planlari + ozet — pricing sayfasi."""
    return {
        plan: {
            "features": PLAN_FEATURES[plan],
            "pricing": PLAN_PRICING[plan],
        }
        for plan in PLAN_FEATURES.keys()
    }
