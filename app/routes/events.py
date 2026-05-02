"""
Quayt - Event Stream API
Faz 2B.6: real-time SSE endpoint + son event'ler.

Endpoints:
    GET /api/events            son N event'i listele (timeline icin)
    GET /api/events/stream     SSE: yeni event'ler real-time akar
"""

import asyncio
import json
from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.auth import get_current_user
from app.events import subscribe, unsubscribe, sse_format
from app.models import EventLog, User


router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("")
def list_events(
    tip: Optional[str] = None,
    seviye: Optional[str] = None,
    kullanici: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Event timeline (filtreli)."""
    q = db.query(EventLog)
    if tip:
        # Wildcard '*' destegi: 'yard.*' -> yard.* ile baslayanlar
        if tip.endswith("*"):
            q = q.filter(EventLog.tip.like(tip[:-1] + "%"))
        else:
            q = q.filter(EventLog.tip == tip)
    if seviye:
        q = q.filter(EventLog.seviye == seviye)
    if kullanici:
        q = q.filter(EventLog.kullanici == kullanici)

    rows = q.order_by(desc(EventLog.zaman)).limit(limit).all()
    return [
        {
            "id": ev.id,
            "tip": ev.tip,
            "mesaj": ev.mesaj,
            "entity_tipi": ev.entity_tipi,
            "entity_id": ev.entity_id,
            "detaylar": ev.detaylar or {},
            "kullanici": ev.kullanici,
            "seviye": ev.seviye,
            "zaman": ev.zaman.isoformat(),
        }
        for ev in rows
    ]


@router.get("/stream")
async def event_stream(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """
    Server-Sent Events endpoint. Yeni event'ler aninda push edilir.
    Browser'da `new EventSource('/api/events/stream')` ile dinlenir.

    Connection acik kaldigi surece subscriber kuyrugundan event'ler okunur.
    Client kapanirsa unsubscribe.
    """
    queue = await subscribe()

    async def event_generator():
        try:
            # Initial 'hello' event - connection acik confirmation
            yield f"event: hello\ndata: {json.dumps({'msg': 'connected', 'time': now_utc().isoformat()})}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    # 30sn timeout - heartbeat icin
                    payload = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield await sse_format(payload)
                except asyncio.TimeoutError:
                    # Heartbeat ping
                    yield ":ping\n\n"
        finally:
            unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # nginx/Caddy buffering disable
            "Connection": "keep-alive",
        },
    )


@router.get("/search")
def search_events(
    q: Optional[str] = None,
    tip: Optional[str] = None,
    seviye: Optional[str] = None,
    kullanici: Optional[str] = None,
    entity_tipi: Optional[str] = None,
    entity_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Audit log full-text search (Faz 9d).

    - q: mesaj icinde substring (case-insensitive)
    - tip: 'yard.*' wildcard destekli
    - date_from/to: ISO datetime
    - entity_tipi + entity_id: belirli entity'nin tum auditi
    """
    from datetime import datetime as _dt

    qb = db.query(EventLog)
    if q:
        qb = qb.filter(EventLog.mesaj.ilike(f"%{q}%"))
    if tip:
        if tip.endswith("*"):
            qb = qb.filter(EventLog.tip.like(tip[:-1] + "%"))
        else:
            qb = qb.filter(EventLog.tip == tip)
    if seviye:
        qb = qb.filter(EventLog.seviye == seviye)
    if kullanici:
        qb = qb.filter(EventLog.kullanici.ilike(f"%{kullanici}%"))
    if entity_tipi:
        qb = qb.filter(EventLog.entity_tipi == entity_tipi)
    if entity_id is not None:
        qb = qb.filter(EventLog.entity_id == entity_id)
    if date_from:
        try:
            qb = qb.filter(EventLog.zaman >= _dt.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            qb = qb.filter(EventLog.zaman <= _dt.fromisoformat(date_to))
        except ValueError:
            pass

    # Toplam sayim (sayfalama icin)
    from sqlalchemy import func as _f
    total = qb.with_entities(_f.count(EventLog.id)).scalar() or 0

    rows = (
        qb.order_by(desc(EventLog.zaman))
        .offset(offset)
        .limit(min(limit, 500))
        .all()
    )
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [
            {
                "id": ev.id,
                "tip": ev.tip,
                "mesaj": ev.mesaj,
                "entity_tipi": ev.entity_tipi,
                "entity_id": ev.entity_id,
                "detaylar": ev.detaylar or {},
                "kullanici": ev.kullanici,
                "seviye": ev.seviye,
                "zaman": ev.zaman.isoformat(),
            }
            for ev in rows
        ],
    }


@router.get("/stats")
def event_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Event istatistikleri (24sa)."""
    from sqlalchemy import func
    from datetime import timedelta

    cutoff = now_utc() - timedelta(days=1)
    rows = (
        db.query(EventLog.tip, func.count(EventLog.id).label("adet"))
        .filter(EventLog.zaman >= cutoff)
        .group_by(EventLog.tip)
        .order_by(desc("adet"))
        .all()
    )
    from app.events import subscriber_count
    return {
        "son_24sa": [{"tip": t, "adet": n} for t, n in rows],
        "aktif_subscriber": subscriber_count(),
    }
