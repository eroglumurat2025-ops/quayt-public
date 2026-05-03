"""
Quayt — Master Data API (Yuk Cinsi, Paketleme Tipi) — Sprint 16

Endpoints:
  GET  /api/master/yuk-cinsleri?q=demir
       Autocomplete + arama
  POST /api/master/yuk-cinsleri
       Yeni yuk cinsi ekle (talep formundan otomatik tetiklenir)

  GET  /api/master/paketleme-tipleri?q=palet
  POST /api/master/paketleme-tipleri

Idempotent ekleme: ad_normalize ile match olunca mevcut kayit donulur,
kullanim_sayisi +1.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc, asc

from app.database import get_db
from app.auth import get_current_user, require_musteri
from app.models import YukCinsi, PaketlemeTipi, User
from app.models.master_data import _normalize


router = APIRouter(tags=["master-data"])


# ---- Schemas ----

class MasterCreate(BaseModel):
    ad: str = Field(..., min_length=1, max_length=150)
    aciklama: Optional[str] = None


def _serialize(obj) -> dict:
    return {
        "id": obj.id,
        "ad": obj.ad,
        "aciklama": obj.aciklama,
        "kullanim_sayisi": obj.kullanim_sayisi,
        "aktif": obj.aktif,
    }


def _list_or_search(db: Session, model, q: Optional[str], tenant_id: int) -> list[dict]:
    """Master kayit liste — 'q' verilirse arama, yoksa sik kullanilan ust."""
    qb = (
        db.query(model)
        .filter(model.tenant_id == tenant_id)
        .filter(model.aktif == True)  # noqa: E712
    )
    if q:
        norm = _normalize(q)
        qb = qb.filter(model.ad_normalize.ilike(f"%{norm}%"))
    rows = (
        qb.order_by(desc(model.kullanim_sayisi), asc(model.ad)).limit(50).all()
    )
    return [_serialize(r) for r in rows]


def _create_or_get(
    db: Session, model, ad: str, aciklama: Optional[str],
    tenant_id: int, user_id: Optional[int],
):
    """Idempotent ekleme: ad_normalize match -> mevcut kayit doner."""
    norm = _normalize(ad)
    if not norm:
        raise HTTPException(400, "Ad bos olamaz")

    existing = (
        db.query(model)
        .filter(model.tenant_id == tenant_id)
        .filter(model.ad_normalize == norm)
        .first()
    )
    if existing:
        # Sayma: kullanim_sayisi +1 (sik kullanim ust sirada cikar)
        existing.kullanim_sayisi = (existing.kullanim_sayisi or 0) + 1
        if not existing.aktif:
            existing.aktif = True
        db.commit()
        db.refresh(existing)
        return existing

    obj = model(
        tenant_id=tenant_id,
        ad=ad.strip(),
        ad_normalize=norm,
        aciklama=aciklama,
        aktif=True,
        kullanim_sayisi=1,
        created_by_user_id=user_id,
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


# ---- Yuk Cinsi Endpoints ----

@router.get("/api/master/yuk-cinsleri")
def list_yuk_cinsleri(
    q: Optional[str] = Query(None, description="Arama / autocomplete"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _list_or_search(db, YukCinsi, q, current_user.tenant_id)


@router.post("/api/master/yuk-cinsleri", status_code=201)
def create_yuk_cinsi(
    payload: MasterCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    obj = _create_or_get(
        db, YukCinsi, payload.ad, payload.aciklama,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
    )
    return _serialize(obj)


# ---- Paketleme Tipi Endpoints ----

@router.get("/api/master/paketleme-tipleri")
def list_paketleme_tipleri(
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _list_or_search(db, PaketlemeTipi, q, current_user.tenant_id)


@router.post("/api/master/paketleme-tipleri", status_code=201)
def create_paketleme_tipi(
    payload: MasterCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    obj = _create_or_get(
        db, PaketlemeTipi, payload.ad, payload.aciklama,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
    )
    return _serialize(obj)
