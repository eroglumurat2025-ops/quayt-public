"""
Quayt — Operasyon Event Stream (SSE icin)

In-memory event broadcasting. Vessel call bazli pub/sub:
  - publish(vessel_call_id, event_dict) — event'i kuyruga koy
  - subscribe(vessel_call_id) -> async generator — yeni event'leri yield et

Tipik event tipleri:
  {type:'move', hareket:'discharge', konteyner_no, slot_kodu, timestamp}
  {type:'slot_update', slot_id, durum, yon}
  {type:'crane_assignment', equipment_id, basla, bitis}
  {type:'mismatch', slot_kodu, expected, actual}

NOT (production):
  Multi-worker (uvicorn --workers > 1) durumda her worker kendi memory'sini
  tutar — worker A'da publish, worker B'deki subscriber'a ulasmaz. Bu
  sinirlama icin Redis pub/sub'a yukseltilebilir. Su an tek-worker test
  ortaminda calisir.
"""

import asyncio
import json
import logging
from collections import defaultdict
from datetime import datetime
from typing import AsyncGenerator, Optional

logger = logging.getLogger(__name__)


class EventStreamManager:
    """Vessel call bazli event broadcasting."""

    def __init__(self):
        # vessel_call_id -> set of asyncio.Queue
        self._subscribers: dict[int, set[asyncio.Queue]] = defaultdict(set)

    async def publish(self, vessel_call_id: int, event: dict) -> None:
        """Event'i tum subscriber'lara push."""
        if not isinstance(event.get("timestamp"), str):
            event["timestamp"] = datetime.utcnow().isoformat()
        subs = list(self._subscribers.get(vessel_call_id, set()))
        for queue in subs:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Queue dolu ise sessizce gec — slow client kendi sorunu
                logger.warning("event queue full for call=%s", vessel_call_id)

    async def subscribe(
        self, vessel_call_id: int,
    ) -> AsyncGenerator[dict, None]:
        """Yeni event'leri stream eder. Connection kapaninca queue temizlenir."""
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subscribers[vessel_call_id].add(q)
        # Initial keep-alive event
        yield {"type": "connected", "vessel_call_id": vessel_call_id,
               "timestamp": datetime.utcnow().isoformat()}
        try:
            while True:
                # 25 sn timeout — periyodik keepalive (proxy timeout'lardan koruma)
                try:
                    event = await asyncio.wait_for(q.get(), timeout=25.0)
                    yield event
                except asyncio.TimeoutError:
                    yield {"type": "keepalive", "timestamp": datetime.utcnow().isoformat()}
        except asyncio.CancelledError:
            pass
        finally:
            self._subscribers[vessel_call_id].discard(q)

    def subscriber_count(self, vessel_call_id: int) -> int:
        return len(self._subscribers.get(vessel_call_id, set()))


# Singleton
event_manager = EventStreamManager()


def format_sse(event: dict) -> str:
    """SSE wire formati: 'data: <json>\\n\\n'"""
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


async def publish_safe(vessel_call_id: int, event: dict) -> None:
    """Sync code'dan cagrilabilir helper — event loop'a dispatch eder."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            loop.create_task(event_manager.publish(vessel_call_id, event))
        else:
            asyncio.run(event_manager.publish(vessel_call_id, event))
    except Exception as e:
        logger.warning("publish_safe failed: %s", e)
