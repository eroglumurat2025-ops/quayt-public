"""
Quayt - Container Interchange (EIR) API

Gate event'e baglanmis konteyner durum kaydi (mühür + hasar bolgeleri).
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import get_current_user
from app.models import ContainerInterchange, GateEvent, User
from app.events import record_event
from app.utils.dt import now_utc


router = APIRouter(prefix="/api/interchange", tags=["container-interchange"])


class InterchangeCreate(BaseModel):
    gate_event_id: int
    konteyner_no: str = Field(..., max_length=20)

    muhur_var: bool = False
    muhur_no: Optional[str] = Field(None, max_length=40)
    muhur_durumu: str = Field("yok", pattern="^(saglam|kirik|yok)$")

    on_hasarli: bool = False
    on_aciklama: Optional[str] = None
    arka_hasarli: bool = False
    arka_aciklama: Optional[str] = None
    sol_hasarli: bool = False
    sol_aciklama: Optional[str] = None
    sag_hasarli: bool = False
    sag_aciklama: Optional[str] = None
    ust_hasarli: bool = False
    ust_aciklama: Optional[str] = None
    alt_hasarli: bool = False
    alt_aciklama: Optional[str] = None
    ic_temiz: Optional[bool] = None
    ic_aciklama: Optional[str] = None

    genel_durum: str = Field("A_temiz", pattern="^(A_temiz|B_hafif|C_orta|D_agir)$")
    notlar: Optional[str] = None


def _to_dict(eir: ContainerInterchange) -> dict:
    return {
        "id": eir.id,
        "gate_event_id": eir.gate_event_id,
        "konteyner_no": eir.konteyner_no,
        "muhur_var": eir.muhur_var,
        "muhur_no": eir.muhur_no,
        "muhur_durumu": eir.muhur_durumu,
        "on_hasarli": eir.on_hasarli, "on_aciklama": eir.on_aciklama,
        "arka_hasarli": eir.arka_hasarli, "arka_aciklama": eir.arka_aciklama,
        "sol_hasarli": eir.sol_hasarli, "sol_aciklama": eir.sol_aciklama,
        "sag_hasarli": eir.sag_hasarli, "sag_aciklama": eir.sag_aciklama,
        "ust_hasarli": eir.ust_hasarli, "ust_aciklama": eir.ust_aciklama,
        "alt_hasarli": eir.alt_hasarli, "alt_aciklama": eir.alt_aciklama,
        "ic_temiz": eir.ic_temiz, "ic_aciklama": eir.ic_aciklama,
        "genel_durum": eir.genel_durum,
        "hasarli_bolge_sayisi": eir.hasarli_bolge_sayisi,
        "foto_paths": eir.foto_paths,
        "notlar": eir.notlar,
        "olusturan_kullanici": eir.olusturan_kullanici,
        "created_at": eir.created_at.isoformat() if eir.created_at else None,
    }


@router.post("", status_code=201)
def create_interchange(
    payload: InterchangeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bir gate_event icin yeni interchange (EIR) kaydi olustur."""
    ge = db.query(GateEvent).filter(GateEvent.id == payload.gate_event_id).first()
    if not ge:
        raise HTTPException(404, "Gate event bulunamadi")
    existing = (
        db.query(ContainerInterchange)
        .filter(ContainerInterchange.gate_event_id == payload.gate_event_id)
        .first()
    )
    if existing:
        raise HTTPException(409, "Bu gate event icin zaten bir interchange kaydi var")

    eir = ContainerInterchange(
        gate_event_id=payload.gate_event_id,
        konteyner_no=payload.konteyner_no,
        muhur_var=payload.muhur_var,
        muhur_no=payload.muhur_no,
        muhur_durumu=payload.muhur_durumu,
        on_hasarli=payload.on_hasarli, on_aciklama=payload.on_aciklama,
        arka_hasarli=payload.arka_hasarli, arka_aciklama=payload.arka_aciklama,
        sol_hasarli=payload.sol_hasarli, sol_aciklama=payload.sol_aciklama,
        sag_hasarli=payload.sag_hasarli, sag_aciklama=payload.sag_aciklama,
        ust_hasarli=payload.ust_hasarli, ust_aciklama=payload.ust_aciklama,
        alt_hasarli=payload.alt_hasarli, alt_aciklama=payload.alt_aciklama,
        ic_temiz=payload.ic_temiz, ic_aciklama=payload.ic_aciklama,
        genel_durum=payload.genel_durum,
        notlar=payload.notlar,
        olusturan_kullanici=current_user.kullanici_adi,
    )
    db.add(eir)
    db.flush()
    # Event log
    seviye = "warning" if eir.hasarli_bolge_sayisi > 0 or eir.muhur_durumu == "kirik" else "success"
    record_event(
        db,
        tip="interchange.created",
        mesaj=f"EIR {eir.konteyner_no}: {eir.genel_durum} · {eir.hasarli_bolge_sayisi} hasarlı bölge"
              + (f" · mühür {eir.muhur_durumu}" if eir.muhur_var or eir.muhur_durumu != 'yok' else ''),
        entity_tipi="interchange", entity_id=eir.id,
        kullanici=current_user.kullanici_adi, seviye=seviye,
        detaylar={"gate_event_id": eir.gate_event_id, "konteyner_no": eir.konteyner_no},
    )
    db.commit()
    db.refresh(eir)
    return _to_dict(eir)


@router.get("/by-gate-event/{gate_event_id}")
def get_by_gate_event(
    gate_event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bir gate event'e baglı interchange kaydi (varsa)."""
    eir = (
        db.query(ContainerInterchange)
        .filter(ContainerInterchange.gate_event_id == gate_event_id)
        .first()
    )
    if not eir:
        raise HTTPException(404, "Bu gate event icin EIR yok")
    return _to_dict(eir)
