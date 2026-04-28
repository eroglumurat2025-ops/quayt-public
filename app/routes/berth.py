"""
Quayt - Berth (Iskele/Rihtim) API
Faz 2B.3: rihtim yonetimi + gemi yanasma planlamasi (Gantt).

Endpoints:
    Berths (master data):
      POST   /api/berth/berths              create berth (admin)
      GET    /api/berth/berths              list (with current allocation count)
      PATCH  /api/berth/berths/{id}         update (admin)

    Allocations (Gantt cubuklari):
      POST   /api/berth/allocations         yeni atama
      GET    /api/berth/allocations         filtreli liste
      PATCH  /api/berth/allocations/{id}    duzenle (zaman/durum)
      DELETE /api/berth/allocations/{id}    sil (sadece planli)
      POST   /api/berth/allocations/{id}/cancel  iptal et (durum=iptal)

    Timeline:
      GET    /api/berth/timeline?from=&to=  Gantt icin tum atamalar
                                            (rihtim listesi + atamalari)
"""

from datetime import datetime, date as date_type, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from pydantic import BaseModel, Field, field_validator, ConfigDict

from app.database import get_db
from app.auth import get_current_user, require_admin, require_operator
from app.models import Berth, BerthAllocation, Vessel, User


router = APIRouter(prefix="/api/berth", tags=["berth"])


# ============================================================
# Schemas
# ============================================================


class BerthCreate(BaseModel):
    kod: str = Field(..., min_length=1, max_length=20)
    ad: str = Field(..., min_length=1, max_length=100)
    tip: str = Field(default="rihtim", pattern="^(rihtim|demir|peron|sivi)$")
    uzunluk_m: Optional[float] = Field(default=None, ge=0)
    derinlik_m: Optional[float] = Field(default=None, ge=0)
    max_grt: Optional[int] = Field(default=None, ge=0)
    max_loa_m: Optional[float] = Field(default=None, ge=0)
    sira: int = Field(default=0)
    aciklama: Optional[str] = None


class BerthUpdate(BaseModel):
    ad: Optional[str] = Field(default=None, max_length=100)
    tip: Optional[str] = Field(default=None, pattern="^(rihtim|demir|peron|sivi)$")
    uzunluk_m: Optional[float] = Field(default=None, ge=0)
    derinlik_m: Optional[float] = Field(default=None, ge=0)
    max_grt: Optional[int] = Field(default=None, ge=0)
    max_loa_m: Optional[float] = Field(default=None, ge=0)
    sira: Optional[int] = None
    aciklama: Optional[str] = None
    aktif: Optional[bool] = None


class BerthResponse(BaseModel):
    id: int
    kod: str
    ad: str
    tip: str
    uzunluk_m: Optional[float] = None
    derinlik_m: Optional[float] = None
    max_grt: Optional[int] = None
    max_loa_m: Optional[float] = None
    sira: int
    aciklama: Optional[str] = None
    aktif: bool
    aktif_atama_sayisi: int = 0

    model_config = ConfigDict(from_attributes=True)


class AllocationCreate(BaseModel):
    berth_id: int
    vessel_id: Optional[int] = None
    vessel_name: str = Field(..., min_length=1, max_length=100)
    sefer_no: Optional[str] = Field(default=None, max_length=50)
    imo: Optional[int] = None
    acente: Optional[str] = Field(default=None, max_length=200)

    basla: datetime
    bitis: datetime
    eta: Optional[datetime] = None
    etd: Optional[datetime] = None

    durum: str = Field(default="planli", pattern="^(planli|yanasti|tamamlandi|iptal|demir)$")
    servis_tipi: Optional[str] = Field(
        default=None,
        pattern="^(konteyner|genel_yuk|sivi|roro|ropax|tren|proje)$",
    )
    aciklama: Optional[str] = None

    @field_validator("bitis")
    @classmethod
    def _bitis_after_basla(cls, v, info):
        basla = info.data.get("basla")
        if basla and v <= basla:
            raise ValueError("bitis basla'dan sonra olmali")
        return v


class AllocationUpdate(BaseModel):
    berth_id: Optional[int] = None
    vessel_id: Optional[int] = None
    vessel_name: Optional[str] = Field(default=None, max_length=100)
    sefer_no: Optional[str] = Field(default=None, max_length=50)
    imo: Optional[int] = None
    acente: Optional[str] = Field(default=None, max_length=200)
    basla: Optional[datetime] = None
    bitis: Optional[datetime] = None
    eta: Optional[datetime] = None
    etd: Optional[datetime] = None
    ata: Optional[datetime] = None
    atd: Optional[datetime] = None
    durum: Optional[str] = Field(default=None, pattern="^(planli|yanasti|tamamlandi|iptal|demir)$")
    servis_tipi: Optional[str] = Field(
        default=None,
        pattern="^(konteyner|genel_yuk|sivi|roro|ropax|tren|proje)$",
    )
    aciklama: Optional[str] = None


class AllocationResponse(BaseModel):
    id: int
    berth_id: int
    berth_kod: Optional[str] = None
    vessel_id: Optional[int] = None
    vessel_name: str
    sefer_no: Optional[str] = None
    imo: Optional[int] = None
    acente: Optional[str] = None
    basla: datetime
    bitis: datetime
    eta: Optional[datetime] = None
    etd: Optional[datetime] = None
    ata: Optional[datetime] = None
    atd: Optional[datetime] = None
    durum: str
    servis_tipi: Optional[str] = None
    aciklama: Optional[str] = None
    olusturan_kullanici: Optional[str] = None
    created_at: datetime


class CancelRequest(BaseModel):
    sebep: str = Field(..., min_length=3, max_length=500)


# ============================================================
# Helpers
# ============================================================


def _alloc_resp(a: BerthAllocation) -> AllocationResponse:
    return AllocationResponse(
        id=a.id,
        berth_id=a.berth_id,
        berth_kod=a.berth.kod if a.berth else None,
        vessel_id=a.vessel_id,
        vessel_name=a.vessel_name,
        sefer_no=a.sefer_no,
        imo=a.imo,
        acente=a.acente,
        basla=a.basla,
        bitis=a.bitis,
        eta=a.eta, etd=a.etd, ata=a.ata, atd=a.atd,
        durum=a.durum,
        servis_tipi=a.servis_tipi,
        aciklama=a.aciklama,
        olusturan_kullanici=a.olusturan_kullanici,
        created_at=a.created_at,
    )


def _check_overlap(
    db: Session, berth_id: int, basla: datetime, bitis: datetime,
    exclude_id: Optional[int] = None,
) -> Optional[BerthAllocation]:
    """Returns conflicting allocation if any (durum != iptal)."""
    q = db.query(BerthAllocation).filter(
        BerthAllocation.berth_id == berth_id,
        BerthAllocation.durum != "iptal",
        # Overlap: NOT (existing.bitis <= new.basla OR existing.basla >= new.bitis)
        BerthAllocation.basla < bitis,
        BerthAllocation.bitis > basla,
    )
    if exclude_id:
        q = q.filter(BerthAllocation.id != exclude_id)
    return q.first()


# ============================================================
# Berth (master data)
# ============================================================


@router.post("/berths", response_model=BerthResponse, status_code=201)
def create_berth(
    data: BerthCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if db.query(Berth).filter(Berth.kod == data.kod).first():
        raise HTTPException(400, f"Rihtim kodu '{data.kod}' zaten var")
    b = Berth(**data.model_dump())
    db.add(b); db.commit(); db.refresh(b)
    return BerthResponse(**{**BerthResponse.model_validate(b).model_dump(), "aktif_atama_sayisi": 0})


@router.get("/berths", response_model=list[BerthResponse])
def list_berths(
    aktif_only: bool = True,
    tip: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Berth)
    if aktif_only:
        q = q.filter(Berth.aktif.is_(True))
    if tip:
        q = q.filter(Berth.tip == tip)
    berths = q.order_by(Berth.sira, Berth.kod).all()

    result = []
    for b in berths:
        aktif_count = (
            db.query(BerthAllocation)
            .filter(
                BerthAllocation.berth_id == b.id,
                BerthAllocation.durum.in_(("planli", "yanasti")),
            ).count()
        )
        result.append(BerthResponse(
            id=b.id, kod=b.kod, ad=b.ad, tip=b.tip,
            uzunluk_m=b.uzunluk_m, derinlik_m=b.derinlik_m,
            max_grt=b.max_grt, max_loa_m=b.max_loa_m,
            sira=b.sira, aciklama=b.aciklama, aktif=b.aktif,
            aktif_atama_sayisi=aktif_count,
        ))
    return result


@router.patch("/berths/{berth_id}", response_model=BerthResponse)
def update_berth(
    berth_id: int,
    data: BerthUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    b = db.query(Berth).filter(Berth.id == berth_id).first()
    if not b:
        raise HTTPException(404, "Rihtim bulunamadi")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(b, k, v)
    db.commit(); db.refresh(b)
    return BerthResponse(
        id=b.id, kod=b.kod, ad=b.ad, tip=b.tip,
        uzunluk_m=b.uzunluk_m, derinlik_m=b.derinlik_m,
        max_grt=b.max_grt, max_loa_m=b.max_loa_m,
        sira=b.sira, aciklama=b.aciklama, aktif=b.aktif,
        aktif_atama_sayisi=0,
    )


# ============================================================
# Allocations
# ============================================================


@router.post("/allocations", response_model=AllocationResponse, status_code=201)
def create_allocation(
    data: AllocationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Yeni gemi yanasma atamasi."""
    berth = db.query(Berth).filter(Berth.id == data.berth_id).first()
    if not berth:
        raise HTTPException(404, "Rihtim bulunamadi")
    if not berth.aktif:
        raise HTTPException(400, "Rihtim aktif degil")

    # Vessel kontrol (verilmisse)
    if data.vessel_id:
        v = db.query(Vessel).filter(Vessel.id == data.vessel_id).first()
        if not v:
            raise HTTPException(404, "Gemi sicilde bulunamadi")

    # Cakisma kontrolu
    overlap = _check_overlap(db, data.berth_id, data.basla, data.bitis)
    if overlap:
        raise HTTPException(
            400,
            f"Cakisma: bu rihtimda {overlap.basla.strftime('%d.%m %H:%M')}-"
            f"{overlap.bitis.strftime('%d.%m %H:%M')} araliginda "
            f"{overlap.vessel_name} ({overlap.durum}) atamasi var (id={overlap.id})",
        )

    a = BerthAllocation(
        **data.model_dump(),
        olusturan_kullanici=current_user.kullanici_adi,
    )
    db.add(a); db.commit(); db.refresh(a)
    return _alloc_resp(a)


@router.get("/allocations", response_model=list[AllocationResponse])
def list_allocations(
    berth_id: Optional[int] = None,
    durum: Optional[str] = None,
    servis_tipi: Optional[str] = None,
    vessel_name: Optional[str] = None,
    from_date: Optional[date_type] = None,
    to_date: Optional[date_type] = None,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(BerthAllocation)
    if berth_id:
        q = q.filter(BerthAllocation.berth_id == berth_id)
    if durum:
        q = q.filter(BerthAllocation.durum == durum)
    if servis_tipi:
        q = q.filter(BerthAllocation.servis_tipi == servis_tipi)
    if vessel_name:
        q = q.filter(BerthAllocation.vessel_name.ilike(f"%{vessel_name}%"))
    if from_date:
        q = q.filter(BerthAllocation.bitis >= datetime.combine(from_date, datetime.min.time()))
    if to_date:
        q = q.filter(BerthAllocation.basla <= datetime.combine(to_date, datetime.max.time()))

    rows = q.order_by(BerthAllocation.basla).limit(limit).all()
    return [_alloc_resp(r) for r in rows]


@router.patch("/allocations/{alloc_id}", response_model=AllocationResponse)
def update_allocation(
    alloc_id: int,
    data: AllocationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    a = db.query(BerthAllocation).filter(BerthAllocation.id == alloc_id).first()
    if not a:
        raise HTTPException(404, "Atama bulunamadi")

    update_data = data.model_dump(exclude_unset=True)

    # Zaman/berth degisiyorsa cakisma kontrolu
    new_basla = update_data.get("basla", a.basla)
    new_bitis = update_data.get("bitis", a.bitis)
    new_berth = update_data.get("berth_id", a.berth_id)
    if new_bitis <= new_basla:
        raise HTTPException(400, "bitis, basla'dan sonra olmali")

    if (new_basla != a.basla or new_bitis != a.bitis or new_berth != a.berth_id):
        if update_data.get("durum") != "iptal":
            overlap = _check_overlap(db, new_berth, new_basla, new_bitis, exclude_id=a.id)
            if overlap:
                raise HTTPException(
                    400,
                    f"Cakisma: {overlap.vessel_name} (id={overlap.id})",
                )

    for k, v in update_data.items():
        setattr(a, k, v)
    db.commit(); db.refresh(a)
    return _alloc_resp(a)


@router.delete("/allocations/{alloc_id}", status_code=204)
def delete_allocation(
    alloc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Atamayi tamamen sil. Sadece 'planli' veya 'iptal' silebilir."""
    a = db.query(BerthAllocation).filter(BerthAllocation.id == alloc_id).first()
    if not a:
        raise HTTPException(404, "Atama bulunamadi")
    if a.durum not in ("planli", "iptal"):
        raise HTTPException(
            400, f"Sadece planli/iptal atama silinebilir, mevcut durum: {a.durum}"
        )
    db.delete(a); db.commit()
    return None


@router.post("/allocations/{alloc_id}/cancel", response_model=AllocationResponse)
def cancel_allocation(
    alloc_id: int,
    data: CancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    a = db.query(BerthAllocation).filter(BerthAllocation.id == alloc_id).first()
    if not a:
        raise HTTPException(404, "Atama bulunamadi")
    if a.durum == "iptal":
        raise HTTPException(400, "Atama zaten iptal")
    a.durum = "iptal"
    a.aciklama = (a.aciklama or "") + ("\n" if a.aciklama else "") + f"[IPTAL: {current_user.kullanici_adi}] {data.sebep}"
    db.commit(); db.refresh(a)
    return _alloc_resp(a)


# ============================================================
# Timeline (Gantt)
# ============================================================


@router.get("/timeline")
def gantt_timeline(
    from_date: Optional[date_type] = None,
    to_date: Optional[date_type] = None,
    servis_tipi: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Gantt UI icin tek query: rihtim listesi + zaman araligindaki atamalari.

    Default: bugun + 7 gun.
    """
    if from_date is None:
        from_date = date_type.today()
    if to_date is None:
        to_date = from_date + timedelta(days=7)

    berths = (
        db.query(Berth)
        .filter(Berth.aktif.is_(True))
        .order_by(Berth.sira, Berth.kod)
        .all()
    )

    fdt = datetime.combine(from_date, datetime.min.time())
    tdt = datetime.combine(to_date, datetime.max.time())

    q = db.query(BerthAllocation).filter(
        BerthAllocation.basla < tdt,
        BerthAllocation.bitis > fdt,
        BerthAllocation.durum != "iptal",
    )
    if servis_tipi:
        q = q.filter(BerthAllocation.servis_tipi == servis_tipi)

    allocs = q.order_by(BerthAllocation.berth_id, BerthAllocation.basla).all()

    # Group by berth
    by_berth: dict[int, list[dict]] = {}
    for a in allocs:
        by_berth.setdefault(a.berth_id, []).append({
            "id": a.id,
            "vessel_name": a.vessel_name,
            "vessel_id": a.vessel_id,
            "sefer_no": a.sefer_no,
            "imo": a.imo,
            "acente": a.acente,
            "basla": a.basla.isoformat(),
            "bitis": a.bitis.isoformat(),
            "eta": a.eta.isoformat() if a.eta else None,
            "etd": a.etd.isoformat() if a.etd else None,
            "ata": a.ata.isoformat() if a.ata else None,
            "atd": a.atd.isoformat() if a.atd else None,
            "durum": a.durum,
            "servis_tipi": a.servis_tipi,
            "aciklama": a.aciklama,
        })

    berth_list = []
    for b in berths:
        berth_list.append({
            "id": b.id, "kod": b.kod, "ad": b.ad, "tip": b.tip,
            "sira": b.sira, "uzunluk_m": b.uzunluk_m,
            "max_grt": b.max_grt,
            "allocations": by_berth.get(b.id, []),
        })

    return {
        "from": from_date.isoformat(),
        "to": to_date.isoformat(),
        "berths": berth_list,
        "toplam_atama": sum(len(v) for v in by_berth.values()),
    }
