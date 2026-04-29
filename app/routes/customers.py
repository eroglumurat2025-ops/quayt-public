"""
Quayt - Customer (Cari) API Routes
Customer management and special tariff agreements.
"""

from typing import Optional
from datetime import datetime
from app.utils.dt import now_utc
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from pydantic import BaseModel, Field, ConfigDict

from app.database import get_db
from app.models import Customer, CustomerTariff


router = APIRouter(prefix="/api/customers", tags=["customers"])


# -------------------------------------------------------------------
# Schemas
# -------------------------------------------------------------------

class CustomerBase(BaseModel):
    unvan: str = Field(..., min_length=2, max_length=200)
    # Tip: acente / 1_sahis / 3_sahis — talep kurallarini etkiler
    tip: str = Field("1_sahis", pattern="^(acente|1_sahis|3_sahis)$")
    vergi_no: Optional[str] = Field(None, max_length=20)
    vergi_dairesi: Optional[str] = Field(None, max_length=100)
    adres: Optional[str] = None
    telefon: Optional[str] = Field(None, max_length=50)
    eposta: Optional[str] = Field(None, max_length=200)
    yetkili: Optional[str] = Field(None, max_length=200)
    notlar: Optional[str] = None
    aktif: bool = True


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(BaseModel):
    unvan: Optional[str] = None
    tip: Optional[str] = Field(None, pattern="^(acente|1_sahis|3_sahis)$")
    vergi_no: Optional[str] = None
    vergi_dairesi: Optional[str] = None
    adres: Optional[str] = None
    telefon: Optional[str] = None
    eposta: Optional[str] = None
    yetkili: Optional[str] = None
    notlar: Optional[str] = None
    aktif: Optional[bool] = None


class CustomerResponse(CustomerBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CustomerTariffBase(BaseModel):
    hizmet_kodu: str = Field(..., description="Service code")
    indirim_turu: str = Field(
        default="sabit",
        pattern="^(sabit|yuzde)$",
    )
    deger: float = Field(..., description="Fixed price or discount percent")
    aciklama: Optional[str] = None


class CustomerTariffCreate(CustomerTariffBase):
    pass


class CustomerTariffResponse(CustomerTariffBase):
    id: int
    customer_id: int
    iptal_tarihi: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# -------------------------------------------------------------------
# Customer Endpoints
# -------------------------------------------------------------------

@router.get("/", response_model=list[CustomerResponse])
def list_customers(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    search: Optional[str] = Query(None),
    aktif_only: bool = Query(True),
    db: Session = Depends(get_db),
):
    """List customers with optional search and pagination."""
    query = db.query(Customer)
    
    if aktif_only:
        query = query.filter(Customer.aktif == True)
    
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Customer.unvan.ilike(pattern),
                Customer.vergi_no.ilike(pattern),
            )
        )
    
    return query.order_by(Customer.unvan).offset(skip).limit(limit).all()


@router.get("/{customer_id}", response_model=CustomerResponse)
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    """Get a specific customer by ID."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Musteri bulunamadi")
    return customer


@router.post("/", response_model=CustomerResponse, status_code=201)
def create_customer(data: CustomerCreate, db: Session = Depends(get_db)):
    """Create a new customer."""
    if data.vergi_no:
        existing = db.query(Customer).filter(Customer.vergi_no == data.vergi_no).first()
        if existing:
            raise HTTPException(
                status_code=400,
                detail="Bu vergi numarasi ile kayitli musteri zaten var",
            )
    
    customer = Customer(**data.model_dump())
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


@router.patch("/{customer_id}", response_model=CustomerResponse)
def update_customer(
    customer_id: int,
    data: CustomerUpdate,
    db: Session = Depends(get_db),
):
    """Update customer fields (partial)."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Musteri bulunamadi")
    
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(customer, key, value)
    
    db.commit()
    db.refresh(customer)
    return customer


@router.delete("/{customer_id}", status_code=204)
def delete_customer(customer_id: int, db: Session = Depends(get_db)):
    """Delete a customer (also deletes tariff agreements)."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Musteri bulunamadi")
    
    db.delete(customer)
    db.commit()
    return None


# -------------------------------------------------------------------
# Customer Tariff Endpoints
# -------------------------------------------------------------------

@router.get("/{customer_id}/tariffs", response_model=list[CustomerTariffResponse])
def list_customer_tariffs(
    customer_id: int,
    active_only: bool = Query(True),
    db: Session = Depends(get_db),
):
    """List all tariff agreements for a customer."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Musteri bulunamadi")
    
    query = db.query(CustomerTariff).filter(CustomerTariff.customer_id == customer_id)
    
    if active_only:
        query = query.filter(CustomerTariff.iptal_tarihi.is_(None))
    
    return query.all()


@router.post(
    "/{customer_id}/tariffs",
    response_model=CustomerTariffResponse,
    status_code=201,
)
def create_customer_tariff(
    customer_id: int,
    data: CustomerTariffCreate,
    db: Session = Depends(get_db),
):
    """Create a customer-specific tariff agreement."""
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Musteri bulunamadi")
    
    existing = db.query(CustomerTariff).filter(
        CustomerTariff.customer_id == customer_id,
        CustomerTariff.hizmet_kodu == data.hizmet_kodu,
        CustomerTariff.iptal_tarihi.is_(None),
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=400,
            detail="Bu musteri icin bu hizmet kodu zaten aktif",
        )
    
    tariff = CustomerTariff(customer_id=customer_id, **data.model_dump())
    db.add(tariff)
    db.commit()
    db.refresh(tariff)
    return tariff


@router.post(
    "/{customer_id}/tariffs/{tariff_id}/cancel",
    response_model=CustomerTariffResponse,
)
def cancel_customer_tariff(
    customer_id: int,
    tariff_id: int,
    db: Session = Depends(get_db),
):
    """Cancel a tariff agreement (soft delete)."""
    tariff = db.query(CustomerTariff).filter(
        CustomerTariff.id == tariff_id,
        CustomerTariff.customer_id == customer_id,
    ).first()
    
    if not tariff:
        raise HTTPException(status_code=404, detail="Tarife anlasmasi bulunamadi")
    
    if tariff.iptal_tarihi:
        raise HTTPException(status_code=400, detail="Zaten iptal edilmis")
    
    tariff.iptal_tarihi = now_utc()
    db.commit()
    db.refresh(tariff)
    return tariff


@router.delete("/{customer_id}/tariffs/{tariff_id}", status_code=204)
def delete_customer_tariff(
    customer_id: int,
    tariff_id: int,
    db: Session = Depends(get_db),
):
    """Hard delete a tariff agreement."""
    tariff = db.query(CustomerTariff).filter(
        CustomerTariff.id == tariff_id,
        CustomerTariff.customer_id == customer_id,
    ).first()
    
    if not tariff:
        raise HTTPException(status_code=404, detail="Tarife anlasmasi bulunamadi")
    
    db.delete(tariff)
    db.commit()
    return None