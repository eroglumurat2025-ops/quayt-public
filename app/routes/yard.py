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
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from pydantic import BaseModel, Field, ConfigDict

from app.database import get_db
from app.auth import get_current_user, require_admin, require_operator
from app.events import record_event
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

    model_config = ConfigDict(from_attributes=True)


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
    """
    Bir bolgeyi 3D izgara halinde doldur. Idempotent — varolan kombinasyonlari atlar.
    Tum sira/kolon/kat parametreleri opsiyonel — verilmezse blokun max'ina kadar.
    Bu sayede sadece ust 3 sirayi reefer yapip kalanini genel birakabilirsiniz.

    Ornekler:
      {} → tum kucuk gridi (1..max)x(1..max)x(1..max) doldur
      {"kat_max": 1} → sadece zemin kat
      {"sira_baslangic": 1, "sira_bitis": 3, "slot_tipi": "reefer"} → sadece 1-3 siralari reefer olarak doldur
      {"kolon_baslangic": 5, "kolon_bitis": 5} → sadece 5. kolon (gecit)
    """
    sira_baslangic: Optional[int] = Field(default=None, ge=1)
    sira_bitis: Optional[int] = Field(default=None, ge=1)
    kolon_baslangic: Optional[int] = Field(default=None, ge=1)
    kolon_bitis: Optional[int] = Field(default=None, ge=1)
    kat_min: Optional[int] = Field(default=None, ge=1)
    kat_max: Optional[int] = Field(default=None, ge=1)
    slot_tipi: Optional[str] = Field(
        default=None, pattern="^(genel|reefer|imo|oog|bos)$"
    )
    genislik_birimi: Optional[int] = Field(default=None, ge=1, le=3)
    overwrite: bool = False  # True ise once secili bolgedeki slotlari sil


class SlotCreate(BaseModel):
    """Tek slot manuel ekle."""
    sira: int = Field(..., ge=1)
    kolon: int = Field(..., ge=1)
    kat: int = Field(default=1, ge=1)
    slot_tipi: Optional[str] = Field(
        default=None, pattern="^(genel|reefer|imo|oog|bos)$"
    )
    genislik_birimi: int = Field(default=2, ge=1, le=3)
    aciklama: Optional[str] = None


class SlotUpdate(BaseModel):
    """Tek slot guncelle."""
    aktif: Optional[bool] = None
    slot_tipi: Optional[str] = Field(
        default=None, pattern="^(genel|reefer|imo|oog|bos)$"
    )
    genislik_birimi: Optional[int] = Field(default=None, ge=1, le=3)
    aciklama: Optional[str] = None


class YardSlotResponse(BaseModel):
    id: int
    block_id: int
    sira: int
    kolon: int
    kat: int
    kod: str
    slot_tipi: str = "genel"
    genislik_birimi: int = 2
    aktif: bool
    aciklama: Optional[str] = None
    dolu: bool = False
    container_no: Optional[str] = None
    assignment_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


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


# ===== Stacking (yer cekimi) kontrolleri =====
# Konteyner havada kalmaz: ust katta slot/atama varsa, alt kati silmek
# veya alt kat dolu olmadan ust kata atama yapmak yasaktir.

def _check_stacking_for_delete(db: Session, slot: YardSlot) -> Optional[str]:
    """
    Slot silinmeden once: bu sira/kolon'da daha ust kat'larda
    slot var mi? Varsa konteyner havada kalir, silme reddedilir.

    None = OK, str = hata mesaji.
    """
    upper_slots = (
        db.query(YardSlot)
        .filter(
            YardSlot.block_id == slot.block_id,
            YardSlot.sira == slot.sira,
            YardSlot.kolon == slot.kolon,
            YardSlot.kat > slot.kat,
        )
        .order_by(YardSlot.kat)
        .all()
    )
    if not upper_slots:
        return None

    # Ust katlarda atama (gecmis veya aktif) var mi?
    upper_ids = [s.id for s in upper_slots]
    has_upper_asg = (
        db.query(ContainerSlotAssignment)
        .filter(ContainerSlotAssignment.slot_id.in_(upper_ids))
        .first()
    )
    upper_kat_list = [str(s.kat) for s in upper_slots]
    if has_upper_asg:
        return (
            f"Üst katlarda (kat {', '.join(upper_kat_list)}) konteyner var; "
            f"alt destek (kat {slot.kat}) silinemez. "
            f"Önce üst katları boşaltın."
        )
    return (
        f"Üst katlarda (kat {', '.join(upper_kat_list)}) slot tanımlı; "
        f"alt destek silinirse stacking bozulur. "
        f"Önce üst katlardaki slotları silin."
    )


def _check_stacking_for_assignment(db: Session, slot: YardSlot) -> Optional[str]:
    """
    Konteyner yerlestirilmeden once: bu sira/kolon'da alt kat'ta
    DOLU slot var mi? Yoksa konteyner havada kalir.

    Kat 1 (zemin) icin her zaman OK.
    None = OK, str = hata mesaji.
    """
    if slot.kat <= 1:
        return None  # Zemin kat — destek gerekmiyor

    # Hemen alt kat'ta ayni sira/kolon'da slot var mi?
    lower_slot = (
        db.query(YardSlot)
        .filter(
            YardSlot.block_id == slot.block_id,
            YardSlot.sira == slot.sira,
            YardSlot.kolon == slot.kolon,
            YardSlot.kat == slot.kat - 1,
        )
        .first()
    )
    if not lower_slot:
        return (
            f"Alt katta (kat {slot.kat - 1}) sıra {slot.sira} kolon {slot.kolon} "
            f"slot yok — konteyner havada kalır. Önce zemin kata slot ekleyin."
        )

    # Alt slot dolu mu (aktif atama)?
    has_active = (
        db.query(ContainerSlotAssignment)
        .filter(
            ContainerSlotAssignment.slot_id == lower_slot.id,
            ContainerSlotAssignment.gate_out_tarihi.is_(None),
        )
        .first()
    )
    if not has_active:
        return (
            f"Alt kat ({lower_slot.kod}) boş — konteyner havada kalır. "
            f"Önce alt kata konteyner yerleştirin."
        )
    return None


def _check_stacking_for_release(db: Session, slot: YardSlot) -> Optional[str]:
    """
    Konteyner tahliye edilmeden once: ustunde dolu konteyner var mi?
    Varsa tahliye reddedilir (ust havada kalir).

    None = OK, str = hata mesaji.
    """
    upper_full = (
        db.query(YardSlot)
        .join(
            ContainerSlotAssignment,
            ContainerSlotAssignment.slot_id == YardSlot.id,
        )
        .filter(
            YardSlot.block_id == slot.block_id,
            YardSlot.sira == slot.sira,
            YardSlot.kolon == slot.kolon,
            YardSlot.kat > slot.kat,
            ContainerSlotAssignment.gate_out_tarihi.is_(None),
        )
        .order_by(YardSlot.kat)
        .all()
    )
    if not upper_full:
        return None
    kats = [str(s.kat) for s in upper_full]
    return (
        f"Üst katlarda (kat {', '.join(kats)}) dolu konteyner var — "
        f"alt destek tahliye edilemez. Önce üst katları boşaltın."
    )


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
    Bir blokta belirli bir bolge icin slot izgarasi olusturur.
    Bolge parametreleri (sira_baslangic/bitis, kolon_baslangic/bitis, kat_min/max)
    verilmezse blokun tum maksimum izgarasi default olarak alinir.

    Bu sayede sahanin sadece bir bolumunu doldurabilir (orn. sadece reefer hattini),
    sonra ayri bir bulk cagrisi ile ikinci bolgeyi (genel) doldurabilirsiniz.
    Veya elle (POST /slots) tek tek ekleme yapilabilir.

    overwrite=True: secili bolgedeki mevcut slotlari (aktif atama yoksa) siler.
    Idempotent: ayni cagri tekrarlanirsa added=0.
    """
    blk = db.query(YardBlock).filter(YardBlock.id == block_id).first()
    if not blk:
        raise HTTPException(404, "Blok bulunamadi")

    sira_b = data.sira_baslangic or 1
    sira_e = data.sira_bitis or blk.max_sira
    kol_b = data.kolon_baslangic or 1
    kol_e = data.kolon_bitis or blk.max_kolon
    kat_b = data.kat_min or 1
    kat_e = data.kat_max or blk.max_yukseklik

    # Validate ranges
    if sira_b > sira_e or kol_b > kol_e or kat_b > kat_e:
        raise HTTPException(400, "Bolge parametreleri tutarsiz (baslangic > bitis)")
    # Allow exceeding max_* but warn — flexibility for irregular yards
    # (max_* is just metadata for display, actual slots are independent rows)

    slot_tipi = data.slot_tipi or blk.tip
    genislik = data.genislik_birimi or 2

    if data.overwrite:
        # Region-scoped overwrite — only delete slots in the requested region
        slots_in_region = (
            db.query(YardSlot)
            .filter(
                YardSlot.block_id == block_id,
                YardSlot.sira.between(sira_b, sira_e),
                YardSlot.kolon.between(kol_b, kol_e),
                YardSlot.kat.between(kat_b, kat_e),
            )
            .all()
        )
        slot_ids = [s.id for s in slots_in_region]
        if slot_ids:
            active = (
                db.query(ContainerSlotAssignment)
                .filter(
                    ContainerSlotAssignment.slot_id.in_(slot_ids),
                    ContainerSlotAssignment.gate_out_tarihi.is_(None),
                )
                .count()
            )
            if active:
                raise HTTPException(
                    400, f"Bolgedeki {active} aktif atamayi once tahliye edin"
                )
            db.query(YardSlot).filter(YardSlot.id.in_(slot_ids)).delete(
                synchronize_session=False
            )
            db.flush()

    # Mevcut pozisyonlari topla (sadece secili bolge)
    existing = {
        (s.sira, s.kolon, s.kat)
        for s in db.query(YardSlot)
        .filter(
            YardSlot.block_id == block_id,
            YardSlot.sira.between(sira_b, sira_e),
            YardSlot.kolon.between(kol_b, kol_e),
            YardSlot.kat.between(kat_b, kat_e),
        )
        .all()
    }

    added = 0
    for sira in range(sira_b, sira_e + 1):
        for kolon in range(kol_b, kol_e + 1):
            for kat in range(kat_b, kat_e + 1):
                if (sira, kolon, kat) in existing:
                    continue
                db.add(YardSlot(
                    block_id=block_id,
                    sira=sira, kolon=kolon, kat=kat,
                    kod=_slot_kod(blk.kod, sira, kolon, kat),
                    slot_tipi=slot_tipi,
                    genislik_birimi=genislik,
                    aktif=True,
                ))
                added += 1

    db.commit()
    return {
        "block_id": block_id,
        "added": added,
        "region": {
            "sira": [sira_b, sira_e],
            "kolon": [kol_b, kol_e],
            "kat": [kat_b, kat_e],
            "slot_tipi": slot_tipi,
            "genislik_birimi": genislik,
        },
        "total_slots": db.query(YardSlot).filter(YardSlot.block_id == block_id).count(),
        "kapasite": blk.kapasite,
    }


# ---- Single slot endpoints (manual editing for irregular yards) ----


@router.post(
    "/blocks/{block_id}/slots",
    response_model=YardSlotResponse,
    status_code=201,
)
def create_single_slot(
    block_id: int,
    data: SlotCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Bir bloga manuel olarak tek slot ekle (irregular saha icin)."""
    blk = db.query(YardBlock).filter(YardBlock.id == block_id).first()
    if not blk:
        raise HTTPException(404, "Blok bulunamadi")

    # Pozisyon zaten var mi?
    existing = (
        db.query(YardSlot)
        .filter(
            YardSlot.block_id == block_id,
            YardSlot.sira == data.sira,
            YardSlot.kolon == data.kolon,
            YardSlot.kat == data.kat,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            400,
            f"Slot ({data.sira},{data.kolon},{data.kat}) zaten var (id={existing.id})",
        )

    s = YardSlot(
        block_id=block_id,
        sira=data.sira, kolon=data.kolon, kat=data.kat,
        kod=_slot_kod(blk.kod, data.sira, data.kolon, data.kat),
        slot_tipi=data.slot_tipi or blk.tip,
        genislik_birimi=data.genislik_birimi,
        aktif=True,
        aciklama=data.aciklama,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return YardSlotResponse.model_validate(s)


@router.patch("/slots/{slot_id}", response_model=YardSlotResponse)
def update_slot(
    slot_id: int,
    data: SlotUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Slot duzenle: aktif/inaktif (gecici kapatma), tip degisikligi, aciklama."""
    s = db.query(YardSlot).filter(YardSlot.id == slot_id).first()
    if not s:
        raise HTTPException(404, "Slot bulunamadi")

    # aktif=False yapilirsa ve aktif atama varsa engel
    if data.aktif is False:
        active = (
            db.query(ContainerSlotAssignment)
            .filter(
                ContainerSlotAssignment.slot_id == s.id,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .first()
        )
        if active:
            raise HTTPException(
                400,
                f"Slot dolu (atama #{active.id}), once tahliye edin",
            )

    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    return YardSlotResponse.model_validate(s)


@router.delete("/slots/{slot_id}", status_code=204)
def delete_slot(
    slot_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Slot sil. Gecmis veya aktif atamasi varsa reddedilir (tarihi bozma)."""
    s = db.query(YardSlot).filter(YardSlot.id == slot_id).first()
    if not s:
        raise HTTPException(404, "Slot bulunamadi")

    has_assignment = (
        db.query(ContainerSlotAssignment)
        .filter(ContainerSlotAssignment.slot_id == s.id)
        .first()
    )
    if has_assignment:
        raise HTTPException(
            400,
            "Bu slotun atama gecmisi var; silmek yerine PATCH ile aktif=false yapin.",
        )

    # Stacking kontrolu: ust katta slot varsa havada kalir
    stacking_err = _check_stacking_for_delete(db, s)
    if stacking_err:
        raise HTTPException(400, f"Stacking kuralı: {stacking_err}")

    db.delete(s)
    db.commit()
    return None


@router.post("/blocks/{block_id}/renumber-row")
def renumber_row(
    block_id: int,
    sira: int,
    kat: int = None,  # opsiyonel — verilmezse tum katlar birlikte renumber
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Bir siradaki slotlari kompakt yeniden numarala.

    Ornek: kolonlar [1, 3, 5] -> [1, 2, 3] (boslukları kapatir).

    Stacking integrity: kat verilmezse (default), o sıradaki TÜM katlar
    birlikte renumber edilir — boylelikle stacking bozulmaz.
    Kat verilirse sadece o kat etkilenir (DİKKAT: stacking bozulabilir).

    Slot.id sabit kalır, sadece kolon ve kod degisir — assignment FK'leri etkilenmez.
    """
    block = db.query(YardBlock).filter(YardBlock.id == block_id).first()
    if not block:
        raise HTTPException(404, "Blok bulunamadi")

    if kat is None:
        # TUM katlari senkronize renumber et — stacking korunur
        # Once tum kolonlari topla (her kat icin)
        all_slots = (
            db.query(YardSlot)
            .filter(YardSlot.block_id == block_id, YardSlot.sira == sira)
            .order_by(YardSlot.kolon, YardSlot.kat, YardSlot.id)
            .all()
        )
        if not all_slots:
            return {"ok": True, "renumbered": 0, "toplam_slot": 0, "sira": sira}

        # Distinct eski kolon -> yeni kolon eslesmesi
        old_kolons = sorted(set(s.kolon for s in all_slots))
        kolon_map = {old: new for new, old in enumerate(old_kolons, 1)}

        # PostgreSQL unique cakismasini onlemek icin: once tum kolonlari
        # negatif gecici degerlere ata, sonra hedeflere
        changed = 0
        for s in all_slots:
            new_kolon = kolon_map[s.kolon]
            if s.kolon != new_kolon:
                s.kolon = -s.kolon  # gecici negatif (cakisma engelle)
        db.flush()

        for s in all_slots:
            target = kolon_map[-s.kolon] if s.kolon < 0 else s.kolon
            if s.kolon != target:
                s.kolon = target
                s.kod = _slot_kod(block.kod, s.sira, target, s.kat)
                changed += 1

        # max_kolon guncelle
        actual_max = max(s.kolon for s in all_slots)
        if block.max_kolon < actual_max:
            block.max_kolon = actual_max

        db.commit()
        return {
            "ok": True, "renumbered": changed, "toplam_slot": len(all_slots),
            "sira": sira, "tum_katlar": True,
        }

    # Belirli bir kat'i renumber et (stacking dikkat!)
    slots = (
        db.query(YardSlot)
        .filter(
            YardSlot.block_id == block_id,
            YardSlot.sira == sira,
            YardSlot.kat == kat,
        )
        .order_by(YardSlot.kolon, YardSlot.id)
        .all()
    )
    if not slots:
        return {"ok": True, "renumbered": 0, "toplam_slot": 0, "sira": sira, "kat": kat}

    changed = 0
    # Once gecici negatif degerlere ata (unique cakisma onleme)
    for s in slots:
        s.kolon = -s.kolon
    db.flush()

    for i, s in enumerate(slots):
        new_kolon = i + 1
        original_kolon = -s.kolon
        if original_kolon != new_kolon:
            s.kolon = new_kolon
            s.kod = _slot_kod(block.kod, sira, new_kolon, kat)
            changed += 1
        else:
            s.kolon = new_kolon  # yine de pozitife geri dondur

    actual_max = max(s.kolon for s in slots)
    if block.max_kolon < actual_max:
        block.max_kolon = actual_max

    db.commit()
    return {
        "ok": True, "renumbered": changed, "toplam_slot": len(slots),
        "sira": sira, "kat": kat,
    }


@router.post("/blocks/{block_id}/renumber-all")
def renumber_all(
    block_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Bir bloktaki tum sira+kat kombinasyonlarini renumber et."""
    block = db.query(YardBlock).filter(YardBlock.id == block_id).first()
    if not block:
        raise HTTPException(404, "Blok bulunamadi")

    # Slot kombinasyonlarini topla
    combos = (
        db.query(YardSlot.sira, YardSlot.kat)
        .filter(YardSlot.block_id == block_id)
        .distinct()
        .all()
    )
    total_changed = 0
    for sira, kat in combos:
        slots = (
            db.query(YardSlot)
            .filter(
                YardSlot.block_id == block_id,
                YardSlot.sira == sira,
                YardSlot.kat == kat,
            )
            .order_by(YardSlot.kolon, YardSlot.id)
            .all()
        )
        for i, s in enumerate(slots):
            new_kolon = i + 1
            if s.kolon != new_kolon:
                s.kolon = new_kolon
                s.kod = _slot_kod(block.kod, sira, new_kolon, kat)
                total_changed += 1

    # max_kolon recalc
    if combos:
        max_k = (
            db.query(func.max(YardSlot.kolon))
            .filter(YardSlot.block_id == block_id)
            .scalar()
        )
        if max_k:
            block.max_kolon = max_k

    db.commit()
    return {"ok": True, "renumbered": total_changed, "kombinasyon": len(combos)}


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
            slot_tipi=s.slot_tipi or "genel",
            genislik_birimi=s.genislik_birimi or 2,
            aciklama=s.aciklama,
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

    # Slot tipi vs konteyner uyumluluk
    cont_sinif = (container.sinif or "").lower()
    cont_durum = (container.durum or "").lower()
    cont_imco = bool(container.imco_class)

    incompatible = None
    if slot.slot_tipi == "reefer" and cont_sinif != "rf":
        incompatible = "Reefer slot, sadece RF konteyner"
    elif slot.slot_tipi == "imo" and not cont_imco:
        incompatible = "IMO slot, sadece tehlikeli madde (IMCO) konteyner"
    elif slot.slot_tipi == "oog" and cont_sinif not in ("oog", "fr", "ot"):
        incompatible = "OOG slot, sadece out-of-gauge / flat-rack / open-top konteyner"
    elif slot.slot_tipi == "bos" and cont_durum != "bos":
        incompatible = "Bos park, sadece bos konteyner"

    if incompatible:
        raise HTTPException(
            400,
            f"Slot {slot.kod} ({slot.slot_tipi}) ile konteyner {container.konteyner_no} "
            f"({cont_sinif} {cont_durum}) uyumsuz: {incompatible}",
        )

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

    # Stacking kontrolu: ust kata yerlestirilirken alt kat dolu mu?
    stacking_err = _check_stacking_for_assignment(db, slot)
    if stacking_err:
        raise HTTPException(400, f"Stacking kuralı: {stacking_err}")

    a = ContainerSlotAssignment(
        container_id=container.id,
        slot_id=slot.id,
        gate_in_tarihi=data.gate_in_tarihi or now_utc(),
        aciklama=data.aciklama,
        yerlestirme_kullanici=current_user.kullanici_adi,
    )
    db.add(a)
    db.flush()
    record_event(
        db,
        tip="yard.assignment_created",
        mesaj=f"{container.konteyner_no} → {slot.kod}",
        entity_tipi="yard_slot", entity_id=slot.id,
        kullanici=current_user.kullanici_adi, seviye="success",
        detaylar={"container_no": container.konteyner_no, "slot_kod": slot.kod},
    )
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

    # Stacking kontrolu: bu slotun ustunde dolu konteyner varsa tahliye edilemez
    if a.slot:
        stacking_err = _check_stacking_for_release(db, a.slot)
        if stacking_err:
            raise HTTPException(400, f"Stacking kuralı: {stacking_err}")

    a.gate_out_tarihi = data.gate_out_tarihi or now_utc()
    a.cikis_kullanici = current_user.kullanici_adi
    if data.aciklama:
        a.aciklama = (a.aciklama or "") + ("\n" if a.aciklama else "") + data.aciklama
    db.flush()
    record_event(
        db,
        tip="yard.assignment_released",
        mesaj=f"{a.container.konteyner_no if a.container else '?'} ← {a.slot.kod if a.slot else '?'} (tahliye)",
        entity_tipi="yard_slot", entity_id=a.slot_id,
        kullanici=current_user.kullanici_adi, seviye="info",
    )
    db.commit()
    db.refresh(a)
    return _assignment_response(a)


@router.get("/report/occupancy")
def occupancy_report(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Saha doluluk raporu — yonetim panosu icin agregelar.
    - Toplam slot, dolu, bos, doluluk yuzdesi (genel)
    - Tip bazinda kirilim (genel/reefer/imo/oog/bos)
    - Blok bazinda detay
    - Toplam aktif konteyner sayisi
    """
    blocks = db.query(YardBlock).order_by(YardBlock.kod).all()

    block_rows = []
    total_slots = 0
    total_dolu = 0
    by_tipi: dict[str, dict] = {}

    for blk in blocks:
        slot_count = db.query(YardSlot).filter(YardSlot.block_id == blk.id).count()
        dolu = (
            db.query(ContainerSlotAssignment)
            .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
            .filter(
                YardSlot.block_id == blk.id,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .count()
        )
        bos = slot_count - dolu
        pct = round((dolu / slot_count) * 100, 1) if slot_count else 0.0
        block_rows.append({
            "id": blk.id,
            "kod": blk.kod,
            "ad": blk.ad,
            "tip": blk.tip,
            "kapasite_max": blk.kapasite,
            "tanimli_slot": slot_count,
            "dolu": dolu,
            "bos": bos,
            "doluluk_pct": pct,
            "aktif": blk.aktif,
        })
        total_slots += slot_count
        total_dolu += dolu

    # Tip bazinda agrega (slot_tipi'ne gore — block.tip degil!)
    tip_agg = (
        db.query(
            YardSlot.slot_tipi,
            func.count(YardSlot.id).label("toplam"),
        )
        .group_by(YardSlot.slot_tipi)
        .all()
    )
    for slot_tipi, toplam in tip_agg:
        # Bu tipteki dolu slotlar
        dolu_t = (
            db.query(ContainerSlotAssignment)
            .join(YardSlot, ContainerSlotAssignment.slot_id == YardSlot.id)
            .filter(
                YardSlot.slot_tipi == slot_tipi,
                ContainerSlotAssignment.gate_out_tarihi.is_(None),
            )
            .count()
        )
        by_tipi[slot_tipi] = {
            "toplam": toplam,
            "dolu": dolu_t,
            "bos": toplam - dolu_t,
            "doluluk_pct": round((dolu_t / toplam) * 100, 1) if toplam else 0.0,
        }

    overall_pct = round((total_dolu / total_slots) * 100, 1) if total_slots else 0.0

    return {
        "ozet": {
            "blok_sayisi": len(blocks),
            "toplam_tanimli_slot": total_slots,
            "dolu_slot": total_dolu,
            "bos_slot": total_slots - total_dolu,
            "doluluk_pct": overall_pct,
        },
        "tip_bazinda": by_tipi,
        "bloklar": block_rows,
    }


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
