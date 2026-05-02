"""
Quayt — NOR / SOF API

Endpoints:
  POST /api/vessel-calls/{id}/nor               yeni NOR kaydi (tendered)
  GET  /api/vessel-calls/{id}/nor               liste
  PATCH /api/nor/{nor_id}                       guncelle (accept/reject)
  GET  /api/nor/{nor_id}/pdf                    PDF indir

  POST /api/vessel-calls/{id}/sof               yeni SOF olustur (events snapshot)
  GET  /api/vessel-calls/{id}/sof               liste
  PATCH /api/sof/{sof_id}                       muhurle / not guncelle
  GET  /api/sof/{sof_id}/pdf                    PDF indir
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.auth import require_admin
from app.models import (
    VesselCall, NoticeOfReadiness, StatementOfFacts,
    VesselCallEvent, ContainerMove, VesselService, Vessel, Customer, User,
)
from app.services.sof_nor_pdf import generate_nor_pdf, generate_sof_pdf
from app.utils.dt import now_utc


router = APIRouter(tags=["sof-nor"])


# Schemas
class NorCreate(BaseModel):
    tendered_at: Optional[datetime] = None
    tendered_by: Optional[str] = Field(None, max_length=150)
    notlar: Optional[str] = None


class NorUpdate(BaseModel):
    accepted_at: Optional[datetime] = None
    rejected_at: Optional[datetime] = None
    reject_reason: Optional[str] = None
    notlar: Optional[str] = None


class SofCreate(BaseModel):
    notlar: Optional[str] = None


class SofUpdate(BaseModel):
    muhurlu: Optional[bool] = None
    notlar: Optional[str] = None


# ===== NOR =====

@router.post("/api/vessel-calls/{call_id}/nor", status_code=201)
def create_nor(
    call_id: int,
    payload: NorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    nor = NoticeOfReadiness(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        tendered_at=payload.tendered_at or now_utc(),
        tendered_by=payload.tendered_by,
        notlar=payload.notlar,
    )
    db.add(nor)

    # VesselCall event log'a ekle
    from app.services.vessel_call import record_event
    record_event(
        db, call, "nor_tendered",
        user_id=current_user.id,
        notlar=f"NOR tendered: {payload.tendered_by or current_user.kullanici_adi}",
    )

    db.commit()
    db.refresh(nor)
    return _serialize_nor(nor)


@router.get("/api/vessel-calls/{call_id}/nor")
def list_nor(call_id: int, db: Session = Depends(get_db)):
    rows = (
        db.query(NoticeOfReadiness)
        .filter(NoticeOfReadiness.vessel_call_id == call_id)
        .order_by(NoticeOfReadiness.tendered_at)
        .all()
    )
    return [_serialize_nor(n) for n in rows]


@router.patch("/api/nor/{nor_id}")
def update_nor(
    nor_id: int,
    payload: NorUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    nor = db.query(NoticeOfReadiness).filter(NoticeOfReadiness.id == nor_id).first()
    if not nor:
        raise HTTPException(404, "NOR bulunamadi")
    data = payload.model_dump(exclude_unset=True)

    if 'accepted_at' in data and data['accepted_at']:
        nor.accepted_at = data['accepted_at']
        nor.accepted_by_user_id = current_user.id
        # VesselCall event
        call = db.query(VesselCall).filter(VesselCall.id == nor.vessel_call_id).first()
        if call:
            from app.services.vessel_call import record_event
            record_event(
                db, call, "nor_accepted",
                user_id=current_user.id,
                notlar=f"NOR #{nor.id} accepted",
            )

    if 'rejected_at' in data and data['rejected_at']:
        nor.rejected_at = data['rejected_at']
        nor.reject_reason = data.get('reject_reason')
        call = db.query(VesselCall).filter(VesselCall.id == nor.vessel_call_id).first()
        if call:
            from app.services.vessel_call import record_event
            record_event(
                db, call, "nor_rejected",
                user_id=current_user.id,
                notlar=f"NOR #{nor.id} rejected: {data.get('reject_reason') or '—'}",
            )

    if 'notlar' in data:
        nor.notlar = data['notlar']

    db.commit()
    db.refresh(nor)
    return _serialize_nor(nor)


@router.get("/api/nor/{nor_id}/pdf")
def download_nor_pdf(
    nor_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    nor = db.query(NoticeOfReadiness).filter(NoticeOfReadiness.id == nor_id).first()
    if not nor:
        raise HTTPException(404, "NOR bulunamadi")
    call = db.query(VesselCall).filter(VesselCall.id == nor.vessel_call_id).first()
    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first() if call else None
    agent = db.query(Customer).filter(Customer.id == call.agent_id).first() if call and call.agent_id else None

    pdf = generate_nor_pdf(call, vessel, agent, nor)
    filename = f"NOR_{nor.id}_{call.id if call else 'X'}.pdf"
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={filename}"},
    )


def _serialize_nor(n: NoticeOfReadiness) -> dict:
    return {
        "id": n.id, "vessel_call_id": n.vessel_call_id,
        "tendered_at": n.tendered_at.isoformat() if n.tendered_at else None,
        "tendered_by": n.tendered_by,
        "accepted_at": n.accepted_at.isoformat() if n.accepted_at else None,
        "accepted_by_user_id": n.accepted_by_user_id,
        "rejected_at": n.rejected_at.isoformat() if n.rejected_at else None,
        "reject_reason": n.reject_reason,
        "notlar": n.notlar,
        "dosya_path": n.dosya_path,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


# ===== SOF =====

@router.post("/api/vessel-calls/{call_id}/sof", status_code=201)
def create_sof(
    call_id: int,
    payload: SofCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """SOF olustur — o anki tum event'leri snapshot olarak JSON'a yazar."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    # Event'leri snapshot al
    events = (
        db.query(VesselCallEvent)
        .filter(VesselCallEvent.vessel_call_id == call_id)
        .order_by(VesselCallEvent.timestamp)
        .all()
    )
    olaylar_snapshot = [
        {
            "event_type": e.event_type,
            "from_durum": e.from_durum,
            "to_durum": e.to_durum,
            "timestamp": e.timestamp.isoformat() if e.timestamp else None,
            "notlar": e.notlar,
        } for e in events
    ]

    sof = StatementOfFacts(
        tenant_id=current_user.tenant_id,
        vessel_call_id=call_id,
        hazirlanan_tarih=now_utc(),
        hazirlayan_user_id=current_user.id,
        olaylar=olaylar_snapshot,
        notlar=payload.notlar,
    )
    db.add(sof)
    db.commit()
    db.refresh(sof)
    return _serialize_sof(sof)


@router.get("/api/vessel-calls/{call_id}/sof")
def list_sof(call_id: int, db: Session = Depends(get_db)):
    rows = (
        db.query(StatementOfFacts)
        .filter(StatementOfFacts.vessel_call_id == call_id)
        .order_by(desc(StatementOfFacts.hazirlanan_tarih))
        .all()
    )
    return [_serialize_sof(s) for s in rows]


@router.patch("/api/sof/{sof_id}")
def update_sof(
    sof_id: int,
    payload: SofUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    sof = db.query(StatementOfFacts).filter(StatementOfFacts.id == sof_id).first()
    if not sof:
        raise HTTPException(404, "SOF bulunamadi")
    if sof.muhurlu and (payload.notlar is not None or payload.muhurlu is False):
        raise HTTPException(400, "SOF muhurlu — degisiklik yapilamaz")
    data = payload.model_dump(exclude_unset=True)
    if 'muhurlu' in data and data['muhurlu']:
        sof.muhurlu = True
        sof.muhur_tarihi = now_utc()
    if 'notlar' in data and not sof.muhurlu:
        sof.notlar = data['notlar']
    db.commit()
    db.refresh(sof)
    return _serialize_sof(sof)


@router.get("/api/sof/{sof_id}/pdf")
def download_sof_pdf(
    sof_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    sof = db.query(StatementOfFacts).filter(StatementOfFacts.id == sof_id).first()
    if not sof:
        raise HTTPException(404, "SOF bulunamadi")
    call = db.query(VesselCall).filter(VesselCall.id == sof.vessel_call_id).first()
    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first() if call else None
    agent = db.query(Customer).filter(Customer.id == call.agent_id).first() if call and call.agent_id else None

    # Live data (sof.olaylar yerine guncel — ama snapshot da gosterilir mu)
    # SOF muhurlu degilse live event al, muhurluise snapshot
    if sof.muhurlu and sof.olaylar:
        events = sof.olaylar  # dict listesi
    else:
        events = (
            db.query(VesselCallEvent)
            .filter(VesselCallEvent.vessel_call_id == sof.vessel_call_id)
            .order_by(VesselCallEvent.timestamp)
            .all()
        )

    moves = (
        db.query(ContainerMove)
        .filter(ContainerMove.vessel_call_id == sof.vessel_call_id)
        .all()
    )
    services = (
        db.query(VesselService)
        .filter(VesselService.vessel_call_id == sof.vessel_call_id)
        .all()
    )

    pdf = generate_sof_pdf(call, vessel, agent, sof, events, moves, services)
    filename = f"SOF_{sof.id}_{call.id if call else 'X'}.pdf"
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={filename}"},
    )


def _serialize_sof(s: StatementOfFacts) -> dict:
    return {
        "id": s.id, "vessel_call_id": s.vessel_call_id,
        "hazirlanan_tarih": s.hazirlanan_tarih.isoformat() if s.hazirlanan_tarih else None,
        "hazirlayan_user_id": s.hazirlayan_user_id,
        "muhurlu": s.muhurlu,
        "muhur_tarihi": s.muhur_tarihi.isoformat() if s.muhur_tarihi else None,
        "notlar": s.notlar,
        "olay_sayisi": len(s.olaylar) if s.olaylar else 0,
    }
