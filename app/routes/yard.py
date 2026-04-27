"""
Quayt - Yard (Saha) Yonetim API
Faz 2B.1: blok, slot ve konteyner-slot atamalari.

Endpoints:
    POST   /api/yard/blocks                              create block
    GET    /api/yard/blocks                              list blocks (with occupancy)
    GET    /api/yard/blocks/{id}                         block detail
    PATCH  /api/yard/blocks/{id}                         update block (admin)
    POST   /api/yard/blocks/{id}/slots/bulk              create slot grid
    GET    /api/yard/blocks/{id}/slots                   list slots in block

    POST   /api/yard/assignments                         assign container to slot
    POST   /api/yard/assignments/{id}/release            release slot (gate-out)
    GET    /api/yard/assignments                         list (active or all)
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import and_
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth import get_current_user, require_admin, require_operator
from app.models import (
    YardBlock, YardSlot, ContainerSlotAssignment, Container, User,
)


router = APIRouter(prefix="/api/yard", tags=["yard"])


# ============================================================
# Schemas
# ============================================================


class YardBlockCreate(BaseModel):
    kod: str = Field(..., min_length=1, max_length=20)
    ad: str = Field(..., min_length=1, max_length=100)
    tip: str = Field(default="genel", pattern="^(genel|reefer|imo|oog|bos)$")
    max_sira: int = Field(..., ge=1, le=200)
    max_kolon: int = Field(..., ge=1, le=200)
    max_yukseklik: int = Field(default=1, ge=1, le=10)
    aciklama: Optional[str] = None


class YardBlockUpdate(BaseModel):
    ad: Optional[str] = Field(default=None, max_length=100)
    tip: Optional[str] = Field(default=None, pattern="^(genel|reefer|imo|oog|bos)$")
    aciklama: Optional[str] = None
    aktif: Optional[bool] = None


class YardBlockResponse(BaseModel):
    id: int
    kod: str
    ad: str
    tip: str
    max_sira: int
    max_kolon: int
    max_yukseklik: int
    kapasite: int
    aciklama: Optional[str] = None
    aktif: bool
    created_at: datetime

    class Config:
        from_attributes = True


class YardBlockSummary(BaseModel):
    id: int
    kod: str
    ad: str
    tip: str
    max_sira: int
    max_kolon: int
    max_yukseklik: int
    kapasite: int
    slot_sayisi: int
    dolu_slot: int
    bos_slot: int
    doluluk_pct: float
    aktif: bool


class SlotBulkCreate(BaseModel):
    """Bos blok'a 3D izgara halinde slotlar ekle. Idempotent — varolanlari atlar."""
    overwrite: bool = False  # True ise once tum slotlari sil


class YardSlotResponse(BaseModel):
    id: int
    block_id: int
    sira: int
    kolon: int
    kat: int
    kod: str
    aktif: bool
    dolu: bool = False
    container_no: Optional[str] = None
    assignment_id: Optional[int] = None

    class Config:
        from_attributes = True


class AssignmentCreate(BaseModel):
    container_id: int
    slot_id: int
    gate_in_tarihi: Optional[datetime] = None
    aciklama: Optional[str] = None


class AssignmentReleaseRequest(BaseModel):
    gate_out_tarihi: Optional[datetime] = None
    aciklama: Optional[str] = None


class AssignmentResponse(BaseModel):
    id: int
    container_id: int
    container_no: Optional[str] = None
    slot_id: int
    slot_kod: Optional[str] = None
    block_kod: Optional[str] = None
    gate_in_tarihi: datetime
    gate_out_tarihi: Optional[datetime] = None
    aktif: bool
    aciklama: Optional[str] = None
    yerlestirme_kullanici: Optional[str] = None
    cikis_kullanici: Optional[str] = None
    created_at: datetime


# ============================================================
# Helpers
# ============================================================


def _slot_kod(block_kod: str, sira: int, kolon: int, kat: int) -> str:
    """Generate human-readable slot code: 'A1-03-02-01'."""
    return f"{block_kod}-{sira:02d}-{kolon:02d}-{kat:02d}"


def _block_summary(block: YardBlock, db: Session) -> YardBlockSummary:
    """Compute occupancy stats for a block."""
    slot_count = db.query(YardSlot).filter(YardSlot.block_id == block.id).count()
    dolu = (
        db.query(ContainerSlotAssignment)
        .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
        .filter(
            YardSlot.block_id == block.id,
            ContainerSlotAssignment.gate_out_tarihi.is_(None),
        )
        .count()
    )
    bos = slot_count - dolu
    pct = round((dolu / slot_count) * 100, 1) if slot_count else 0.0
    return YardBlockSummary(
        id=block.id, kod=block.kod, ad=block.ad, tip=block.tip,
        max_sira=block.max_sira, max_kolon=block.max_kolon,
        max_yukseklik=block.max_yukseklik, kapasite=block.kapasite,
        slot_sayisi=slot_count, dolu_slot=dolu, bos_slot=bos,
        doluluk_pct=pct, aktif=block.aktif,
    )


# ============================================================
# Block endpoints
# ============================================================


@router.post("/blocks", response_model=YardBlockResponse, status_code=201)
def create_block(
    data: YardBlockCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Yeni saha bloku tanımla. Slot izgarası ayrıca /slots/bulk ile yaratılır."""
    if db.query(YardBlock).filter(YardBlock.kod == data.kod).first():
        raise HTTPException(400, f"Blok kodu '{data.kod}' zaten var")
    blk = YardBlock(**data.model_dump())
    db.add(blk)
    db.commit()
    db.refresh(blk)
    return YardBlockResponse.model_validate(blk)


@router.get("/blocks", response_model=list[YardBlockSummary])
def list_blocks(
    aktif_only: bool = True,
    tip: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Blok listesi + doluluk özeti (her blok icin slot/dolu/bos sayilari)."""
    q = db.query(YardBlock)
    if aktif_only:
        q = q.filter(YardBlock.aktif.is_(True))
    if tip:
        q = q.filter(YardBlock.tip == tip)
    return [_block_summary(b, db) for b in q.order_by(YardBlock.kod).all()]


@router.get("/blocks/{block_id}", response_model=YardBlockSummary)
def get_block(
    block_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    blk = db.query(YardBlock).filter(YardBlock.id == block_id).first()
    if not blk:
        raise HTTPException(404, "Blok bulunamadi")
    return _block_summary(blk, db)


@router.patch("/blocks/{block_id}", response_model=YardBlockResponse)
def update_block(
    block_id: int,
    data: YardBlockUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    blk = db.query(YardBlock).filter(YardBlock.id == block_id).first()
    if not blk:
        raise HTTPException(404, "Blok bulunamadi")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(blk, k, v)
    db.commit()
    db.refresh(blk)
    return YardBlockResponse.model_validate(blk)


# ============================================================
# Slot endpoints
# ============================================================


@router.post("/blocks/{block_id}/slots/bulk", status_code=201)
def create_slot_grid(
    block_id: int,
    data: SlotBulkCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Bir blok icin 3D slot izgarasi olusturur (max_sira × max_kolon × max_yukseklik).
    overwrite=True verilirse mevcut slotlari (ve onlarin atamalarini) once siler.
    Aksi halde idempotent: yalnizca eksik kombinasyonlari ekler.
    """
    blk = db.query(YardBlock).filter(YardBlock.id == block_id).first()
    if not blk:
        raise HTTPException(404, "Blok bulunamadi")

    if data.overwrite:
        # Cascade existing slots (assignments do NOT cascade — guard against active)
        active = (
            db.query(ContainerSlotAssignment)
            .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
            .filter(
                YardSlot.block_id == block_id,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .count()
        )
        if active:
            raise HTTPException(
                400, f"Aktif {active} atama var, once tahliye edin (gate-out)"
            )
        db.query(YardSlot).filter(YardSlot.block_id == block_id).delete()
        db.flush()

    # Mevcut pozisyonlari topla
    existing = {
        (s.sira, s.kolon, s.kat)
        for s in db.query(YardSlot).filter(YardSlot.block_id == block_id).all()
    }

    added = 0
    for sira in range(1, blk.max_sira + 1):
        for kolon in range(1, blk.max_kolon + 1):
            for kat in range(1, blk.max_yukseklik + 1):
                if (sira, kolon, kat) in existing:
                    continue
                db.add(YardSlot(
                    block_id=block_id,
                    sira=sira, kolon=kolon, kat=kat,
                    kod=_slot_kod(blk.kod, sira, kolon, kat),
                    aktif=True,
                ))
                added += 1

    db.commit()
    return {
        "block_id": block_id,
        "added": added,
        "total_slots": db.query(YardSlot).filter(YardSlot.block_id == block_id).count(),
        "kapasite": blk.kapasite,
    }


@router.get("/blocks/{block_id}/slots", response_model=list[YardSlotResponse])
def list_block_slots(
    block_id: int,
    only_empty: bool = False,
    only_full: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Bir bloktaki slotlarin durumu (dolu/bos + dolu olanlarda konteyner no).
    only_empty / only_full ile filtrelenebilir.
    """
    if not db.query(YardBlock).filter(YardBlock.id == block_id).first():
        raise HTTPException(404, "Blok bulunamadi")

    slots = (
        db.query(YardSlot)
        .filter(YardSlot.block_id == block_id)
        .order_by(YardSlot.sira, YardSlot.kolon, YardSlot.kat)
        .all()
    )
    if not slots:
        return []

    # Aktif atamalari tek query'de cek
    active_map: dict[int, ContainerSlotAssignment] = {}
    active_rows = (
        db.query(ContainerSlotAssignment)
        .filter(
            ContainerSlotAssignment.slot_id.in_([s.id for s in slots]),
            ContainerSlotAssignment.gate_out_tarihi.is_(None),
        )
        .all()
    )
    for a in active_rows:
        active_map[a.slot_id] = a

    result: list[YardSlotResponse] = []
    for s in slots:
        a = active_map.get(s.id)
        cont_no = a.container.konteyner_no if (a and a.container) else None
        full = a is not None
        if only_empty and full:
            continue
        if only_full and not full:
            continue
        result.append(YardSlotResponse(
            id=s.id, block_id=s.block_id,
            sira=s.sira, kolon=s.kolon, kat=s.kat,
            kod=s.kod, aktif=s.aktif,
            dolu=full, container_no=cont_no,
            assignment_id=(a.id if a else None),
        ))
    return result


# ============================================================
# Assignment endpoints
# ============================================================


def _assignment_response(a: ContainerSlotAssignment) -> AssignmentResponse:
    return AssignmentResponse(
        id=a.id,
        container_id=a.container_id,
        container_no=a.container.konteyner_no if a.container else None,
        slot_id=a.slot_id,
        slot_kod=a.slot.kod if a.slot else None,
        block_kod=(a.slot.block.kod if (a.slot and a.slot.block) else None),
        gate_in_tarihi=a.gate_in_tarihi,
        gate_out_tarihi=a.gate_out_tarihi,
        aktif=a.aktif,
        aciklama=a.aciklama,
        yerlestirme_kullanici=a.yerlestirme_kullanici,
        cikis_kullanici=a.cikis_kullanici,
        created_at=a.created_at,
    )


@router.post("/assignments", response_model=AssignmentResponse, status_code=201)
def create_assignment(
    data: AssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """
    Konteyneri bir slota yerlestir (gate-in).
    Kontroller:
      - container ve slot mevcut olmali
      - slot aktif ve bos olmali
      - container halen baska bir slotta aktif degilse (cifte yerlesim engelle)
    """
    container = db.query(Container).filter(Container.id == data.container_id).first()
    if not container:
        raise HTTPException(404, "Konteyner bulunamadi")

    slot = db.query(YardSlot).filter(YardSlot.id == data.slot_id).first()
    if not slot:
        raise HTTPException(404, "Slot bulunamadi")
    if not slot.aktif:
        raise HTTPException(400, "Slot kapali (aktif degil)")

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
        raise HTTPException(
            400,
            f"Slot {slot.kod} zaten dolu (atama #{other.id})",
        )

    # Container baska slotta aktif mi?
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
            f"Konteyner zaten yerlesik (atama #{cur.id} slot={cur.slot.kod if cur.slot else '?'})",
        )

    a = ContainerSlotAssignment(
        container_id=container.id,
        slot_id=slot.id,
        gate_in_tarihi=data.gate_in_tarihi or datetime.utcnow(),
        aciklama=data.aciklama,
        yerlestirme_kullanici=current_user.kullanici_adi,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return _assignment_response(a)


@router.post("/assignments/{assignment_id}/release", response_model=AssignmentResponse)
def release_assignment(
    assignment_id: int,
    data: AssignmentReleaseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Slot tahliyesi (gate-out)."""
    a = db.query(ContainerSlotAssignment).filter(
        ContainerSlotAssignment.id == assignment_id
    ).first()
    if not a:
        raise HTTPException(404, "Atama bulunamadi")
    if a.gate_out_tarihi is not None:
        raise HTTPException(400, f"Bu atama zaten tahliye edilmis ({a.gate_out_tarihi})")

    a.gate_out_tarihi = data.gate_out_tarihi or datetime.utcnow()
    a.cikis_kullanici = current_user.kullanici_adi
    if data.aciklama:
        a.aciklama = (a.aciklama or "") + ("\n" if a.aciklama else "") + data.aciklama
    db.commit()
    db.refresh(a)
    return _assignment_response(a)


@router.get("/assignments", response_model=list[AssignmentResponse])
def list_assignments(
    active: bool = True,
    container_id: Optional[int] = None,
    block_id: Optional[int] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Atamalari listele.
    - active=True (default): sadece aktif (gate_out NULL)
    - container_id: bir konteynerin tum gecmisi
    - block_id: bir blokta yapilanlar
    """
    q = db.query(ContainerSlotAssignment)
    if active:
        q = q.filter(ContainerSlotAssignment.gate_out_tarihi.is_(None))
    if container_id:
        q = q.filter(ContainerSlotAssignment.container_id == container_id)
    if block_id:
        q = (
            q.join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
             .filter(YardSlot.block_id == block_id)
        )
    rows = q.order_by(ContainerSlotAssignment.gate_in_tarihi.desc()).limit(limit).all()
    return [_assignment_response(a) for a in rows]
