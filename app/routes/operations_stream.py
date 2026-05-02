"""
Quayt — Operasyon Event Stream API (SSE)

GET /api/operations/{vessel_call_id}/stream
   text/event-stream — server-sent events
   Frontend EventSource ile baglanir, gercek zamanli operasyon eventleri alir.

Event tipleri:
  - connected      — ilk baglanti onayi
  - keepalive      — 25 sn periyodik (proxy timeout)
  - move           — yeni ContainerMove (discharge/load/restow)
  - slot_update    — slot durum/yon degisikligi
  - crane          — vinc assignment olusturuldu/guncellendi
  - mismatch       — BAPLIE uyumsuzluk tespit edildi
"""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import VesselCall
from app.services.event_stream import event_manager, format_sse


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/operations", tags=["operations-stream"])


@router.get("/{vessel_call_id}/stream")
async def stream_operations(
    vessel_call_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    """SSE — operasyon eventlerini stream et.

    Browser EventSource('/api/operations/X/stream') ile baglanir; her event
    JSON gibi gelir, frontend gerekirse UI'i guncelleler (live bay grid,
    KPI, move log).
    """
    call = db.query(VesselCall).filter(VesselCall.id == vessel_call_id).first()
    if not call:
        # SSE'de standart hata yok — tek event ile bilgi ver, kapat
        async def error_gen():
            yield format_sse({"type": "error", "detail": "VesselCall bulunamadi"})
        return StreamingResponse(error_gen(), media_type="text/event-stream")

    async def event_generator():
        async for event in event_manager.subscribe(vessel_call_id):
            # Disconnect kontrol
            if await request.is_disconnected():
                logger.info("SSE client disconnect: call=%s", vessel_call_id)
                break
            yield format_sse(event)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # nginx/Caddy buffering off
            "Connection": "keep-alive",
        },
    )
