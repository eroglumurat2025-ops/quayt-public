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
from sqlalchemy.orm import Session

from app.models import EventLog


# Tum aktif SSE subscriber'lari (asyncio Queue'lar)
_subscribers: list[asyncio.Queue] = []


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
    DB'ye event kaydeder + bus'a publish eder.
    Idempotent degil (ayni event tekrar cagrilirsa iki kayit yazar).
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

    # Bus'a publish — subscribers'a aninda gitsin
    payload = _serialize(ev)
    for q in list(_subscribers):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            # Yavas subscriber — atla
            pass

    return ev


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
