"""
Quayt - Event Bus + Recorder
Faz 2B.6: in-memory pub/sub for real-time event streaming.

Kullanim:
    from app.events import record_event

    record_event(
        db,
        tip="yard.assignment_created",
        mesaj=f"Konteyner {cont_no} -> slot {slot_kod} yerlestirildi",
        entity_tipi="yard_slot", entity_id=slot.id,
        kullanici=user.kullanici_adi,
        seviye="info",
        detaylar={"slot_kod": slot.kod, "container_no": cont_no},
    )

Bus subscriber'lar (SSE clients) yeni event'i anında alir.

Ileride Redis Pub/Sub'a tasinabilir; arayuz aynidir.
"""

import asyncio
import json
from datetime import datetime
from typing import Optional, Any
from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

from app.models import EventLog


# Tum aktif SSE subscriber'lari (asyncio Queue'lar)
_subscribers: list[asyncio.Queue] = []

# Outbox pattern key — session.info'da pending broadcast event'lerini tutar
_PENDING_KEY = "_pending_event_broadcasts"


def _serialize(ev: EventLog) -> dict:
    return {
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


def record_event(
    db: Session,
    tip: str,
    mesaj: str,
    *,
    entity_tipi: Optional[str] = None,
    entity_id: Optional[int] = None,
    kullanici: Optional[str] = None,
    seviye: str = "info",
    detaylar: Optional[dict[str, Any]] = None,
) -> EventLog:
    """
    Outbox pattern: DB'ye event yazar, broadcast'i COMMIT'ten sonra yapar.

    Onceki davranis: db.flush() + immediate broadcast — outer transaction
    rollback edilirse UI'da olmus gibi gorunen event DB'de yok = tutarsizlik.

    Yeni davranis: event DB'ye yaziliyor, broadcast session.info[_PENDING_KEY]'e
    queue'lanir. SQLAlchemy after_commit hook'u broadcast'i gerceklestirir.
    Rollback durumunda after_commit calismaz, event broadcast edilmez.
    """
    ev = EventLog(
        tip=tip,
        mesaj=mesaj,
        entity_tipi=entity_tipi,
        entity_id=entity_id,
        kullanici=kullanici,
        seviye=seviye,
        detaylar=detaylar,
    )
    db.add(ev)
    db.flush()
    db.refresh(ev)

    # Outbox: payload'i session.info'da queue'la — commit sonrasi gonderilecek
    payload = _serialize(ev)
    pending = db.info.setdefault(_PENDING_KEY, [])
    pending.append(payload)

    return ev


def _broadcast_pending(session: Session) -> None:
    """Commit sonrasi pending event'leri SSE bus'a yayinla."""
    pending = session.info.pop(_PENDING_KEY, [])
    for payload in pending:
        for q in list(_subscribers):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass


def _clear_pending(session: Session) -> None:
    """Rollback'te pending event'leri temizle (broadcast etme)."""
    session.info.pop(_PENDING_KEY, None)


# SQLAlchemy lifecycle hook'larina baglan
@sa_event.listens_for(Session, "after_commit")
def _after_commit(session):
    _broadcast_pending(session)


@sa_event.listens_for(Session, "after_rollback")
def _after_rollback(session):
    _clear_pending(session)


async def subscribe() -> asyncio.Queue:
    """SSE icin yeni subscriber kuyrugu olustur."""
    q: asyncio.Queue = asyncio.Queue(maxsize=200)
    _subscribers.append(q)
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    if q in _subscribers:
        _subscribers.remove(q)


def subscriber_count() -> int:
    return len(_subscribers)


async def sse_format(payload: dict) -> str:
    """SSE wire format: 'data: <json>\\n\\n'"""
    return f"data: {json.dumps(payload, default=str)}\n\n"
