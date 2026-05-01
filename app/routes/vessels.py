"""
Quayt - Vessel API Routes
Endpoints for managing and querying vessels.
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict
from datetime import datetime

from app.database import get_db
from app.models import Vessel, VesselSubscription


# Router for all vessel-related endpoints
router = APIRouter(prefix="/api/vessels", tags=["vessels"])


# -------------------------------------------------------------------
# Pydantic Schemas (API data validation)
# -------------------------------------------------------------------

class VesselBase(BaseModel):
    """Base schema for vessel data."""
    imo: int
    name: str
    mmsi: Optional[int] = None
    call_sign: Optional[str] = None
    ship_type: Optional[int] = None
    flag: Optional[str] = None
    length_m: Optional[float] = None
    width_m: Optional[float] = None
    teu: Optional[int] = None


class VesselCreate(VesselBase):
    """Schema for creating a new vessel."""
    pass


class VesselResponse(VesselBase):
    """Schema for returning a vessel with DB fields."""
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# -------------------------------------------------------------------
# Endpoints
# -------------------------------------------------------------------

@router.get("/", response_model=list[VesselResponse])
def list_vessels(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    flag: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    List all vessels in the system.
    
    - **skip**: Number of records to skip (pagination)
    - **limit**: Maximum number of records to return
    - **flag**: Optional filter by flag country code (e.g., 'TR', 'MT')
    """
    query = db.query(Vessel)
    
    if flag:
        query = query.filter(Vessel.flag == flag.upper())
    
    vessels = query.offset(skip).limit(limit).all()
    return vessels


@router.get("/{imo}", response_model=VesselResponse)
def get_vessel_by_imo(imo: int, db: Session = Depends(get_db)):
    """
    Get a specific vessel by IMO number.
    
    Returns 404 if vessel not found.
    """
    vessel = db.query(Vessel).filter(Vessel.imo == imo).first()
    
    if not vessel:
        raise HTTPException(
            status_code=404,
            detail=f"Vessel with IMO {imo} not found"
        )
    
    return vessel


@router.post("/", response_model=VesselResponse, status_code=201)
def create_vessel(
    vessel_data: VesselCreate,
    db: Session = Depends(get_db),
):
    """
    Register a new vessel in the system.
    
    This is Quayt's signature feature: customers can add vessels
    by simply providing the IMO number.
    """
    # Check if vessel already exists
    existing = db.query(Vessel).filter(Vessel.imo == vessel_data.imo).first()
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Vessel with IMO {vessel_data.imo} already exists"
        )
    
    # Create new vessel
    vessel = Vessel(**vessel_data.model_dump())
    db.add(vessel)
    db.commit()
    db.refresh(vessel)
    
    return vessel


@router.get("/{imo}/subscribers")
def list_vessel_subscribers(imo: int, db: Session = Depends(get_db)):
    """Bu vessel'i takip eden aktif musterilerin listesi (admin sayfasi modal'i icin).

    Hem acente hem 1.sahis fark etmez — herkesin Customer.unvan + tip + user.kullanici_adi
    bilgisi gelir. Subscription pasifse listede yok.
    """
    from app.models import Customer, User
    vessel = db.query(Vessel).filter(Vessel.imo == imo).first()
    if not vessel:
        raise HTTPException(status_code=404, detail=f"Vessel IMO {imo} bulunamadi")

    rows = (
        db.query(VesselSubscription, Customer, User)
        .join(Customer, Customer.id == VesselSubscription.customer_id)
        .outerjoin(User, User.id == VesselSubscription.user_id)
        .filter(
            VesselSubscription.vessel_id == vessel.id,
            VesselSubscription.is_active.is_(True),
        )
        .order_by(Customer.unvan)
        .all()
    )
    return [
        {
            "subscription_id": sub.id,
            "customer_id": cust.id,
            "customer_unvan": cust.unvan,
            "customer_tip": cust.tip,
            "kullanici_adi": user.kullanici_adi if user else None,
            "subscriber_email": sub.subscriber_email,
            "created_at": sub.created_at.isoformat() if sub.created_at else None,
        }
        for sub, cust, user in rows
    ]


@router.delete("/{imo}", status_code=204)
def delete_vessel(imo: int, db: Session = Depends(get_db)):
    """Delete a vessel by IMO number."""
    vessel = db.query(Vessel).filter(Vessel.imo == imo).first()
    
    if not vessel:
        raise HTTPException(
            status_code=404,
            detail=f"Vessel with IMO {imo} not found"
        )
    
    db.delete(vessel)
    db.commit()
    return None


@router.get("/stats/summary")
def get_stats(db: Session = Depends(get_db)):
    """Get summary statistics about vessels."""
    total = db.query(Vessel).count()
    total_subscriptions = db.query(VesselSubscription).count()
    
    # Flag distribution
    from sqlalchemy import func
    flags = (
        db.query(Vessel.flag, func.count(Vessel.id).label("count"))
        .group_by(Vessel.flag)
        .all()
    )
    
    # Total TEU capacity
    total_teu = db.query(func.sum(Vessel.teu)).scalar() or 0
    
    return {
        "total_vessels": total,
        "total_subscriptions": total_subscriptions,
        "total_teu_capacity": total_teu,
        "flag_distribution": {f: c for f, c in flags if f},
    }