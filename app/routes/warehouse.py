"""
Quayt — Kapali Depo Endpoints

CRUD: Depo + Lot yonetimi.
FIFO: Cikis isleminde en eski lot'tan baslayarak miktar azaltilir.
Ardiye: Lot bazli gun hesabi (giris_tarihi → cikis_tarihi).
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_operator
from app.database import get_db
from app.models import User, ClosedWarehouse, WarehouseLot, Customer


router = APIRouter(prefix="/api/warehouses", tags=["warehouses"])


# ============ Schemas ============


class WarehouseCreate(BaseModel):
    kod: str = Field(..., min_length=1, max_length=20)
    ad: str = Field(..., min_length=2, max_length=200)
    aciklama: Optional[str] = None
    en_m: float = Field(..., gt=0)
    boy_m: float = Field(..., gt=0)
    yukseklik_m: Optional[float] = Field(None, gt=0)
    kapasite: Optional[float] = Field(None, ge=0)
    kapasite_birimi: Optional[str] = Field(None, max_length=20)
    tip: str = Field(default="genel", pattern="^(genel|gumrukle_antrepo|sogutma|tehlikeli|gida|dokme_acik|dokme_kapali|silaj)$")
    lokasyon: Optional[str] = None
    rıhtım_yakinlik_m: Optional[float] = Field(None, ge=0)
    notlar: Optional[str] = None


class WarehouseUpdate(BaseModel):
    ad: Optional[str] = None
    aciklama: Optional[str] = None
    en_m: Optional[float] = Field(None, gt=0)
    boy_m: Optional[float] = Field(None, gt=0)
    yukseklik_m: Optional[float] = Field(None, gt=0)
    kapasite: Optional[float] = Field(None, ge=0)
    kapasite_birimi: Optional[str] = None
    tip: Optional[str] = None
    aktif: Optional[bool] = None
    durum: Optional[str] = None
    notlar: Optional[str] = None


class LotCreate(BaseModel):
    """Yuk girisi (lot olusturma)."""
    warehouse_id: int
    yuk_cinsi: str = Field(..., min_length=1, max_length=150)
    paketleme_tipi: Optional[str] = None
    miktar: float = Field(..., gt=0)
    miktar_birimi: str = Field(default="palet", max_length=20)
    customer_id: Optional[int] = None
    bl_no: Optional[str] = None
    giris_tarihi: Optional[str] = None  # ISO datetime, default now
    notlar: Optional[str] = None


class LotCikis(BaseModel):
    """Yuk cikisi (FIFO ile)."""
    miktar: float = Field(..., gt=0)
    cikis_tarihi: Optional[str] = None  # ISO datetime, default now
    notlar: Optional[str] = None


# ============ Helper ============


def _wh_resp(w: ClosedWarehouse, db: Session = None) -> dict:
    out = {
        "id": w.id, "kod": w.kod, "ad": w.ad, "aciklama": w.aciklama,
        "en_m": w.en_m, "boy_m": w.boy_m, "yukseklik_m": w.yukseklik_m,
        "alan_m2": w.alan_m2, "hacim_m3": w.hacim_m3,
        "kapasite": w.kapasite, "kapasite_birimi": w.kapasite_birimi,
        "tip": w.tip, "lokasyon": w.lokasyon,
        "aktif": w.aktif, "durum": w.durum, "notlar": w.notlar,
        "created_at": w.created_at.isoformat() if w.created_at else None,
    }
    # Mevcut yuk (sum of lot kalan_miktar where durum != cikti)
    if db is not None:
        try:
            mevcut = (
                db.query(func.coalesce(func.sum(
                    func.coalesce(WarehouseLot.kalan_miktar, WarehouseLot.miktar)
                ), 0))
                .filter(WarehouseLot.warehouse_id == w.id)
                .filter(WarehouseLot.durum != "cikti")
                .scalar() or 0
            )
            out["mevcut_yuk"] = float(mevcut)
            if w.kapasite and w.kapasite > 0:
                out["doluluk_pct"] = round(100.0 * mevcut / w.kapasite, 1)
            else:
                out["doluluk_pct"] = None
        except Exception:
            out["mevcut_yuk"] = None
            out["doluluk_pct"] = None
    return out


def _lot_resp(lot: WarehouseLot) -> dict:
    return {
        "id": lot.id, "lot_no": lot.lot_no,
        "warehouse_id": lot.warehouse_id,
        "yuk_cinsi": lot.yuk_cinsi, "paketleme_tipi": lot.paketleme_tipi,
        "miktar": lot.miktar, "miktar_birimi": lot.miktar_birimi,
        "kalan_miktar": lot.kalan_miktar if lot.kalan_miktar is not None else lot.miktar,
        "customer_id": lot.customer_id, "bl_no": lot.bl_no,
        "giris_tarihi": lot.giris_tarihi.isoformat() if lot.giris_tarihi else None,
        "cikis_tarihi": lot.cikis_tarihi.isoformat() if lot.cikis_tarihi else None,
        "durum": lot.durum, "notlar": lot.notlar,
    }


# ============ Warehouse CRUD ============


@router.get("")
def list_warehouses(
    aktif_only: bool = True,
    tip: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kapali depo listesi."""
    q = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.tenant_id == current_user.tenant_id
    )
    if aktif_only:
        q = q.filter(ClosedWarehouse.aktif.is_(True))
    if tip:
        q = q.filter(ClosedWarehouse.tip == tip)
    rows = q.order_by(ClosedWarehouse.kod).all()
    return [_wh_resp(w, db) for w in rows]


@router.post("", status_code=201)
def create_warehouse(
    payload: WarehouseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Yeni kapali depo olustur. m² ve m³ otomatik hesaplanir."""
    # Kod benzersiz mi?
    existing = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.tenant_id == current_user.tenant_id,
        ClosedWarehouse.kod == payload.kod,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"'{payload.kod}' kod zaten kullanimda")

    alan_m2 = round(payload.en_m * payload.boy_m, 2)
    hacim_m3 = (
        round(payload.en_m * payload.boy_m * payload.yukseklik_m, 2)
        if payload.yukseklik_m else None
    )

    wh = ClosedWarehouse(
        tenant_id=current_user.tenant_id,
        kod=payload.kod, ad=payload.ad, aciklama=payload.aciklama,
        en_m=payload.en_m, boy_m=payload.boy_m, yukseklik_m=payload.yukseklik_m,
        alan_m2=alan_m2, hacim_m3=hacim_m3,
        kapasite=payload.kapasite, kapasite_birimi=payload.kapasite_birimi,
        tip=payload.tip, lokasyon=payload.lokasyon,
        rıhtım_yakinlik_m=payload.rıhtım_yakinlik_m, notlar=payload.notlar,
        created_by_user_id=current_user.id,
    )
    db.add(wh)
    db.commit()
    db.refresh(wh)
    return _wh_resp(wh, db)


@router.get("/{wh_id}")
def get_warehouse(
    wh_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    wh = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.id == wh_id,
        ClosedWarehouse.tenant_id == current_user.tenant_id,
    ).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Depo bulunamadi")
    return _wh_resp(wh, db)


@router.patch("/{wh_id}")
def update_warehouse(
    wh_id: int,
    payload: WarehouseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    wh = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.id == wh_id,
        ClosedWarehouse.tenant_id == current_user.tenant_id,
    ).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Depo bulunamadi")

    data = payload.model_dump(exclude_unset=True)
    boyut_changed = False
    for field, value in data.items():
        if field in ("en_m", "boy_m", "yukseklik_m"):
            boyut_changed = True
        setattr(wh, field, value)

    if boyut_changed:
        wh.alan_m2 = round(wh.en_m * wh.boy_m, 2)
        wh.hacim_m3 = (
            round(wh.en_m * wh.boy_m * wh.yukseklik_m, 2)
            if wh.yukseklik_m else None
        )

    db.commit()
    db.refresh(wh)
    return _wh_resp(wh, db)


@router.delete("/{wh_id}")
def delete_warehouse(
    wh_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Depo sil. Aktif lot varsa engelle (soft delete)."""
    wh = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.id == wh_id,
        ClosedWarehouse.tenant_id == current_user.tenant_id,
    ).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Depo bulunamadi")
    aktif_lot = db.query(WarehouseLot).filter(
        WarehouseLot.warehouse_id == wh_id,
        WarehouseLot.durum != "cikti",
    ).count()
    if aktif_lot > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Bu depoda {aktif_lot} aktif lot var, once cikis yapilmali",
        )
    wh.aktif = False  # Soft delete
    db.commit()
    return {"deleted": True, "soft_delete": True}


# ============ Lot CRUD (FIFO) ============


@router.get("/{wh_id}/lots")
def list_lots(
    wh_id: int,
    durum: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bir deponun lot listesi (FIFO siralamali)."""
    wh = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.id == wh_id,
        ClosedWarehouse.tenant_id == current_user.tenant_id,
    ).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Depo bulunamadi")

    q = db.query(WarehouseLot).filter(WarehouseLot.warehouse_id == wh_id)
    if durum:
        q = q.filter(WarehouseLot.durum == durum)
    rows = q.order_by(WarehouseLot.giris_tarihi).all()  # FIFO: eski once
    return [_lot_resp(l) for l in rows]


def _generate_lot_no(db: Session, wh_id: int) -> str:
    """LOT-WH{wh_id}-YYYY-NNNN formati."""
    yil = datetime.now(timezone.utc).year
    last = (
        db.query(WarehouseLot)
        .filter(WarehouseLot.warehouse_id == wh_id)
        .filter(WarehouseLot.lot_no.like(f"LOT-WH{wh_id}-{yil}-%"))
        .order_by(desc(WarehouseLot.id))
        .first()
    )
    if last:
        try:
            seq = int(last.lot_no.split("-")[-1]) + 1
        except Exception:
            seq = 1
    else:
        seq = 1
    return f"LOT-WH{wh_id}-{yil}-{seq:04d}"


@router.post("/lots", status_code=201)
def create_lot(
    payload: LotCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """Depoya yeni yuk girisi (lot olustur). FIFO siralamada eski."""
    wh = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.id == payload.warehouse_id,
        ClosedWarehouse.tenant_id == current_user.tenant_id,
    ).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Depo bulunamadi")
    if not wh.aktif:
        raise HTTPException(status_code=400, detail="Depo aktif degil")

    giris = (
        datetime.fromisoformat(payload.giris_tarihi.replace("Z", "+00:00"))
        if payload.giris_tarihi else datetime.now(timezone.utc)
    )

    lot = WarehouseLot(
        tenant_id=current_user.tenant_id,
        warehouse_id=payload.warehouse_id,
        lot_no=_generate_lot_no(db, payload.warehouse_id),
        yuk_cinsi=payload.yuk_cinsi,
        paketleme_tipi=payload.paketleme_tipi,
        miktar=payload.miktar,
        miktar_birimi=payload.miktar_birimi,
        customer_id=payload.customer_id,
        bl_no=payload.bl_no,
        giris_tarihi=giris,
        durum="depoda",
        kalan_miktar=payload.miktar,
        notlar=payload.notlar,
        created_by_user_id=current_user.id,
    )
    db.add(lot)

    # Depo durumu guncelle
    if wh.durum == "bos":
        wh.durum = "kismen_dolu"

    db.commit()
    db.refresh(lot)
    return _lot_resp(lot)


@router.post("/{wh_id}/cikis-fifo")
def cikis_fifo(
    wh_id: int,
    payload: LotCikis,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    """FIFO cikis — en eski lot'tan baslayarak miktar azaltir.

    Birden fazla lot tuketilebilir (kismi cikis veya tam cikis).
    Donen rapor: hangi lot'lardan ne kadar cikti.
    """
    wh = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.id == wh_id,
        ClosedWarehouse.tenant_id == current_user.tenant_id,
    ).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Depo bulunamadi")

    cikis_tarih = (
        datetime.fromisoformat(payload.cikis_tarihi.replace("Z", "+00:00"))
        if payload.cikis_tarihi else datetime.now(timezone.utc)
    )

    # FIFO: en eski lot'tan basla
    aktif_lots = (
        db.query(WarehouseLot)
        .filter(WarehouseLot.warehouse_id == wh_id)
        .filter(WarehouseLot.durum.in_(["depoda", "kismen_cikis"]))
        .order_by(WarehouseLot.giris_tarihi)
        .all()
    )

    kalan = payload.miktar
    cikislar = []  # rapor

    for lot in aktif_lots:
        if kalan <= 0:
            break
        lot_kalan = lot.kalan_miktar if lot.kalan_miktar is not None else lot.miktar
        if lot_kalan <= 0:
            continue

        if lot_kalan <= kalan:
            # Tam cikis
            cikis_miktar = lot_kalan
            lot.kalan_miktar = 0
            lot.durum = "cikti"
            lot.cikis_tarihi = cikis_tarih
        else:
            # Kismi cikis
            cikis_miktar = kalan
            lot.kalan_miktar = lot_kalan - kalan
            lot.durum = "kismen_cikis"

        kalan -= cikis_miktar
        cikislar.append({
            "lot_id": lot.id,
            "lot_no": lot.lot_no,
            "cikis_miktar": cikis_miktar,
            "yas_gun": (cikis_tarih - lot.giris_tarihi).days if lot.giris_tarihi else None,
        })

    if kalan > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Yetersiz stok: {payload.miktar} talep, {payload.miktar - kalan} cikabildi, {kalan} eksik",
        )

    # Depo durumu guncelle
    aktif_kalan = (
        db.query(func.coalesce(func.sum(
            func.coalesce(WarehouseLot.kalan_miktar, WarehouseLot.miktar)
        ), 0))
        .filter(WarehouseLot.warehouse_id == wh_id)
        .filter(WarehouseLot.durum != "cikti")
        .scalar() or 0
    )
    if aktif_kalan == 0:
        wh.durum = "bos"
    elif aktif_kalan < (wh.kapasite or float('inf')):
        wh.durum = "kismen_dolu"

    db.commit()

    return {
        "talep_miktar": payload.miktar,
        "cikis_miktar_toplam": sum(c["cikis_miktar"] for c in cikislar),
        "cikislar": cikislar,
        "ortalama_yas_gun": (
            round(sum(c["yas_gun"] or 0 for c in cikislar) / len(cikislar), 1)
            if cikislar else None
        ),
    }


@router.get("/{wh_id}/ardiye-raporu")
def ardiye_raporu(
    wh_id: int,
    customer_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """FIFO ardiye raporu — depodaki ve cikmis lot'larin yas dagilimi.

    Her lot icin:
      - Giris tarihi, cikis tarihi (varsa)
      - Yas gun (FIFO ile cikis yapildiysa cikis tarihine gore)
      - Mevcut hala depodaysa bugune kadarki yas
    """
    wh = db.query(ClosedWarehouse).filter(
        ClosedWarehouse.id == wh_id,
        ClosedWarehouse.tenant_id == current_user.tenant_id,
    ).first()
    if not wh:
        raise HTTPException(status_code=404, detail="Depo bulunamadi")

    q = db.query(WarehouseLot).filter(WarehouseLot.warehouse_id == wh_id)
    if customer_id:
        q = q.filter(WarehouseLot.customer_id == customer_id)
    lots = q.order_by(WarehouseLot.giris_tarihi).all()

    now = datetime.now(timezone.utc)
    rapor = []
    for lot in lots:
        bitis = lot.cikis_tarihi or now
        yas_gun = (bitis - lot.giris_tarihi).days if lot.giris_tarihi else 0
        rapor.append({
            "lot_no": lot.lot_no,
            "yuk_cinsi": lot.yuk_cinsi,
            "miktar": lot.miktar,
            "miktar_birimi": lot.miktar_birimi,
            "kalan_miktar": lot.kalan_miktar if lot.kalan_miktar is not None else lot.miktar,
            "giris_tarihi": lot.giris_tarihi.isoformat() if lot.giris_tarihi else None,
            "cikis_tarihi": lot.cikis_tarihi.isoformat() if lot.cikis_tarihi else None,
            "yas_gun": yas_gun,
            "durum": lot.durum,
            "customer_id": lot.customer_id,
            "bl_no": lot.bl_no,
        })
    return {
        "warehouse_id": wh_id,
        "warehouse_kod": wh.kod,
        "lot_count": len(rapor),
        "ortalama_yas_gun": (
            round(sum(r["yas_gun"] for r in rapor) / len(rapor), 1)
            if rapor else 0
        ),
        "lots": rapor,
    }
