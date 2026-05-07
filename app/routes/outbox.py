"""
Quayt — Outbox Yonetim Endpoints (Faz 18)
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.auth import require_admin
from app.database import get_db
from app.models import User, OutboxMessage
from app.services.outbox_dispatcher import dispatch_pending


router = APIRouter(prefix="/api/admin/outbox", tags=["outbox"])


@router.get("")
def list_messages(
    status: str = Query(None, pattern="^(pending|sending|sent|failed|cancelled)$"),
    target: str = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Outbox mesajlarini listele."""
    q = db.query(OutboxMessage).filter(
        OutboxMessage.tenant_id == current_user.tenant_id,
    )
    if status:
        q = q.filter(OutboxMessage.status == status)
    if target:
        q = q.filter(OutboxMessage.target == target)
    rows = q.order_by(desc(OutboxMessage.created_at)).limit(limit).all()

    return [
        {
            "id": m.id,
            "target": m.target,
            "message_type": m.message_type,
            "status": m.status,
            "retry_count": m.retry_count,
            "max_retries": m.max_retries,
            "next_attempt_at": m.next_attempt_at.isoformat() if m.next_attempt_at else None,
            "last_error": m.last_error,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "sent_at": m.sent_at.isoformat() if m.sent_at else None,
        }
        for m in rows
    ]


@router.get("/stats")
def stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Outbox istatistikleri."""
    from sqlalchemy import func
    rows = (
        db.query(OutboxMessage.status, func.count(OutboxMessage.id))
        .filter(OutboxMessage.tenant_id == current_user.tenant_id)
        .group_by(OutboxMessage.status)
        .all()
    )
    counts = dict(rows)
    return {
        "by_status": counts,
        "total": sum(counts.values()) if counts else 0,
    }


@router.post("/dispatch")
def trigger_dispatch(
    batch_size: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Manuel dispatcher tetikle (normalde cron'dan calisir)."""
    return dispatch_pending(db, batch_size=batch_size)


@router.post("/{msg_id}/retry")
def retry_failed(
    msg_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Failed mesaji yeniden kuyruga al (retry counter resetle)."""
    msg = db.query(OutboxMessage).filter(
        OutboxMessage.id == msg_id,
        OutboxMessage.tenant_id == current_user.tenant_id,
    ).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Mesaj bulunamadi")
    if msg.status != "failed":
        raise HTTPException(
            status_code=400,
            detail=f"Sadece 'failed' mesaj retry edilebilir (su anki: {msg.status})",
        )
    msg.status = "pending"
    msg.retry_count = 0
    msg.next_attempt_at = None
    msg.last_error = None
    db.commit()
    return {"id": msg.id, "status": msg.status, "retry_count": 0}


@router.post("/{msg_id}/cancel")
def cancel_message(
    msg_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Bekleyen mesaji iptal et."""
    msg = db.query(OutboxMessage).filter(
        OutboxMessage.id == msg_id,
        OutboxMessage.tenant_id == current_user.tenant_id,
    ).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Mesaj bulunamadi")
    if msg.status not in ("pending", "failed"):
        raise HTTPException(
            status_code=400,
            detail="Sadece pending/failed iptal edilebilir",
        )
    msg.status = "cancelled"
    db.commit()
    return {"id": msg.id, "status": msg.status}
