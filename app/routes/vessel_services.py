"""
Quayt — Vessel Services API (Yardimci Hizmetler)

Endpoints:
  GET   /api/vessel-calls/{call_id}/services       liste
  POST  /api/vessel-calls/{call_id}/services       yeni hizmet
  GET   /api/vessel-services/{id}                  detay
  PATCH /api/vessel-services/{id}                  guncelle
  DELETE /api/vessel-services/{id}                 sil
  GET   /api/vessel-calls/{call_id}/services/totals para_birimi bazli ozet
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc, func as sa_func

from app.database import get_db
from app.auth import require_admin
from app.models import (
    VesselService, VesselCall, Customer, User,
    HIZMET_TIPLERI, HIZMET_DURUMLARI, PARA_BIRIMLERI,
)
from app.utils.dt import now_utc


router = APIRouter(tags=["vessel-services"])


# Schemas
class VesselServiceCreate(BaseModel):
    hizmet_tipi: str = Field(..., pattern="^(pilot|tug|bunker|provision|water|waste_marpol|lashing|pilotage_tax|other)$")
    tedarikci_id: Optional[int] = None
    tedarikci_unvan: Optional[str] = Field(None, max_length=200)
    basla: Optional[datetime] = None
    bitis: Optional[datetime] = None
    miktar: Optional[float] = None
    birim: Optional[str] = Field(None, max_length=20)
    birim_fiyat: Optional[float] = None
    tutar: Optional[float] = None
    para_birimi: str = Field("TRY", pattern="^(TRY|USD|EUR|GBP)$")
    detay: Optional[dict] = None
    durum: str = Field("planlandi", pattern="^(planlandi|verildi|faturali|iptal)$")
    fatura_no: Optional[str] = None
    notlar: Optional[str] = None


class VesselServiceUpdate(BaseModel):
    tedarikci_id: Optional[int] = None
    tedarikci_unvan: Optional[str] = None
    basla: Optional[datetime] = None
    bitis: Optional[datetime] = None
    miktar: Optional[float] = None
    birim: Optional[str] = None
    birim_fiyat: Optional[float] = None
    tutar: Optional[float] = None
    para_birimi: Optional[str] = Field(None, pattern="^(TRY|USD|EUR|GBP)$")
    detay: Optional[dict] = None
    durum: Optional[str] = Field(None, pattern="^(planlandi|verildi|faturali|iptal)$")
    fatura_no: Optional[str] = None
    notlar: Optional[str] = None


def _serialize(s: VesselService, tedarikci_unvan_db: Optional[str] = None) -> dict:
    return {
        "id": s.id,
        "vessel_call_id": s.vessel_call_id,
        "hizmet_tipi": s.hizmet_tipi,
        "tedarikci_id": s.tedarikci_id,
        "tedarikci_unvan": s.tedarikci_unvan or tedarikci_unvan_db,
        "basla": s.basla.isoformat() if s.basla else None,
        "bitis": s.bitis.isoformat() if s.bitis else None,
        "miktar": s.miktar,
        "birim": s.birim,
        "birim_fiyat": s.birim_fiyat,
        "tutar": s.tutar,
        "para_birimi": s.para_birimi,
        "detay": s.detay,
        "durum": s.durum,
        "fatura_no": s.fatura_no,
        "invoice_id": s.invoice_id,
        "notlar": s.notlar,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


# ===== Endpoints =====

@router.get("/api/vessel-calls/{call_id}/services")
def list_services(call_id: int, db: Session = Depends(get_db)):
    """Bir sefer icin tum yardimci hizmet kayitlari."""
    rows = (
        db.query(VesselService, Customer)
        .outerjoin(Customer, VesselService.tedarikci_id == Customer.id)
        .filter(VesselService.vessel_call_id == call_id)
        .order_by(VesselService.basla.asc().nullslast(), VesselService.id.desc())
        .all()
    )
    return [_serialize(s, c.unvan if c else None) for s, c in rows]


@router.get("/api/vessel-calls/{call_id}/services/totals")
def services_totals(call_id: int, db: Session = Depends(get_db)):
    """Hizmetlerin para_birimi bazli toplami + tip bazli ozet."""
    rows = (
        db.query(
            VesselService.para_birimi,
            VesselService.hizmet_tipi,
            VesselService.durum,
            sa_func.count(VesselService.id).label("adet"),
            sa_func.coalesce(sa_func.sum(VesselService.tutar), 0).label("toplam"),
        )
        .filter(VesselService.vessel_call_id == call_id)
        .group_by(VesselService.para_birimi, VesselService.hizmet_tipi, VesselService.durum)
        .all()
    )
    by_currency: dict = {}
    by_type: dict = {}
    for r in rows:
        by_currency.setdefault(r.para_birimi, 0)
        by_currency[r.para_birimi] += float(r.toplam or 0)
        key = f"{r.hizmet_tipi}:{r.para_birimi}"
        by_type.setdefault(key, {"hizmet_tipi": r.hizmet_tipi, "para_birimi": r.para_birimi, "adet": 0, "tutar": 0.0})
        by_type[key]["adet"] += r.adet
        by_type[key]["tutar"] += float(r.toplam or 0)
    return {
        "by_currency": by_currency,
        "by_type": list(by_type.values()),
    }


@router.post("/api/vessel-calls/{call_id}/services", status_code=201)
def create_service(
    call_id: int,
    payload: VesselServiceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    # Tedarikci snapshot — eger tedarikci_id varsa unvani al
    snapshot_unvan = payload.tedarikci_unvan
    if payload.tedarikci_id and not snapshot_unvan:
        cust = db.query(Customer).filter(Customer.id == payload.tedarikci_id).first()
        if cust:
            snapshot_unvan = cust.unvan

    # Tutar otomatik hesap (manuel set edilmediyse)
    tutar = payload.tutar
    if tutar is None and payload.miktar and payload.birim_fiyat:
        tutar = payload.miktar * payload.birim_fiyat

    s = VesselService(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        hizmet_tipi=payload.hizmet_tipi,
        tedarikci_id=payload.tedarikci_id,
        tedarikci_unvan=snapshot_unvan,
        basla=payload.basla,
        bitis=payload.bitis,
        miktar=payload.miktar,
        birim=payload.birim,
        birim_fiyat=payload.birim_fiyat,
        tutar=tutar,
        para_birimi=payload.para_birimi,
        detay=payload.detay,
        durum=payload.durum,
        fatura_no=payload.fatura_no,
        notlar=payload.notlar,
        created_by_user_id=current_user.id,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return _serialize(s, snapshot_unvan)


@router.get("/api/vessel-services/{service_id}")
def get_service(service_id: int, db: Session = Depends(get_db)):
    s = db.query(VesselService).filter(VesselService.id == service_id).first()
    if not s:
        raise HTTPException(404, "Hizmet bulunamadi")
    cust = db.query(Customer).filter(Customer.id == s.tedarikci_id).first() if s.tedarikci_id else None
    return _serialize(s, cust.unvan if cust else None)


@router.patch("/api/vessel-services/{service_id}")
def update_service(
    service_id: int,
    payload: VesselServiceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    s = db.query(VesselService).filter(VesselService.id == service_id).first()
    if not s:
        raise HTTPException(404, "Hizmet bulunamadi")

    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, "Guncellenecek alan yok")

    # Tedarikci degisirse snapshot guncelle
    if "tedarikci_id" in data and data["tedarikci_id"] and "tedarikci_unvan" not in data:
        cust = db.query(Customer).filter(Customer.id == data["tedarikci_id"]).first()
        if cust:
            data["tedarikci_unvan"] = cust.unvan

    # Tutar otomatik hesap (miktar veya birim_fiyat degisirse)
    if ("miktar" in data or "birim_fiyat" in data) and "tutar" not in data:
        new_miktar = data.get("miktar", s.miktar)
        new_bf = data.get("birim_fiyat", s.birim_fiyat)
        if new_miktar and new_bf:
            data["tutar"] = new_miktar * new_bf

    for k, v in data.items():
        setattr(s, k, v)

    db.commit()
    db.refresh(s)
    return _serialize(s)


@router.delete("/api/vessel-services/{service_id}", status_code=204)
def delete_service(
    service_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    s = db.query(VesselService).filter(VesselService.id == service_id).first()
    if not s:
        raise HTTPException(404, "Hizmet bulunamadi")
    db.delete(s)
    db.commit()
    return None
