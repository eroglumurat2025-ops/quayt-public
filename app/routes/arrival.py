"""
Quayt - Gemi/Tren Yanasma Talepleri (GYT) API
Faz 2C.1
"""

from datetime import datetime, date as date_type
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth import get_current_user, require_admin, require_operator
from app.events import record_event
from app.models import ArrivalRequest, Berth, BerthAllocation, User


router = APIRouter(prefix="/api/arrival", tags=["arrival-requests"])


# ============================================================
# Schemas
# ============================================================


SERVIS_PATTERN = "^(konteyner|roro|ropax|genel_yuk|sivi_yuk|tren|proje)$"


class ArrivalCreate(BaseModel):
    servis_tipi: str = Field(..., pattern=SERVIS_PATTERN)
    gemi_adi: str = Field(..., min_length=1, max_length=100)
    imo: Optional[int] = None
    acente: Optional[str] = Field(default=None, max_length=200)
    liner_kodu: Optional[str] = Field(default=None, max_length=50)
    varis_sefer_no: Optional[str] = Field(default=None, max_length=50)
    kalkis_sefer_no: Optional[str] = Field(default=None, max_length=50)
    eta: Optional[datetime] = None
    etd: Optional[datetime] = None
    yuk_tipi: Optional[str] = None
    yuk_miktar: Optional[float] = None
    yuk_birimi: Optional[str] = Field(default=None, max_length=20)
    aciklama: Optional[str] = None


class ArrivalUpdate(BaseModel):
    servis_tipi: Optional[str] = Field(default=None, pattern=SERVIS_PATTERN)
    acente: Optional[str] = None
    liner_kodu: Optional[str] = None
    varis_sefer_no: Optional[str] = None
    kalkis_sefer_no: Optional[str] = None
    eta: Optional[datetime] = None
    etd: Optional[datetime] = None
    yuk_tipi: Optional[str] = None
    yuk_miktar: Optional[float] = None
    yuk_birimi: Optional[str] = None
    aciklama: Optional[str] = None


class ArrivalApprove(BaseModel):
    """Onaylanirken opsiyonel berth atamasi yapilabilir."""
    berth_id: Optional[int] = None
    basla: Optional[datetime] = None
    bitis: Optional[datetime] = None


class CancelRequest(BaseModel):
    sebep: str = Field(..., min_length=3, max_length=500)


# ============================================================
# Helpers
# ============================================================


def _next_talep_no(db: Session) -> str:
    yil = datetime.utcnow().year
    prefix = f"GYT-{yil}-"
    last = (
        db.query(ArrivalRequest)
        .filter(ArrivalRequest.talep_no.like(prefix + "%"))
        .order_by(ArrivalRequest.talep_no.desc())
        .first()
    )
    n = 1
    if last:
        try:
            n = int(last.talep_no.split("-")[-1]) + 1
        except (ValueError, IndexError):
            n = (
                db.query(ArrivalRequest)
                .filter(ArrivalRequest.talep_no.like(prefix + "%"))
                .count() + 1
            )
    return f"{prefix}{n:06d}"


def _resp(a: ArrivalRequest) -> dict:
    return {
        "id": a.id, "talep_no": a.talep_no, "durum": a.durum,
        "servis_tipi": a.servis_tipi,
        "gemi_adi": a.gemi_adi, "imo": a.imo,
        "acente": a.acente, "liner_kodu": a.liner_kodu,
        "varis_sefer_no": a.varis_sefer_no, "kalkis_sefer_no": a.kalkis_sefer_no,
        "eta": a.eta.isoformat() if a.eta else None,
        "etd": a.etd.isoformat() if a.etd else None,
        "talep_tarihi": a.talep_tarihi.isoformat(),
        "onaylanma_tarihi": a.onaylanma_tarihi.isoformat() if a.onaylanma_tarihi else None,
        "yuk_tipi": a.yuk_tipi, "yuk_miktar": a.yuk_miktar, "yuk_birimi": a.yuk_birimi,
        "berth_allocation_id": a.berth_allocation_id,
        "berth_kod": (a.berth_allocation.berth.kod
                      if a.berth_allocation and a.berth_allocation.berth else None),
        "aciklama": a.aciklama,
        "olusturan_kullanici": a.olusturan_kullanici,
        "onaylayan_kullanici": a.onaylayan_kullanici,
        "iptal_sebebi": a.iptal_sebebi,
        "created_at": a.created_at.isoformat(),
    }


# ============================================================
# Endpoints
# ============================================================


@router.post("/requests", status_code=201)
def create_request(
    data: ArrivalCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Yeni GYT olustur (durum=acik)."""
    a = ArrivalRequest(
        talep_no=_next_talep_no(db),
        durum="acik",
        olusturan_kullanici=current_user.kullanici_adi,
        **data.model_dump(),
    )
    db.add(a); db.flush()
    record_event(
        db, tip="arrival.created",
        mesaj=f"GYT {a.talep_no}: {a.gemi_adi} ({a.servis_tipi})",
        entity_tipi="arrival_request", entity_id=a.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit(); db.refresh(a)
    return _resp(a)


@router.get("/requests")
def list_requests(
    durum: Optional[str] = None,
    servis_tipi: Optional[str] = None,
    acente: Optional[str] = None,
    gemi_adi: Optional[str] = None,
    from_date: Optional[date_type] = None,
    to_date: Optional[date_type] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(ArrivalRequest)
    if durum:
        q = q.filter(ArrivalRequest.durum == durum)
    if servis_tipi:
        q = q.filter(ArrivalRequest.servis_tipi == servis_tipi)
    if acente:
        q = q.filter(ArrivalRequest.acente.ilike(f"%{acente}%"))
    if gemi_adi:
        q = q.filter(ArrivalRequest.gemi_adi.ilike(f"%{gemi_adi}%"))
    if from_date:
        q = q.filter(ArrivalRequest.talep_tarihi >= datetime.combine(from_date, datetime.min.time()))
    if to_date:
        q = q.filter(ArrivalRequest.talep_tarihi <= datetime.combine(to_date, datetime.max.time()))

    rows = q.order_by(desc(ArrivalRequest.talep_tarihi)).limit(limit).all()
    return [_resp(r) for r in rows]


@router.get("/requests/{req_id}")
def get_request(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    a = db.query(ArrivalRequest).filter(ArrivalRequest.id == req_id).first()
    if not a:
        raise HTTPException(404, "GYT bulunamadi")
    return _resp(a)


@router.patch("/requests/{req_id}")
def update_request(
    req_id: int,
    data: ArrivalUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    a = db.query(ArrivalRequest).filter(ArrivalRequest.id == req_id).first()
    if not a:
        raise HTTPException(404, "GYT bulunamadi")
    if a.durum in ("kapali", "iptal"):
        raise HTTPException(400, f"Kapali/iptal GYT degistirilemez (durum={a.durum})")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(a, k, v)
    db.commit(); db.refresh(a)
    return _resp(a)


@router.post("/requests/{req_id}/approve")
def approve_request(
    req_id: int,
    data: ArrivalApprove,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """
    GYT onayla -> durum=onaylandi.
    Opsiyonel: berth_id verilirse otomatik BerthAllocation olusur.
    """
    a = db.query(ArrivalRequest).filter(ArrivalRequest.id == req_id).first()
    if not a:
        raise HTTPException(404, "GYT bulunamadi")
    if a.durum != "acik":
        raise HTTPException(400, f"Sadece 'acik' GYT onaylanabilir, mevcut: {a.durum}")

    a.durum = "onaylandi"
    a.onaylanma_tarihi = datetime.utcnow()
    a.onaylayan_kullanici = current_user.kullanici_adi

    # Opsiyonel berth atamasi
    if data.berth_id:
        berth = db.query(Berth).filter(Berth.id == data.berth_id).first()
        if not berth:
            raise HTTPException(404, "Rihtim bulunamadi")
        basla = data.basla or a.eta or datetime.utcnow()
        bitis = data.bitis or a.etd or basla.replace(hour=basla.hour + 8 if basla.hour < 16 else 23)

        # Cakisma kontrolu (basit)
        overlap = (
            db.query(BerthAllocation)
            .filter(
                BerthAllocation.berth_id == berth.id,
                BerthAllocation.durum != "iptal",
                BerthAllocation.basla < bitis,
                BerthAllocation.bitis > basla,
            )
            .first()
        )
        if overlap:
            raise HTTPException(
                400,
                f"Cakisma: {berth.kod} {basla.strftime('%d.%m %H:%M')}-"
                f"{bitis.strftime('%d.%m %H:%M')} araliginda {overlap.vessel_name}",
            )

        ba = BerthAllocation(
            berth_id=berth.id, vessel_name=a.gemi_adi, sefer_no=a.varis_sefer_no,
            imo=a.imo, acente=a.acente,
            basla=basla, bitis=bitis, eta=a.eta, etd=a.etd,
            durum="planli", servis_tipi=a.servis_tipi,
            aciklama=f"GYT {a.talep_no}",
            olusturan_kullanici=current_user.kullanici_adi,
        )
        db.add(ba); db.flush()
        a.berth_allocation_id = ba.id

    record_event(
        db, tip="arrival.approved",
        mesaj=f"GYT {a.talep_no} onaylandi" + (f" -> {a.berth_allocation.berth.kod}" if a.berth_allocation else ""),
        entity_tipi="arrival_request", entity_id=a.id,
        kullanici=current_user.kullanici_adi, seviye="success",
    )
    db.commit(); db.refresh(a)
    return _resp(a)


@router.post("/requests/{req_id}/start-operation")
def start_operation(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Operasyon baslat: onaylandi -> operasyonda."""
    a = db.query(ArrivalRequest).filter(ArrivalRequest.id == req_id).first()
    if not a:
        raise HTTPException(404, "GYT bulunamadi")
    if a.durum != "onaylandi":
        raise HTTPException(400, f"Operasyon icin durum 'onaylandi' olmali, mevcut: {a.durum}")
    a.durum = "operasyonda"
    if a.berth_allocation:
        a.berth_allocation.durum = "yanasti"
        a.berth_allocation.ata = datetime.utcnow()
    record_event(
        db, tip="arrival.operation_started",
        mesaj=f"GYT {a.talep_no} operasyona alindi",
        entity_tipi="arrival_request", entity_id=a.id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit(); db.refresh(a)
    return _resp(a)


@router.post("/requests/{req_id}/complete")
def complete_request(
    req_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Operasyon tamamla: operasyonda -> tamamlandi/kapali."""
    a = db.query(ArrivalRequest).filter(ArrivalRequest.id == req_id).first()
    if not a:
        raise HTTPException(404, "GYT bulunamadi")
    if a.durum not in ("operasyonda", "onaylandi"):
        raise HTTPException(400, f"Tamamlamak icin operasyonda/onaylandi olmali, mevcut: {a.durum}")
    a.durum = "tamamlandi"
    if a.berth_allocation:
        a.berth_allocation.durum = "tamamlandi"
        a.berth_allocation.atd = datetime.utcnow()
    record_event(
        db, tip="arrival.completed",
        mesaj=f"GYT {a.talep_no} tamamlandi",
        entity_tipi="arrival_request", entity_id=a.id,
        kullanici=current_user.kullanici_adi, seviye="success",
    )
    db.commit(); db.refresh(a)
    return _resp(a)


@router.post("/requests/{req_id}/cancel")
def cancel_request(
    req_id: int,
    data: CancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    a = db.query(ArrivalRequest).filter(ArrivalRequest.id == req_id).first()
    if not a:
        raise HTTPException(404, "GYT bulunamadi")
    if a.durum in ("tamamlandi", "kapali", "iptal"):
        raise HTTPException(400, f"Iptal edilemez, durum: {a.durum}")
    a.durum = "iptal"
    a.iptal_sebebi = data.sebep
    if a.berth_allocation and a.berth_allocation.durum != "tamamlandi":
        a.berth_allocation.durum = "iptal"
    record_event(
        db, tip="arrival.cancelled",
        mesaj=f"GYT {a.talep_no} iptal: {data.sebep[:60]}",
        entity_tipi="arrival_request", entity_id=a.id,
        kullanici=current_user.kullanici_adi, seviye="warning",
    )
    db.commit(); db.refresh(a)
    return _resp(a)
