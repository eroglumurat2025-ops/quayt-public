"""
Quayt - Equipment + Tartim API
Faz 2B.4
"""

from datetime import datetime, date as date_type
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth import get_current_user, require_admin, require_operator
from app.models import Equipment, EquipmentEvent, WeighingRecord, Container, User


router = APIRouter(prefix="/api", tags=["equipment-weighing"])


# ============================================================
# Equipment schemas
# ============================================================


class EquipmentCreate(BaseModel):
    kod: str = Field(..., min_length=1, max_length=30)
    ad: str = Field(..., min_length=1, max_length=100)
    tip: str = Field(..., pattern="^(rtg|rmg|forklift|cekici|vinc|kepce|kantar|diger)$")
    marka: Optional[str] = Field(default=None, max_length=50)
    model: Optional[str] = Field(default=None, max_length=50)
    seri_no: Optional[str] = Field(default=None, max_length=50)
    uretim_yili: Optional[int] = Field(default=None, ge=1900, le=2100)
    kapasite: Optional[float] = Field(default=None, ge=0)
    kapasite_birimi: Optional[str] = Field(default=None, max_length=10)
    durum: str = Field(default="aktif", pattern="^(aktif|bakimda|arizali|hizmetdisi)$")
    aciklama: Optional[str] = None


class EquipmentUpdate(BaseModel):
    ad: Optional[str] = None
    durum: Optional[str] = Field(default=None, pattern="^(aktif|bakimda|arizali|hizmetdisi)$")
    son_bakim_tarihi: Optional[datetime] = None
    sonraki_bakim_tarihi: Optional[datetime] = None
    aciklama: Optional[str] = None
    aktif: Optional[bool] = None


class EquipmentEventCreate(BaseModel):
    tip: str = Field(..., pattern="^(kullanim|bakim|ariza|durum_degisikligi)$")
    aciklama: Optional[str] = None
    operator: Optional[str] = None
    sure_dakika: Optional[int] = Field(default=None, ge=0)
    maliyet: Optional[float] = Field(default=None, ge=0)
    zaman: Optional[datetime] = None


# ============================================================
# Weighing schemas
# ============================================================


class WeighingCreate(BaseModel):
    container_id: Optional[int] = None
    konteyner_no: Optional[str] = Field(default=None, max_length=20)
    tir_plaka: str = Field(..., min_length=1, max_length=20)
    surucu_ad: Optional[str] = Field(default=None, max_length=100)
    nakliye_firmasi: Optional[str] = Field(default=None, max_length=200)
    gross_kg: float = Field(..., gt=0)
    dara_kg: Optional[float] = Field(default=None, ge=0)
    yon: str = Field(default="giris", pattern="^(giris|cikis|bos_giris|dolu_cikis)$")
    yuk_tipi: Optional[str] = None
    kantar_no: str = Field(default="kantar1", max_length=20)
    calculation_id: Optional[int] = None
    aciklama: Optional[str] = None
    zaman: Optional[datetime] = None


# ============================================================
# Helpers
# ============================================================


def _next_tarti_no(db: Session) -> str:
    yil = now_utc().year
    prefix = f"TRT-{yil}-"
    last = (
        db.query(WeighingRecord)
        .filter(WeighingRecord.tarti_no.like(prefix + "%"))
        .order_by(WeighingRecord.tarti_no.desc())
        .first()
    )
    n = 1
    if last:
        try:
            n = int(last.tarti_no.split("-")[-1]) + 1
        except (ValueError, IndexError):
            n = (
                db.query(WeighingRecord)
                .filter(WeighingRecord.tarti_no.like(prefix + "%"))
                .count() + 1
            )
    return f"{prefix}{n:05d}"


# ============================================================
# Equipment endpoints
# ============================================================


@router.post("/equipment", status_code=201)
def create_equipment(
    data: EquipmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if db.query(Equipment).filter(Equipment.kod == data.kod).first():
        raise HTTPException(400, f"Ekipman kodu '{data.kod}' zaten var")
    eq = Equipment(**data.model_dump())
    db.add(eq); db.commit(); db.refresh(eq)
    return {
        "id": eq.id, "kod": eq.kod, "ad": eq.ad, "tip": eq.tip,
        "durum": eq.durum, "aktif": eq.aktif,
    }


@router.get("/equipment")
def list_equipment(
    aktif_only: bool = True,
    tip: Optional[str] = None,
    durum: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Equipment)
    if aktif_only:
        q = q.filter(Equipment.aktif.is_(True))
    if tip:
        q = q.filter(Equipment.tip == tip)
    if durum:
        q = q.filter(Equipment.durum == durum)

    rows = q.order_by(Equipment.tip, Equipment.kod).all()
    result = []
    for e in rows:
        result.append({
            "id": e.id, "kod": e.kod, "ad": e.ad, "tip": e.tip,
            "marka": e.marka, "model": e.model, "uretim_yili": e.uretim_yili,
            "kapasite": e.kapasite, "kapasite_birimi": e.kapasite_birimi,
            "durum": e.durum,
            "son_bakim_tarihi": e.son_bakim_tarihi.isoformat() if e.son_bakim_tarihi else None,
            "sonraki_bakim_tarihi": e.sonraki_bakim_tarihi.isoformat() if e.sonraki_bakim_tarihi else None,
            "aciklama": e.aciklama, "aktif": e.aktif,
        })
    return result


@router.get("/equipment/{eq_id}")
def get_equipment(
    eq_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    e = db.query(Equipment).filter(Equipment.id == eq_id).first()
    if not e:
        raise HTTPException(404, "Ekipman bulunamadi")

    events = []
    for ev in e.events[:20]:
        events.append({
            "id": ev.id, "tip": ev.tip, "aciklama": ev.aciklama,
            "operator": ev.operator, "sure_dakika": ev.sure_dakika,
            "maliyet": ev.maliyet, "zaman": ev.zaman.isoformat(),
            "olusturan_kullanici": ev.olusturan_kullanici,
        })
    return {
        "id": e.id, "kod": e.kod, "ad": e.ad, "tip": e.tip,
        "marka": e.marka, "model": e.model, "seri_no": e.seri_no,
        "uretim_yili": e.uretim_yili,
        "kapasite": e.kapasite, "kapasite_birimi": e.kapasite_birimi,
        "durum": e.durum, "aktif": e.aktif,
        "son_bakim_tarihi": e.son_bakim_tarihi.isoformat() if e.son_bakim_tarihi else None,
        "sonraki_bakim_tarihi": e.sonraki_bakim_tarihi.isoformat() if e.sonraki_bakim_tarihi else None,
        "aciklama": e.aciklama,
        "events": events,
    }


@router.patch("/equipment/{eq_id}")
def update_equipment(
    eq_id: int,
    data: EquipmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    e = db.query(Equipment).filter(Equipment.id == eq_id).first()
    if not e:
        raise HTTPException(404, "Ekipman bulunamadi")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(e, k, v)
    db.commit(); db.refresh(e)
    return {"id": e.id, "durum": e.durum, "aktif": e.aktif}


@router.post("/equipment/{eq_id}/events", status_code=201)
def add_equipment_event(
    eq_id: int,
    data: EquipmentEventCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Equipment kullanim/bakim/ariza event ekle. Bakim/ariza durumu da otomatik degistirir."""
    e = db.query(Equipment).filter(Equipment.id == eq_id).first()
    if not e:
        raise HTTPException(404, "Ekipman bulunamadi")

    ev = EquipmentEvent(
        equipment_id=e.id,
        tip=data.tip,
        aciklama=data.aciklama,
        operator=data.operator,
        sure_dakika=data.sure_dakika,
        maliyet=data.maliyet,
        zaman=data.zaman or now_utc(),
        olusturan_kullanici=current_user.kullanici_adi,
    )
    db.add(ev)

    # Otomatik durum guncelle
    if data.tip == "bakim":
        e.durum = "bakimda"
        e.son_bakim_tarihi = ev.zaman
    elif data.tip == "ariza":
        e.durum = "arizali"
    db.commit(); db.refresh(ev)
    return {"id": ev.id, "tip": ev.tip, "zaman": ev.zaman.isoformat(), "equipment_durum": e.durum}


# ============================================================
# Weighing endpoints
# ============================================================


@router.post("/weighing", status_code=201)
def create_weighing(
    data: WeighingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Yeni kantar tartisi kaydet."""
    container_no = data.konteyner_no
    if data.container_id:
        c = db.query(Container).filter(Container.id == data.container_id).first()
        if not c:
            raise HTTPException(404, "Konteyner bulunamadi")
        if not container_no:
            container_no = c.konteyner_no

    net = None
    if data.dara_kg is not None:
        net = data.gross_kg - data.dara_kg
        if net < 0:
            raise HTTPException(400, "Net negatif: dara > gross")

    w = WeighingRecord(
        tarti_no=_next_tarti_no(db),
        container_id=data.container_id,
        konteyner_no=container_no,
        tir_plaka=data.tir_plaka.upper(),
        surucu_ad=data.surucu_ad,
        nakliye_firmasi=data.nakliye_firmasi,
        gross_kg=data.gross_kg,
        dara_kg=data.dara_kg,
        net_kg=net,
        yon=data.yon,
        yuk_tipi=data.yuk_tipi,
        kantar_no=data.kantar_no,
        calculation_id=data.calculation_id,
        aciklama=data.aciklama,
        zaman=data.zaman or now_utc(),
        operator=current_user.kullanici_adi,
    )
    db.add(w); db.commit(); db.refresh(w)
    return {
        "id": w.id, "tarti_no": w.tarti_no,
        "tir_plaka": w.tir_plaka, "gross_kg": w.gross_kg,
        "dara_kg": w.dara_kg, "net_kg": w.net_kg,
        "yon": w.yon, "zaman": w.zaman.isoformat(),
    }


@router.get("/weighing")
def list_weighing(
    tir_plaka: Optional[str] = None,
    konteyner_no: Optional[str] = None,
    kantar_no: Optional[str] = None,
    yon: Optional[str] = None,
    tarih: Optional[date_type] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(WeighingRecord)
    if tir_plaka:
        q = q.filter(WeighingRecord.tir_plaka.ilike(f"%{tir_plaka.upper()}%"))
    if konteyner_no:
        q = q.filter(WeighingRecord.konteyner_no.ilike(f"%{konteyner_no.upper()}%"))
    if kantar_no:
        q = q.filter(WeighingRecord.kantar_no == kantar_no)
    if yon:
        q = q.filter(WeighingRecord.yon == yon)
    if tarih:
        q = q.filter(func.date(WeighingRecord.zaman) == tarih)

    rows = q.order_by(WeighingRecord.zaman.desc()).limit(limit).all()
    return [
        {
            "id": r.id, "tarti_no": r.tarti_no,
            "container_id": r.container_id, "konteyner_no": r.konteyner_no,
            "tir_plaka": r.tir_plaka, "surucu_ad": r.surucu_ad,
            "nakliye_firmasi": r.nakliye_firmasi,
            "gross_kg": r.gross_kg, "dara_kg": r.dara_kg, "net_kg": r.net_kg,
            "yon": r.yon, "yuk_tipi": r.yuk_tipi, "kantar_no": r.kantar_no,
            "calculation_id": r.calculation_id, "aciklama": r.aciklama,
            "zaman": r.zaman.isoformat(), "operator": r.operator,
        }
        for r in rows
    ]


@router.get("/weighing/{weigh_id}")
def get_weighing(
    weigh_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    w = db.query(WeighingRecord).filter(WeighingRecord.id == weigh_id).first()
    if not w:
        raise HTTPException(404, "Tarti kaydi bulunamadi")
    return {
        "id": w.id, "tarti_no": w.tarti_no,
        "container_id": w.container_id, "konteyner_no": w.konteyner_no,
        "tir_plaka": w.tir_plaka, "surucu_ad": w.surucu_ad,
        "gross_kg": w.gross_kg, "dara_kg": w.dara_kg, "net_kg": w.net_kg,
        "yon": w.yon, "yuk_tipi": w.yuk_tipi, "kantar_no": w.kantar_no,
        "aciklama": w.aciklama, "zaman": w.zaman.isoformat(),
    }


@router.get("/weighing/report/daily")
def weighing_daily_report(
    tarih: Optional[date_type] = None,
    kantar_no: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gunluk kantar ozeti: yon ve yuk_tipi bazinda toplam."""
    if tarih is None:
        # UTC bazinda bugun — DB UTC'de saklar, local timezone'a gore yanilmamak icin
        tarih = now_utc().date()

    q = db.query(WeighingRecord).filter(func.date(WeighingRecord.zaman) == tarih)
    if kantar_no:
        q = q.filter(WeighingRecord.kantar_no == kantar_no)
    rows = q.all()

    by_yon: dict[str, dict] = {}
    by_yuk: dict[str, dict] = {}
    for r in rows:
        for groups, key in ((by_yon, r.yon), (by_yuk, r.yuk_tipi or "tanimsiz")):
            if key not in groups:
                groups[key] = {"adet": 0, "toplam_gross_kg": 0.0, "toplam_net_kg": 0.0}
            groups[key]["adet"] += 1
            groups[key]["toplam_gross_kg"] += r.gross_kg
            groups[key]["toplam_net_kg"] += r.net_kg or 0

    return {
        "tarih": tarih.isoformat(),
        "kantar_no": kantar_no,
        "toplam_kayit": len(rows),
        "toplam_gross_kg": round(sum(r.gross_kg for r in rows), 2),
        "toplam_net_kg": round(sum(r.net_kg or 0 for r in rows), 2),
        "yon_bazinda": by_yon,
        "yuk_tipi_bazinda": by_yuk,
    }
