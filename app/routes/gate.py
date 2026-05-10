"""
Quayt - Gate (Kapi) API Routes
Faz 2B.2: gate-in / gate-out kayitlari ve listesi.

Endpoints:
    POST   /api/gate/events/in              gate-in (operator+)
    POST   /api/gate/events/out             gate-out (operator+)
    POST   /api/gate/events/{id}/iptal      hatali kayit iptal (admin)
    GET    /api/gate/events                 liste (filtreli)
    GET    /api/gate/events/{id}            tek event detay
    GET    /api/gate/in-yard                halen yard'da olan konteynerler
                                            (gate-in var, gate-out yok)
"""

from datetime import datetime, date as date_type, timedelta
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth import get_current_user, require_admin, require_operator
from app.events import record_event
from app.models import (
    GateEvent, Container, ContainerSlotAssignment, YardSlot, User,
)


router = APIRouter(prefix="/api/gate", tags=["gate"])


# ============================================================
# Schemas
# ============================================================


class GateInRequest(BaseModel):
    container_id: int
    tir_plaka: Optional[str] = Field(default=None, max_length=20)
    surucu_ad: Optional[str] = Field(default=None, max_length=100)
    surucu_kimlik: Optional[str] = Field(default=None, max_length=20)
    nakliye_firmasi: Optional[str] = Field(default=None, max_length=200)
    acente: Optional[str] = Field(default=None, max_length=200)
    kapi_no: str = Field(default="main", max_length=20)
    # Tasima modu (default kara_yolu)
    transport_mode: str = Field(
        default="kara_yolu", pattern="^(kara_yolu|demir_yolu|deniz_yolu)$",
    )
    # Demir yolu icin ek alanlar (transport_mode='demir_yolu' ise)
    vagon_no: Optional[str] = Field(default=None, max_length=30)
    tren_no: Optional[str] = Field(default=None, max_length=30)
    # Opsiyonel: gate-in sirasinda direkt slot ata
    slot_id: Optional[int] = None
    aciklama: Optional[str] = None
    zaman: Optional[datetime] = None  # girilmezse now()

class GateInManualRequest(BaseModel):
    """Listede yoksa konteyner no ile gate-in (manuel)."""
    konteyner_no: str = Field(..., min_length=4, max_length=20)
    # Konteyner DB'de yoksa, asgari bilgilerle yeni kayit acmak icin gerekli alanlar.
    tip: Optional[str] = Field(default=None, max_length=10)   # 20/40/45
    durum: Optional[str] = Field(default=None, max_length=10) # dolu/bos
    sinif: Optional[str] = Field(default="gp", max_length=10)

    tir_plaka: Optional[str] = Field(default=None, max_length=20)
    surucu_ad: Optional[str] = Field(default=None, max_length=100)
    surucu_kimlik: Optional[str] = Field(default=None, max_length=20)
    nakliye_firmasi: Optional[str] = Field(default=None, max_length=200)
    acente: Optional[str] = Field(default=None, max_length=200)
    kapi_no: str = Field(default="main", max_length=20)
    transport_mode: str = Field(
        default="kara_yolu", pattern="^(kara_yolu|demir_yolu|deniz_yolu)$",
    )
    vagon_no: Optional[str] = Field(default=None, max_length=30)
    tren_no: Optional[str] = Field(default=None, max_length=30)
    slot_id: Optional[int] = None
    aciklama: Optional[str] = None
    zaman: Optional[datetime] = None


class GateOutRequest(BaseModel):
    container_id: int
    tir_plaka: Optional[str] = Field(default=None, max_length=20)
    surucu_ad: Optional[str] = Field(default=None, max_length=100)
    surucu_kimlik: Optional[str] = Field(default=None, max_length=20)
    nakliye_firmasi: Optional[str] = Field(default=None, max_length=200)
    kapi_no: str = Field(default="main", max_length=20)
    transport_mode: str = Field(
        default="kara_yolu", pattern="^(kara_yolu|demir_yolu|deniz_yolu)$",
    )
    vagon_no: Optional[str] = Field(default=None, max_length=30)
    tren_no: Optional[str] = Field(default=None, max_length=30)
    # Yard'daki aktif slot atamasi varsa otomatik tahliye edilir
    auto_release_slot: bool = True
    aciklama: Optional[str] = None
    zaman: Optional[datetime] = None


class GateCancelRequest(BaseModel):
    sebep: str = Field(..., min_length=3, max_length=500)


class GateEventResponse(BaseModel):
    id: int
    tip: str
    container_id: int
    container_no: Optional[str] = None
    tir_plaka: Optional[str] = None
    surucu_ad: Optional[str] = None
    surucu_kimlik: Optional[str] = None
    nakliye_firmasi: Optional[str] = None
    acente: Optional[str] = None
    kapi_no: str
    transport_mode: str = "kara_yolu"
    vagon_no: Optional[str] = None
    tren_no: Optional[str] = None
    yard_assignment_id: Optional[int] = None
    yard_slot_kod: Optional[str] = None
    aciklama: Optional[str] = None
    zaman: datetime
    gate_kullanici: Optional[str] = None
    created_at: datetime
    # Hareket anindaki anlik goruntu (manifest/BL ile uyumlu)
    konteyner_durum: Optional[str] = None
    rejim: Optional[str] = None


# ============================================================
# Helpers
# ============================================================


def _gate_snapshot_durum_rejim(container: Container) -> tuple[Optional[str], Optional[str]]:
    """Gate kaydina yazilacak dolu/bos ve rejim: once konteyner, rejim yoksa BL."""
    durum = (container.durum or "").strip() or None
    rejim = (container.rejim or "").strip() or None
    if not rejim and container.bl_id:
        bl = getattr(container, "bl", None)
        if bl is not None and getattr(bl, "rejim", None):
            rejim = (bl.rejim or "").strip() or None
    return durum, rejim


def _resp(ev: GateEvent) -> GateEventResponse:
    return GateEventResponse(
        id=ev.id,
        tip=ev.tip,
        container_id=ev.container_id,
        container_no=ev.container.konteyner_no if ev.container else None,
        tir_plaka=ev.tir_plaka,
        surucu_ad=ev.surucu_ad,
        surucu_kimlik=ev.surucu_kimlik,
        nakliye_firmasi=ev.nakliye_firmasi,
        acente=ev.acente,
        kapi_no=ev.kapi_no,
        transport_mode=getattr(ev, "transport_mode", None) or "kara_yolu",
        vagon_no=getattr(ev, "vagon_no", None),
        tren_no=getattr(ev, "tren_no", None),
        yard_assignment_id=ev.yard_assignment_id,
        yard_slot_kod=(
            ev.yard_assignment.slot.kod
            if (ev.yard_assignment and ev.yard_assignment.slot)
            else None
        ),
        aciklama=ev.aciklama,
        zaman=ev.zaman,
        gate_kullanici=ev.gate_kullanici,
        created_at=ev.created_at,
        konteyner_durum=getattr(ev, "konteyner_durum", None),
        rejim=getattr(ev, "rejim", None),
    )


def _container_currently_in_yard(db: Session, container_id: int) -> bool:
    """gate-in var, gate-out yok mu?"""
    last = (
        db.query(GateEvent)
        .filter(
            GateEvent.container_id == container_id,
            GateEvent.tip.in_(("gate_in", "gate_out")),
        )
        .order_by(GateEvent.zaman.desc())
        .first()
    )
    return bool(last and last.tip == "gate_in")


# ============================================================
# Gate-in
# ============================================================


@router.post("/events/in", response_model=GateEventResponse, status_code=201)
def gate_in(
    data: GateInRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """
    Gate-in kaydi: konteyner limana giris yapti.
    Eger konteyner zaten icerideyse (onceki gate-in var, gate-out yok) → 400.

    Opsiyonel slot_id verilirse Yard'a direkt yerlestirilir
    (atama yapilamazsa hata, gate-in iptal).
    """
    container = db.query(Container).filter(Container.id == data.container_id).first()
    if not container:
        raise HTTPException(404, "Konteyner bulunamadi")

    if _container_currently_in_yard(db, data.container_id):
        raise HTTPException(
            400,
            f"{container.konteyner_no} zaten icerde (gate-in var, gate-out yok). "
            f"Once gate-out yapin.",
        )

    yard_assignment_id = None
    if data.slot_id:
        slot = db.query(YardSlot).filter(YardSlot.id == data.slot_id).first()
        if not slot:
            raise HTTPException(404, "Slot bulunamadi")
        if not slot.aktif:
            raise HTTPException(400, "Slot kapali")

        # Slot dolu mu?
        other = (
            db.query(ContainerSlotAssignment)
            .filter(
                ContainerSlotAssignment.slot_id == slot.id,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .first()
        )
        if other:
            raise HTTPException(400, f"Slot {slot.kod} zaten dolu")

        # Container baska slotta aktif mi (yard kayit hatasi)?
        cur = (
            db.query(ContainerSlotAssignment)
            .filter(
                ContainerSlotAssignment.container_id == container.id,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .first()
        )
        if cur:
            raise HTTPException(
                400,
                f"Konteyner zaten yard'da yerlesik (atama #{cur.id})",
            )

        a = ContainerSlotAssignment(
            container_id=container.id,
            slot_id=slot.id,
            gate_in_tarihi=data.zaman or now_utc(),
            yerlestirme_kullanici=current_user.kullanici_adi,
            aciklama="Gate-in ile birlikte yerlestirildi",
        )
        db.add(a)
        db.flush()
        yard_assignment_id = a.id

    snap_durum, snap_rejim = _gate_snapshot_durum_rejim(container)
    ev = GateEvent(
        tip="gate_in",
        container_id=container.id,
        tir_plaka=data.tir_plaka,
        surucu_ad=data.surucu_ad,
        surucu_kimlik=data.surucu_kimlik,
        nakliye_firmasi=data.nakliye_firmasi,
        acente=data.acente,
        kapi_no=data.kapi_no,
        transport_mode=data.transport_mode,
        vagon_no=data.vagon_no,
        tren_no=data.tren_no,
        yard_assignment_id=yard_assignment_id,
        aciklama=data.aciklama,
        zaman=data.zaman or now_utc(),
        gate_kullanici=current_user.kullanici_adi,
        konteyner_durum=snap_durum,
        rejim=snap_rejim,
    )
    db.add(ev)
    db.flush()
    # Demir yolu icin mesaja vagon_no ekle
    mode_label = {"kara_yolu": "TIR", "demir_yolu": "VAGON", "deniz_yolu": "GEMI"}.get(data.transport_mode, "TIR")
    refer = data.tir_plaka or data.vagon_no or "?"
    record_event(
        db,
        tip="gate.gate_in",
        mesaj=f"GATE-IN ({mode_label}): {container.konteyner_no} ({refer})",
        entity_tipi="container", entity_id=container.id,
        kullanici=current_user.kullanici_adi, seviye="success",
        detaylar={
            "plaka": data.tir_plaka, "container_no": container.konteyner_no,
            "transport_mode": data.transport_mode,
            "vagon_no": data.vagon_no, "tren_no": data.tren_no,
            "konteyner_durum": snap_durum, "rejim": snap_rejim,
        },
    )
    db.commit()
    db.refresh(ev)
    return _resp(ev)

@router.post("/events/in-manual", response_model=GateEventResponse, status_code=201)
def gate_in_manual(
    data: GateInManualRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Manuel gate-in: konteyner DB'de yoksa asgari bilgilerle kayit ac."""
    cont_no = data.konteyner_no.strip().upper()
    if not cont_no:
        raise HTTPException(400, "Konteyner no bos olamaz")

    container = (
        db.query(Container)
        .filter(Container.konteyner_no == cont_no)
        .order_by(Container.created_at.desc())
        .first()
    )

    # DB'de yoksa yeni konteyner olustur (asgari zorunlu alanlar ile)
    if not container:
        if not data.tip or not data.durum:
            raise HTTPException(400, "Konteyner listede yok. Tip ve durum secip tekrar deneyin.")
        container = Container(
            konteyner_no=cont_no,
            tip=str(data.tip),
            sinif=(data.sinif or "gp"),
            durum=str(data.durum),
        )
        db.add(container)
        db.flush()

    # Iceride mi? (gate-in varken gate-out yoksa)
    if _container_currently_in_yard(db, container.id):
        raise HTTPException(
            400,
            f"{container.konteyner_no} zaten icerde (gate-in var, gate-out yok). Once gate-out yapin.",
        )

    # Normal gate-in ile ayni akisi kullan: slot_id vs.
    data_in = GateInRequest(
        container_id=container.id,
        tir_plaka=data.tir_plaka,
        surucu_ad=data.surucu_ad,
        surucu_kimlik=data.surucu_kimlik,
        nakliye_firmasi=data.nakliye_firmasi,
        acente=data.acente,
        kapi_no=data.kapi_no,
        transport_mode=data.transport_mode,
        vagon_no=data.vagon_no,
        tren_no=data.tren_no,
        slot_id=data.slot_id,
        aciklama=data.aciklama,
        zaman=data.zaman,
    )
    # do not duplicate logic: call existing function body by inlining minimal
    return gate_in(data_in, db=db, current_user=current_user)


@router.post("/events/out", response_model=GateEventResponse, status_code=201)
def gate_out(
    data: GateOutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """
    Gate-out kaydi: konteyner limandan cikis yapti.
    Eger konteyner icerde degilse (onceki gate-in yok) → 400.

    auto_release_slot=True (default) ve yard'da aktif atamasi varsa otomatik
    tahliye edilir (ContainerSlotAssignment.gate_out_tarihi doldurulur).
    """
    container = db.query(Container).filter(Container.id == data.container_id).first()
    if not container:
        raise HTTPException(404, "Konteyner bulunamadi")

    if not _container_currently_in_yard(db, data.container_id):
        raise HTTPException(
            400,
            f"{container.konteyner_no} icerde gozukmuyor (gate-in yok). "
            f"Once gate-in yapin.",
        )

    zaman = data.zaman or now_utc()
    yard_assignment_id = None

    if data.auto_release_slot:
        active_a = (
            db.query(ContainerSlotAssignment)
            .filter(
                ContainerSlotAssignment.container_id == container.id,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .first()
        )
        if active_a:
            active_a.gate_out_tarihi = zaman
            active_a.cikis_kullanici = current_user.kullanici_adi
            yard_assignment_id = active_a.id
            db.flush()

    snap_durum, snap_rejim = _gate_snapshot_durum_rejim(container)
    ev = GateEvent(
        tip="gate_out",
        container_id=container.id,
        tir_plaka=data.tir_plaka,
        surucu_ad=data.surucu_ad,
        surucu_kimlik=data.surucu_kimlik,
        nakliye_firmasi=data.nakliye_firmasi,
        kapi_no=data.kapi_no,
        transport_mode=data.transport_mode,
        vagon_no=data.vagon_no,
        tren_no=data.tren_no,
        yard_assignment_id=yard_assignment_id,
        aciklama=data.aciklama,
        zaman=zaman,
        gate_kullanici=current_user.kullanici_adi,
        konteyner_durum=snap_durum,
        rejim=snap_rejim,
    )
    db.add(ev)
    db.flush()
    mode_label = {"kara_yolu": "TIR", "demir_yolu": "VAGON", "deniz_yolu": "GEMI"}.get(data.transport_mode, "TIR")
    refer = data.tir_plaka or data.vagon_no or "?"
    record_event(
        db,
        tip="gate.gate_out",
        mesaj=f"GATE-OUT ({mode_label}): {container.konteyner_no} ({refer})",
        entity_tipi="container", entity_id=container.id,
        kullanici=current_user.kullanici_adi, seviye="info",
        detaylar={
            "plaka": data.tir_plaka, "auto_release": data.auto_release_slot,
            "konteyner_durum": snap_durum, "rejim": snap_rejim,
        },
    )
    db.commit()
    db.refresh(ev)
    return _resp(ev)


@router.post("/events/{event_id}/iptal", response_model=GateEventResponse)
def cancel_gate_event(
    event_id: int,
    data: GateCancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Hatali gate kaydi icin yeni bir 'iptal' eventi olustur (admin).
    Orijinal kayit silinmez (audit).
    """
    orig = db.query(GateEvent).filter(GateEvent.id == event_id).first()
    if not orig:
        raise HTTPException(404, "Event bulunamadi")
    if orig.tip == "iptal":
        raise HTTPException(400, "Iptal eventi tekrar iptal edilemez")

    ev = GateEvent(
        tip="iptal",
        container_id=orig.container_id,
        tir_plaka=orig.tir_plaka,
        kapi_no=orig.kapi_no,
        aciklama=f"#{orig.id} ({orig.tip}) iptal edildi: {data.sebep}",
        zaman=now_utc(),
        gate_kullanici=current_user.kullanici_adi,
        konteyner_durum=getattr(orig, "konteyner_durum", None),
        rejim=getattr(orig, "rejim", None),
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return _resp(ev)


@router.get("/events", response_model=list[GateEventResponse])
def list_events(
    container_id: Optional[int] = None,
    tip: Optional[str] = None,
    kapi_no: Optional[str] = None,
    tir_plaka: Optional[str] = None,
    transport_mode: Optional[str] = None,
    vagon_no: Optional[str] = None,
    tren_no: Optional[str] = None,
    tarih: Optional[date_type] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gate olaylarini listele (filtreli)."""
    q = db.query(GateEvent)
    if container_id:
        q = q.filter(GateEvent.container_id == container_id)
    if tip:
        q = q.filter(GateEvent.tip == tip)
    if kapi_no:
        q = q.filter(GateEvent.kapi_no == kapi_no)
    if tir_plaka:
        q = q.filter(GateEvent.tir_plaka.ilike(f"%{tir_plaka}%"))
    if transport_mode:
        q = q.filter(GateEvent.transport_mode == transport_mode)
    if vagon_no:
        q = q.filter(GateEvent.vagon_no.ilike(f"%{vagon_no}%"))
    if tren_no:
        q = q.filter(GateEvent.tren_no.ilike(f"%{tren_no}%"))
    if tarih:
        q = q.filter(func.date(GateEvent.zaman) == tarih)

    rows = q.order_by(GateEvent.zaman.desc()).limit(limit).all()
    return [_resp(r) for r in rows]


@router.get("/rail-summary")
def rail_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Demir yolu ozeti — bugun/dun/bu hafta vagon hareketleri.

    Demir Yolu sayfasinin ust kismindaki KPI kartlari icin.
    """
    today = datetime.utcnow().date()
    week_start = today - timedelta(days=7)

    rail_q = db.query(GateEvent).filter(GateEvent.transport_mode == "demir_yolu")

    bugun_giris = rail_q.filter(
        GateEvent.tip == "gate_in",
        func.date(GateEvent.zaman) == today,
    ).count()
    bugun_cikis = rail_q.filter(
        GateEvent.tip == "gate_out",
        func.date(GateEvent.zaman) == today,
    ).count()
    hafta_toplam = rail_q.filter(
        func.date(GateEvent.zaman) >= week_start,
    ).count()
    aktif_tren = (
        rail_q.filter(GateEvent.tren_no.isnot(None))
        .filter(GateEvent.tren_no != "")
        .filter(func.date(GateEvent.zaman) == today)
        .with_entities(func.count(func.distinct(GateEvent.tren_no)))
        .scalar() or 0
    )

    return {
        "bugun_giris": bugun_giris,
        "bugun_cikis": bugun_cikis,
        "hafta_toplam": hafta_toplam,
        "bugun_aktif_tren": aktif_tren,
    }


@router.get("/events/{event_id}", response_model=GateEventResponse)
def get_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ev = db.query(GateEvent).filter(GateEvent.id == event_id).first()
    if not ev:
        raise HTTPException(404, "Event bulunamadi")
    return _resp(ev)


@router.get("/in-yard")
def list_in_yard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Halen icerde olan konteynerler:
    Her konteyner icin son event 'gate_in' ise icerdedir.
    """
    # Her container icin en son event'i tek query ile al
    sub = (
        db.query(
            GateEvent.container_id,
            func.max(GateEvent.zaman).label("max_zaman"),
        )
        .filter(GateEvent.tip.in_(("gate_in", "gate_out")))
        .group_by(GateEvent.container_id)
        .subquery()
    )
    last_events = (
        db.query(GateEvent)
        .join(
            sub,
            and_(
                GateEvent.container_id == sub.c.container_id,
                GateEvent.zaman == sub.c.max_zaman,
            ),
        )
        .filter(GateEvent.tip == "gate_in")
        .order_by(GateEvent.zaman.desc())
        .all()
    )
    result = []
    for ev in last_events:
        result.append({
            "container_id": ev.container_id,
            "container_no": ev.container.konteyner_no if ev.container else None,
            "konteyner_tip": ev.container.tip if ev.container else None,
            "konteyner_durum": ev.container.durum if ev.container else None,
            "gate_in_zamani": ev.zaman.isoformat(),
            "tir_plaka": ev.tir_plaka,
            "surucu_ad": ev.surucu_ad,
            "kapi_no": ev.kapi_no,
            "yard_slot_kod": (
                ev.yard_assignment.slot.kod
                if (ev.yard_assignment and ev.yard_assignment.slot)
                else None
            ),
        })
    return {"toplam": len(result), "konteynerler": result}
