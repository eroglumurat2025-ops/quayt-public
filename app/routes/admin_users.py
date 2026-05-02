"""
Quayt - Admin Kullanici Yonetimi API

Sadece admin rolu erişebilir. Kullanicilari listeler, yaratir, guncellr, siler.
Her kullanici icin menu_yetkileri (List[str]) ozel olarak set edilebilir —
admin checkbox grid'inden hangi sayfalari gorecegini secer.

Endpoint'ler:
    GET    /api/admin/users                 - tum kullanicilari listele
    POST   /api/admin/users                 - yeni kullanici yarat
    GET    /api/admin/users/{id}            - tek kullanici detay
    PATCH  /api/admin/users/{id}            - kullanici guncelle (kismi)
    DELETE /api/admin/users/{id}            - kullanici sil (soft: aktif=False)
    POST   /api/admin/users/{id}/reset-pwd  - sifre sifirla
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, Customer
from app.auth import require_admin, hash_password


router = APIRouter(prefix="/api/admin/users", tags=["admin-users"])


# ====================================================================
# Pydantic Schemas
# ====================================================================


class UserListItem(BaseModel):
    """Kullanici liste goruntusu — minimum alanlar."""
    id: int
    kullanici_adi: str
    eposta: Optional[str] = None
    ad_soyad: Optional[str] = None
    rol: str
    customer_id: Optional[int] = None
    customer_unvan: Optional[str] = None
    aktif: bool
    menu_yetkileri: Optional[List[str]] = None
    puantor_tipi: Optional[str] = None  # Faz 15a
    son_giris: Optional[str] = None
    created_at: str

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    """Yeni kullanici yaratma — tum alanlar."""
    kullanici_adi: str = Field(..., min_length=3, max_length=50)
    eposta: Optional[str] = Field(None, max_length=200)
    parola: str = Field(..., min_length=6, max_length=100)
    ad_soyad: Optional[str] = Field(None, max_length=200)
    rol: str = Field(..., pattern="^(admin|operator|muhasebe|veznedar|musteri|ust_yonetici)$")
    customer_id: Optional[int] = None
    menu_yetkileri: Optional[List[str]] = None
    puantor_tipi: Optional[str] = Field(None, pattern="^(gemi|saha|her_ikisi)$")
    aktif: bool = True


class UserUpdate(BaseModel):
    """Kullanici guncellme — tum alanlar opsiyonel (PATCH)."""
    kullanici_adi: Optional[str] = Field(None, min_length=3, max_length=50)
    eposta: Optional[str] = Field(None, max_length=200)
    ad_soyad: Optional[str] = Field(None, max_length=200)
    rol: Optional[str] = Field(None, pattern="^(admin|operator|muhasebe|veznedar|musteri|ust_yonetici)$")
    customer_id: Optional[int] = None
    menu_yetkileri: Optional[List[str]] = None
    puantor_tipi: Optional[str] = None  # "gemi" | "saha" | "her_ikisi" | "" (clear)
    aktif: Optional[bool] = None


class PasswordReset(BaseModel):
    yeni_parola: str = Field(..., min_length=6, max_length=100)


# ====================================================================
# Helpers
# ====================================================================


def _to_list_item(u: User, db: Session) -> dict:
    """User -> UserListItem dict (customer_unvan lookup dahil)."""
    cust_unvan = None
    if u.customer_id:
        c = db.query(Customer).filter(Customer.id == u.customer_id).first()
        if c:
            cust_unvan = c.unvan
    return {
        "id": u.id,
        "kullanici_adi": u.kullanici_adi,
        "eposta": u.eposta,
        "ad_soyad": u.ad_soyad,
        "rol": u.rol,
        "customer_id": u.customer_id,
        "customer_unvan": cust_unvan,
        "aktif": u.aktif,
        "menu_yetkileri": u.menu_yetkileri,
        "puantor_tipi": u.puantor_tipi,
        "son_giris": u.son_giris.isoformat() if u.son_giris else None,
        "created_at": u.created_at.isoformat(),
    }


# ====================================================================
# Endpoints
# ====================================================================


@router.get("", response_model=List[UserListItem])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tum kullanicilari listele (admin only)."""
    users = db.query(User).order_by(User.kullanici_adi).all()
    return [_to_list_item(u, db) for u in users]


@router.post("", response_model=UserListItem, status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Yeni kullanici yarat."""
    # Unique kontrol
    existing = (
        db.query(User)
        .filter(User.kullanici_adi == payload.kullanici_adi)
        .first()
    )
    if existing:
        raise HTTPException(409, f"Kullanici adi zaten kullanimda: {payload.kullanici_adi}")
    if payload.eposta:
        existing = db.query(User).filter(User.eposta == payload.eposta).first()
        if existing:
            raise HTTPException(409, f"Eposta zaten kullanimda: {payload.eposta}")

    # Customer FK kontrolu
    if payload.customer_id:
        c = db.query(Customer).filter(Customer.id == payload.customer_id).first()
        if not c:
            raise HTTPException(404, f"Musteri bulunamadi: id={payload.customer_id}")

    user = User(
        kullanici_adi=payload.kullanici_adi,
        eposta=payload.eposta or None,
        parola_hash=hash_password(payload.parola),
        ad_soyad=payload.ad_soyad,
        rol=payload.rol,
        customer_id=payload.customer_id,
        menu_yetkileri=payload.menu_yetkileri,
        puantor_tipi=payload.puantor_tipi,  # Faz 15a
        aktif=payload.aktif,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_list_item(user, db)


@router.get("/{user_id}", response_model=UserListItem)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Tek kullanici detay."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Kullanici bulunamadi")
    return _to_list_item(user, db)


@router.patch("/{user_id}", response_model=UserListItem)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Kullanici kismi guncelle."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Kullanici bulunamadi")

    # Kendini admin'den dusurmeye calisirsa engelle
    if user.id == current_user.id and payload.rol and payload.rol != "admin":
        raise HTTPException(400, "Kendi rolunuzu admin'den dusuremezsiniz")

    # Unique kontrol (sadece degisirse)
    if payload.kullanici_adi and payload.kullanici_adi != user.kullanici_adi:
        existing = (
            db.query(User)
            .filter(User.kullanici_adi == payload.kullanici_adi, User.id != user_id)
            .first()
        )
        if existing:
            raise HTTPException(409, "Kullanici adi zaten kullanimda")
    if payload.eposta and payload.eposta != user.eposta:
        existing = (
            db.query(User)
            .filter(User.eposta == payload.eposta, User.id != user_id)
            .first()
        )
        if existing:
            raise HTTPException(409, "Eposta zaten kullanimda")

    # Customer FK kontrolu
    if payload.customer_id is not None:
        if payload.customer_id == 0:
            user.customer_id = None
        else:
            c = db.query(Customer).filter(Customer.id == payload.customer_id).first()
            if not c:
                raise HTTPException(404, f"Musteri bulunamadi: id={payload.customer_id}")
            user.customer_id = payload.customer_id

    # Diğer alanlar
    if payload.kullanici_adi is not None:
        user.kullanici_adi = payload.kullanici_adi
    if payload.eposta is not None:
        user.eposta = payload.eposta or None
    if payload.ad_soyad is not None:
        user.ad_soyad = payload.ad_soyad
    if payload.rol is not None:
        user.rol = payload.rol
    if payload.menu_yetkileri is not None:
        user.menu_yetkileri = payload.menu_yetkileri
    if payload.puantor_tipi is not None:
        # "" -> None (clear); "gemi"/"saha"/"her_ikisi" set
        if payload.puantor_tipi in ("", None):
            user.puantor_tipi = None
        elif payload.puantor_tipi in ("gemi", "saha", "her_ikisi"):
            user.puantor_tipi = payload.puantor_tipi
    if payload.aktif is not None:
        user.aktif = payload.aktif
        # Pasiflesirilen kullanicinin token'i geçersizleşir
        if not payload.aktif:
            user.token_version = (user.token_version or 1) + 1

    db.commit()
    db.refresh(user)
    return _to_list_item(user, db)


@router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Kullanici soft-delete (aktif=False + token revoke)."""
    if user_id == current_user.id:
        raise HTTPException(400, "Kendinizi silemezsiniz")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Kullanici bulunamadi")
    user.aktif = False
    user.token_version = (user.token_version or 1) + 1
    db.commit()
    return None


@router.post("/{user_id}/reset-pwd", status_code=200)
def reset_password(
    user_id: int,
    payload: PasswordReset,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Admin kullanicinin sifresini sifirlar (yeni parola belirler)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Kullanici bulunamadi")
    user.parola_hash = hash_password(payload.yeni_parola)
    user.token_version = (user.token_version or 1) + 1  # eski token'lar gecersiz
    db.commit()
    return {"detail": "Sifre sifirlandi", "user_id": user_id}


# ============ Faz 9c — Lockout yonetim ============

@router.post("/{user_id}/unlock", status_code=200)
def unlock_account(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Kilitli hesabi ac (failed_login_count + locked_until sifirlar)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Kullanici bulunamadi")
    user.failed_login_count = 0
    user.locked_until = None
    db.commit()
    return {
        "detail": "Hesap kilidi acildi",
        "user_id": user_id,
        "kullanici_adi": user.kullanici_adi,
    }


@router.post("/{user_id}/disable-2fa", status_code=200)
def admin_disable_2fa(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Admin: kullanicinin 2FA kurulumunu sifirla (cihaz kayboldu durumu)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "Kullanici bulunamadi")
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_last_code = None
    user.totp_last_used_at = None
    db.commit()
    return {
        "detail": "2FA admin tarafindan kapatildi",
        "user_id": user_id,
    }


@router.get("/locked")
def list_locked_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Kilitli + suphelı (3+ failed) kullanicilar."""
    users = (
        db.query(User)
        .filter(
            (User.locked_until.isnot(None)) | (User.failed_login_count >= 3)
        )
        .all()
    )
    return [
        {
            "id": u.id,
            "kullanici_adi": u.kullanici_adi,
            "ad_soyad": u.ad_soyad,
            "failed_login_count": u.failed_login_count or 0,
            "last_failed_login_at": (
                u.last_failed_login_at.isoformat() if u.last_failed_login_at else None
            ),
            "locked_until": (
                u.locked_until.isoformat() if u.locked_until else None
            ),
            "totp_enabled": bool(u.totp_enabled),
        }
        for u in users
    ]
