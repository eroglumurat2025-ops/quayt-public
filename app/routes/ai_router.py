"""
Quayt - AI API endpoints (Faz 3)

Endpoints:
  GET  /api/ai/status                 — adapter durum
  POST /api/ai/copilot/chat           — LLM Co-Pilot
  GET  /api/ai/ais/{imo}              — gemi pozisyon
  GET  /api/ai/predictive/eta/{imo}   — ETA tahmini
  GET  /api/ai/predictive/yard        — yard doluluk projeksiyonu
  GET  /api/ai/predictive/gate        — gate yoğunluk tahmini
  POST /api/ai/ocr/container          — konteyner OCR
  POST /api/ai/ocr/plate              — plaka OCR
  POST /api/ai/ocr/seal               — mühür OCR
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.events import record_event
from app.ai import config, copilot, ais, predictive, ocr
from app.models import Vessel
from app.rate_limit import limiter


router = APIRouter(prefix="/api/ai", tags=["ai"])


# ============================================================
# Status
# ============================================================

@router.get("/status")
def ai_status():
    """Tüm AI adapter'lerin durumu (mode, ready)."""
    return {
        "llm": config.llm_status(),
        "ais": config.ais_status(),
        "ocr": config.ocr_status(),
    }


# ============================================================
# Co-Pilot
# ============================================================

class CopilotChatRequest(BaseModel):
    mesaj: str = Field(..., max_length=2000)
    history: list = Field(default_factory=list)


@router.post("/copilot/chat")
@limiter.limit("30/minute")
def copilot_chat(
    request: Request,
    payload: CopilotChatRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """LLM Co-Pilot — kullanıcı mesajına yanıt + tool log."""
    result = copilot.chat_with_copilot(
        db, payload.mesaj, history=payload.history,
    )
    record_event(
        db, "ai.copilot_chat",
        f"Co-Pilot soru: {payload.mesaj[:80]}",
        kullanici=current_user.kullanici_adi, seviye="info",
        detaylar={"mock": result.get("mock"), "tool_count": len(result.get("tool_calls", []))},
    )
    db.commit()
    return result


# ============================================================
# AIS
# ============================================================

@router.get("/ais/{imo}")
def ais_position(imo: int, db: Session = Depends(get_db)):
    """Gemi pozisyon (provider'a göre real veya mock)."""
    v = db.query(Vessel).filter(Vessel.imo == imo).first()
    name = v.name if v else None
    pos = ais.get_position(imo, name=name)
    return pos.to_dict()


@router.get("/ais")
def ais_all_active(db: Session = Depends(get_db)):
    """Aktif gemiler için pozisyon listesi (BerthAllocation'dan IMO çek)."""
    from app.models import BerthAllocation
    rows = (
        db.query(BerthAllocation)
        .filter(BerthAllocation.imo.isnot(None))
        .filter(BerthAllocation.durum.in_(["yanasti", "yanaşti", "planli"]))
        .all()
    )
    seen = set()
    out = []
    for ba in rows:
        if ba.imo in seen:
            continue
        seen.add(ba.imo)
        pos = ais.get_position(ba.imo, name=ba.vessel_name)
        d = pos.to_dict()
        d["vessel_name"] = ba.vessel_name
        d["durum"] = ba.durum
        out.append(d)
    return out


# ============================================================
# Predictive
# ============================================================

@router.get("/predictive/eta/{imo}")
def predictive_eta(imo: int, port: str = "ALSANCAK", db: Session = Depends(get_db)):
    return predictive.predict_vessel_eta(db, imo, port)


@router.get("/predictive/yard")
def predictive_yard(hours: int = 24, db: Session = Depends(get_db)):
    return predictive.predict_yard_occupancy(db, hours)


@router.get("/predictive/gate")
def predictive_gate(hours: int = 4, db: Session = Depends(get_db)):
    return predictive.predict_gate_load(db, hours)


# ============================================================
# OCR
# ============================================================

@router.post("/ocr/container")
async def ocr_container(file: UploadFile = File(...)):
    data = await file.read()
    return ocr.read_container(data)


@router.post("/ocr/plate")
async def ocr_plate(file: UploadFile = File(...)):
    data = await file.read()
    return ocr.read_plate(data)


@router.post("/ocr/seal")
async def ocr_seal(file: UploadFile = File(...)):
    data = await file.read()
    return ocr.read_seal(data)
