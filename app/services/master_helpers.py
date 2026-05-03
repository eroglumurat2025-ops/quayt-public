"""
Master tablo idempotent upsert helper'lari (Sprint 16).
Talep formundan gelen yuk_cinsi/paketleme_tipi degerlerini master'a yazar.
Mevcutsa kullanim_sayisi +1.
"""

from sqlalchemy.orm import Session

from app.models import YukCinsi, PaketlemeTipi, User
from app.models.master_data import _normalize


def upsert_yuk_cinsi(db: Session, ad: str, current_user: User) -> YukCinsi:
    if not ad or not ad.strip():
        raise ValueError("Yuk cinsi bos olamaz")
    norm = _normalize(ad)
    existing = (
        db.query(YukCinsi)
        .filter(YukCinsi.tenant_id == current_user.tenant_id)
        .filter(YukCinsi.ad_normalize == norm)
        .first()
    )
    if existing:
        existing.kullanim_sayisi = (existing.kullanim_sayisi or 0) + 1
        if not existing.aktif:
            existing.aktif = True
        db.flush()
        return existing

    obj = YukCinsi(
        tenant_id=current_user.tenant_id,
        ad=ad.strip(),
        ad_normalize=norm,
        aktif=True,
        kullanim_sayisi=1,
        created_by_user_id=current_user.id,
    )
    db.add(obj)
    db.flush()
    return obj


def upsert_paketleme_tipi(db: Session, ad: str, current_user: User) -> PaketlemeTipi:
    if not ad or not ad.strip():
        raise ValueError("Paketleme tipi bos olamaz")
    norm = _normalize(ad)
    existing = (
        db.query(PaketlemeTipi)
        .filter(PaketlemeTipi.tenant_id == current_user.tenant_id)
        .filter(PaketlemeTipi.ad_normalize == norm)
        .first()
    )
    if existing:
        existing.kullanim_sayisi = (existing.kullanim_sayisi or 0) + 1
        if not existing.aktif:
            existing.aktif = True
        db.flush()
        return existing

    obj = PaketlemeTipi(
        tenant_id=current_user.tenant_id,
        ad=ad.strip(),
        ad_normalize=norm,
        aktif=True,
        kullanim_sayisi=1,
        created_by_user_id=current_user.id,
    )
    db.add(obj)
    db.flush()
    return obj
