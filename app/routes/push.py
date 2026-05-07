"""
Quayt — Web Push Subscription Endpoints (Faz 19)
"""
from typing import Optional

from fastapi import APIRouter, Depends, Request, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from app.auth import get_current_user
from app.database import get_db
from app.models import User, PushSubscription


router = APIRouter(prefix="/api/push", tags=["push"])


class SubscribeRequest(BaseModel):
    endpoint: str
    p256dh_key: str
    auth_key: str
    cihaz_ad: Optional[str] = None


@router.post("/subscribe")
def subscribe(
    payload: SubscribeRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cihaz Web Push abonelig olustur."""
    # Mevcut endpoint var mi? (idempotent)
    existing = db.query(PushSubscription).filter(
        PushSubscription.endpoint == payload.endpoint,
    ).first()

    user_agent = request.headers.get("user-agent", "")[:500]

    if existing:
        # Update aktif + key (rotate olmus olabilir)
        existing.user_id = current_user.id
        existing.tenant_id = current_user.tenant_id
        existing.p256dh_key = payload.p256dh_key
        existing.auth_key = payload.auth_key
        existing.user_agent = user_agent
        existing.cihaz_ad = payload.cihaz_ad
        existing.aktif = True
        existing.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return {"id": existing.id, "updated": True}

    sub = PushSubscription(
        user_id=current_user.id,
        tenant_id=current_user.tenant_id,
        endpoint=payload.endpoint,
        p256dh_key=payload.p256dh_key,
        auth_key=payload.auth_key,
        user_agent=user_agent,
        cihaz_ad=payload.cihaz_ad,
        aktif=True,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return {"id": sub.id, "created": True}


@router.delete("/subscribe/{sub_id}")
def unsubscribe(
    sub_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Abonelig sil."""
    sub = db.query(PushSubscription).filter(
        PushSubscription.id == sub_id,
        PushSubscription.user_id == current_user.id,
    ).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Abonelik bulunamadi")
    db.delete(sub)
    db.commit()
    return {"deleted": True}


@router.get("/subscribers")
def list_my_subscribers(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kullanicinin tum kayitli cihazlarini listele."""
    subs = db.query(PushSubscription).filter(
        PushSubscription.user_id == current_user.id,
        PushSubscription.aktif == True,  # noqa: E712
    ).all()
    return [
        {
            "id": s.id,
            "cihaz_ad": s.cihaz_ad,
            "user_agent": s.user_agent[:100] if s.user_agent else None,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "last_used_at": s.last_used_at.isoformat() if s.last_used_at else None,
        }
        for s in subs
    ]


@router.get("/vapid-public-key")
def get_vapid_public_key():
    """VAPID public key — frontend abonelik olustururken kullanir.

    Production'da env: VAPID_PUBLIC_KEY. Yoksa client'a 'configured: false' don.
    """
    import os
    key = os.environ.get("VAPID_PUBLIC_KEY")
    return {
        "public_key": key,
        "configured": bool(key),
        "note": "VAPID kurmak icin: VAPID_PUBLIC_KEY + VAPID_PRIVATE_KEY env (web-push paketi)" if not key else None,
    }
