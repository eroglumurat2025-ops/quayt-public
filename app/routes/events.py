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
