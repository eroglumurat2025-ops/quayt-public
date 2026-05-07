"""
Quayt — AI Predictions Endpoints (Faz 20)
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.models import User
from app.services.ai_predictions import (
    predict_eta, suggest_yard_slot, suggest_crane,
    detect_operation_anomalies, detect_inactive_customers,
)


router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/eta/{vessel_id}")
def eta_prediction(
    vessel_id: int,
    target_lat: float = Query(..., description="Hedef latitude (varsayilan: liman)"),
    target_lon: float = Query(..., description="Hedef longitude"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gemi ETA tahmini (haversine + hava factor)."""
    return predict_eta(db, vessel_id, target_lat, target_lon)


class YardSuggestRequest(BaseModel):
    konteyner_no: str
    pod: Optional[str] = None
    iso_tip: Optional[str] = None
    agirlik_kg: Optional[float] = None


@router.post("/yard-suggest")
def yard_slot_suggestion(
    payload: YardSuggestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Konteyner icin yard slot onerisi (POD/tip/agirlik bazli)."""
    return suggest_yard_slot(
        db,
        konteyner_no=payload.konteyner_no,
        pod=payload.pod,
        iso_tip=payload.iso_tip,
        agirlik_kg=payload.agirlik_kg,
        tenant_id=current_user.tenant_id,
    )


@router.get("/crane-suggest/{vessel_call_id}")
def crane_suggestion(
    vessel_call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Vessel call icin uygun vinc onerisi."""
    return suggest_crane(db, vessel_call_id, tenant_id=current_user.tenant_id)


@router.get("/anomalies/{vessel_call_id}")
def operation_anomalies(
    vessel_call_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Operasyon hizi sapma tespiti (z-score, son 8 saat)."""
    return detect_operation_anomalies(db, vessel_call_id)


@router.get("/inactive-customers")
def inactive_customers(
    days: int = Query(90, ge=30, le=365),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Son N gunde aktivite olmayan musteriler (churn detection)."""
    return detect_inactive_customers(db, days=days, tenant_id=current_user.tenant_id)
