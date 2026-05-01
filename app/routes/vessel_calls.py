"""
Quayt — Vessel Call (Sefer / Port Call) API

Endpoints:
  GET  /api/vessel-calls               liste (filtre: durum, tip, eta_from, eta_to)
  POST /api/vessel-calls               yeni sefer ac
  GET  /api/vessel-calls/{id}          detay (events, NOR, SOF, manifestos, berths)
  PATCH /api/vessel-calls/{id}         meta guncelle (eta/etb/etd/agent vs.)
  POST /api/vessel-calls/{id}/transition   durum gecisi (manuel)
  POST /api/vessel-calls/{id}/event    serbest event ekle (NOR, pilot, vs.)
  POST /api/vessel-calls/{id}/cancel   iptal (durum -> cancelled)

Yetki:
  - Tum endpoint'ler login gerektirir (auth middleware).
  - Yaratma + durum gecisi: admin / operator.
  - Liste + detay: tum login kullanicilar (musteri kendi acente seferlerini gorur).
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.auth import require_admin
from app.models import (
    VesselCall, VesselCallEvent, NoticeOfReadiness, StatementOfFacts,
    Vessel, Customer, User, BerthAllocation, Manifesto, ArrivalRequest,
    DURUM_GECISLERI, GEMI_TIPLERI,
)
from app.services.vessel_call import transition, record_event, InvalidTransition


router = APIRouter(prefix="/api/vessel-calls", tags=["vessel-calls"])


# =====================================================
# Schemas
# =====================================================

class VesselCallCreate(BaseModel):
    vessel_id: int
    tip: str = Field("container", pattern="^(container|bulk|liquid|roro|general)$")
    sefer_no: Optional[str] = Field(None, max_length=50)
    voyage_no: Optional[str] = Field(None, max_length=50)
    eta: Optional[datetime] = None
    etb: Optional[datetime] = None
    etso: Optional[datetime] = None
    etd: Optional[datetime] = None
    agent_id: Optional[int] = None
    master_name: Optional[str] = Field(None, max_length=150)
    port_of_origin: Optional[str] = Field(None, max_length=80)
    port_of_destination: Optional[str] = Field(None, max_length=80)
    gross_tonnage: Optional[float] = None
    deadweight: Optional[float] = None
    arrival_draft_m: Optional[float] = None
    notlar: Optional[str] = None


class VesselCallUpdate(BaseModel):
    sefer_no: Optional[str] = None
    voyage_no: Optional[str] = None
    eta: Optional[datetime] = None
    etb: Optional[datetime] = None
    etso: Optional[datetime] = None
    etd: Optional[datetime] = None
    agent_id: Optional[int] = None
    master_name: Optional[str] = None
    port_of_origin: Optional[str] = None
    port_of_destination: Optional[str] = None
    gross_tonnage: Optional[float] = None
    deadweight: Optional[float] = None
    arrival_draft_m: Optional[float] = None
    departure_draft_m: Optional[float] = None
    notlar: Optional[str] = None


class TransitionRequest(BaseModel):
    new_durum: str
    notlar: Optional[str] = None
    berth_allocation_id: Optional[int] = None


class EventCreate(BaseModel):
    event_type: str = Field(..., max_length=40)
    notlar: Optional[str] = None
    berth_allocation_id: Optional[int] = None
    timestamp: Optional[datetime] = None


def _serialize_call(call: VesselCall, vessel: Optional[Vessel] = None,
                    agent: Optional[Customer] = None) -> dict:
    return {
        "id": call.id,
        "vessel_id": call.vessel_id,
        "vessel_name": vessel.name if vessel else None,
        "vessel_imo": vessel.imo if vessel else None,
        "vessel_mmsi": vessel.mmsi if vessel else None,
        "tip": call.tip,
        "sefer_no": call.sefer_no,
        "voyage_no": call.voyage_no,
        "eta": call.eta.isoformat() if call.eta else None,
        "etb": call.etb.isoformat() if call.etb else None,
        "etso": call.etso.isoformat() if call.etso else None,
        "etd": call.etd.isoformat() if call.etd else None,
        "ata": call.ata.isoformat() if call.ata else None,
        "atb": call.atb.isoformat() if call.atb else None,
        "atso": call.atso.isoformat() if call.atso else None,
        "atd": call.atd.isoformat() if call.atd else None,
        "agent_id": call.agent_id,
        "agent_unvan": agent.unvan if agent else None,
        "master_name": call.master_name,
        "port_of_origin": call.port_of_origin,
        "port_of_destination": call.port_of_destination,
        "gross_tonnage": call.gross_tonnage,
        "deadweight": call.deadweight,
        "arrival_draft_m": call.arrival_draft_m,
        "departure_draft_m": call.departure_draft_m,
        "durum": call.durum,
        "valid_transitions": list(DURUM_GECISLERI.get(call.durum, ())),
        "notlar": call.notlar,
        "created_at": call.created_at.isoformat() if call.created_at else None,
        "updated_at": call.updated_at.isoformat() if call.updated_at else None,
    }


# =====================================================
# Endpoints
# =====================================================

@router.get("")
def list_vessel_calls(
    durum: Optional[str] = Query(None),
    tip: Optional[str] = Query(None),
    vessel_id: Optional[int] = Query(None),
    eta_from: Optional[datetime] = Query(None),
    eta_to: Optional[datetime] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Vessel call listesi — filtreli."""
    q = db.query(VesselCall, Vessel, Customer).outerjoin(
        Vessel, VesselCall.vessel_id == Vessel.id
    ).outerjoin(
        Customer, VesselCall.agent_id == Customer.id
    )

    if durum:
        q = q.filter(VesselCall.durum == durum)
    if tip:
        q = q.filter(VesselCall.tip == tip)
    if vessel_id:
        q = q.filter(VesselCall.vessel_id == vessel_id)
    if eta_from:
        q = q.filter(VesselCall.eta >= eta_from)
    if eta_to:
        q = q.filter(VesselCall.eta <= eta_to)

    rows = q.order_by(desc(VesselCall.eta).nullslast(), desc(VesselCall.id)) \
        .offset(skip).limit(limit).all()

    return [_serialize_call(c, v, a) for c, v, a in rows]


@router.post("", status_code=201)
def create_vessel_call(
    payload: VesselCallCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Yeni sefer ac — durum 'pre_arrival' baslar."""
    vessel = db.query(Vessel).filter(Vessel.id == payload.vessel_id).first()
    if not vessel:
        raise HTTPException(404, "Vessel bulunamadi")

    if payload.agent_id:
        agent = db.query(Customer).filter(Customer.id == payload.agent_id).first()
        if not agent:
            raise HTTPException(404, "Agent (Customer) bulunamadi")

    call = VesselCall(
        tenant_id=current_user.tenant_id,
        vessel_id=payload.vessel_id,
        tip=payload.tip,
        sefer_no=payload.sefer_no,
        voyage_no=payload.voyage_no,
        eta=payload.eta,
        etb=payload.etb,
        etso=payload.etso,
        etd=payload.etd,
        agent_id=payload.agent_id,
        master_name=payload.master_name,
        port_of_origin=payload.port_of_origin,
        port_of_destination=payload.port_of_destination,
        gross_tonnage=payload.gross_tonnage,
        deadweight=payload.deadweight,
        arrival_draft_m=payload.arrival_draft_m,
        notlar=payload.notlar,
        durum="pre_arrival",
        created_by=current_user.id,
    )
    db.add(call)
    db.flush()

    # Ilk event
    record_event(db, call, "created", user_id=current_user.id,
                 notlar="Sefer kaydi acildi")

    db.commit()
    db.refresh(call)

    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    agent = db.query(Customer).filter(Customer.id == call.agent_id).first() if call.agent_id else None
    return _serialize_call(call, vessel, agent)


@router.get("/{call_id}")
def get_vessel_call(call_id: int, db: Session = Depends(get_db)):
    """Vessel call detayi — events, NOR, SOF, manifestolar, yanasmalar dahil."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    agent = db.query(Customer).filter(Customer.id == call.agent_id).first() if call.agent_id else None

    events = (
        db.query(VesselCallEvent)
        .filter(VesselCallEvent.vessel_call_id == call.id)
        .order_by(VesselCallEvent.timestamp)
        .all()
    )
    nors = (
        db.query(NoticeOfReadiness)
        .filter(NoticeOfReadiness.vessel_call_id == call.id)
        .order_by(NoticeOfReadiness.tendered_at)
        .all()
    )
    sofs = (
        db.query(StatementOfFacts)
        .filter(StatementOfFacts.vessel_call_id == call.id)
        .order_by(desc(StatementOfFacts.hazirlanan_tarih))
        .all()
    )
    manifests = (
        db.query(Manifesto)
        .filter(Manifesto.vessel_call_id == call.id)
        .all()
    )
    berths = (
        db.query(BerthAllocation)
        .filter(BerthAllocation.vessel_call_id == call.id)
        .order_by(BerthAllocation.basla)
        .all()
    )
    arrivals = (
        db.query(ArrivalRequest)
        .filter(ArrivalRequest.vessel_call_id == call.id)
        .all()
    )

    base = _serialize_call(call, vessel, agent)
    base.update({
        "events": [
            {
                "id": e.id, "event_type": e.event_type,
                "from_durum": e.from_durum, "to_durum": e.to_durum,
                "timestamp": e.timestamp.isoformat() if e.timestamp else None,
                "notlar": e.notlar, "user_id": e.user_id,
                "berth_allocation_id": e.berth_allocation_id,
            } for e in events
        ],
        "nors": [
            {
                "id": n.id,
                "tendered_at": n.tendered_at.isoformat() if n.tendered_at else None,
                "tendered_by": n.tendered_by,
                "accepted_at": n.accepted_at.isoformat() if n.accepted_at else None,
                "rejected_at": n.rejected_at.isoformat() if n.rejected_at else None,
                "reject_reason": n.reject_reason,
                "notlar": n.notlar,
            } for n in nors
        ],
        "sofs": [
            {
                "id": s.id,
                "hazirlanan_tarih": s.hazirlanan_tarih.isoformat() if s.hazirlanan_tarih else None,
                "muhurlu": s.muhurlu,
                "dosya_path": s.dosya_path,
            } for s in sofs
        ],
        "manifests": [
            {
                "id": m.id, "manifesto_no": m.manifesto_no,
                "gemi_adi": m.gemi_adi, "sefer_no": m.sefer_no,
                "toplam_konteyner": m.toplam_konteyner, "toplam_bl": m.toplam_bl,
            } for m in manifests
        ],
        "berths": [
            {
                "id": b.id, "berth_id": b.berth_id, "vessel_name": b.vessel_name,
                "basla": b.basla.isoformat() if b.basla else None,
                "bitis": b.bitis.isoformat() if b.bitis else None,
                "durum": b.durum,
            } for b in berths
        ],
        "arrivals": [
            {
                "id": a.id, "talep_no": a.talep_no, "durum": a.durum,
                "eta": a.eta.isoformat() if a.eta else None,
            } for a in arrivals
        ],
    })
    return base


@router.patch("/{call_id}")
def update_vessel_call(
    call_id: int,
    payload: VesselCallUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Sefer meta bilgilerini guncelle (ETA/ETB/ETD, master, draft, vs.).

    Durum bu endpoint'te degismez — durum gecisi icin /transition kullanilir.
    """
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, "Guncellenecek alan yok")

    for k, v in data.items():
        setattr(call, k, v)

    record_event(db, call, "manuel", user_id=current_user.id,
                 notlar=f"Meta guncelleme: {', '.join(data.keys())}")

    db.commit()
    db.refresh(call)

    vessel = db.query(Vessel).filter(Vessel.id == call.vessel_id).first()
    agent = db.query(Customer).filter(Customer.id == call.agent_id).first() if call.agent_id else None
    return _serialize_call(call, vessel, agent)


@router.post("/{call_id}/transition")
def transition_vessel_call(
    call_id: int,
    payload: TransitionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Durum gecisi — state machine kontrollu."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    try:
        ev = transition(
            db, call, payload.new_durum,
            user_id=current_user.id,
            notlar=payload.notlar,
            berth_allocation_id=payload.berth_allocation_id,
        )
    except InvalidTransition as e:
        raise HTTPException(400, str(e))

    db.commit()
    db.refresh(call)

    return {
        "id": call.id,
        "durum": call.durum,
        "valid_transitions": list(DURUM_GECISLERI.get(call.durum, ())),
        "event_id": ev.id,
    }


@router.post("/{call_id}/event")
def add_event(
    call_id: int,
    payload: EventCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Serbest event ekle (NOR olayi, pilot bind/in, manuel not, vs.).

    Durum DEGISMEZ — sadece event log'una eklenir.
    """
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    ev = record_event(
        db, call, payload.event_type,
        user_id=current_user.id,
        notlar=payload.notlar,
        berth_allocation_id=payload.berth_allocation_id,
        timestamp=payload.timestamp,
    )
    db.commit()
    db.refresh(ev)

    return {
        "id": ev.id, "event_type": ev.event_type,
        "timestamp": ev.timestamp.isoformat() if ev.timestamp else None,
        "notlar": ev.notlar,
    }


@router.post("/{call_id}/cancel")
def cancel_vessel_call(
    call_id: int,
    notlar: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Sefer iptal — durum 'cancelled'a cekilir (terminal)."""
    call = db.query(VesselCall).filter(VesselCall.id == call_id).first()
    if not call:
        raise HTTPException(404, "Vessel call bulunamadi")

    try:
        transition(db, call, "cancelled",
                   user_id=current_user.id, notlar=notlar or "Iptal")
    except InvalidTransition as e:
        raise HTTPException(400, str(e))

    db.commit()
    return {"id": call.id, "durum": call.durum}
