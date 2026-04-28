"""
Quayt - Auth Service
Parola hash'leme (bcrypt) ve JWT token üretimi/doğrulama.

Kullanım:
    from app.auth import hash_password, verify_password, create_access_token, decode_token

Tasarım kararları:
    - bcrypt 5.x doğrudan kullanılıyor (passlib uyumsuzluğu nedeniyle).
    - JWT HS256 algoritması, secret .env'den okunuyor.
    - Token süresi default 24 saat, "beni hatırla" için 30 gün.
    - Token payload: {sub: user_id, tenant_id, rol, exp, type}
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from jose import jwt, JWTError

from app.config import settings


# JWT yapılandırması
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24
REMEMBER_ME_EXPIRE_DAYS = 30


# --- Parola hash ---

def hash_password(password: str) -> str:
    """
    Parolayı bcrypt ile hash'ler.
    Cost factor 12 (varsayılan, ~250ms hesaplama, brute-force'a karşı yeterli).
    """
    if not password:
        raise ValueError("Parola bos olamaz")
    # bcrypt bytes ister, encode/decode lazım
    pw_bytes = password.encode("utf-8")
    hashed = bcrypt.hashpw(pw_bytes, bcrypt.gensalt(rounds=12))
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """
    Parolayı hash ile karşılaştırır.
    Yanlış parola -> False (exception fırlatmaz).
    """
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except (ValueError, TypeError):
        # Bozuk hash veya geçersiz format
        return False


# --- JWT token ---

def _get_secret_key() -> str:
    """
    JWT secret key'i config'den alır.
    Eksikse hata fırlat (production'da SECRET_KEY zorunlu).
    """
    key = getattr(settings, "SECRET_KEY", None)
    if not key or len(key) < 16:
        raise RuntimeError(
            "SECRET_KEY .env dosyasinda tanimli ve en az 16 karakter olmali. "
            "Ornek: SECRET_KEY=quayt-development-secret-change-in-prod-2026"
        )
    return key


def create_access_token(
    user_id: int,
    tenant_id: int,
    rol: str,
    token_version: int = 1,
    remember_me: bool = False,
) -> str:
    """
    Kullanıcı için JWT access token üretir.

    Args:
        user_id: Kullanıcının veritabanı id'si
        tenant_id: Hangi tenant (default 1)
        rol: 'admin' | 'operator' | 'muhasebe' | 'veznedar' | 'musteri'
        token_version: User.token_version anlik degeri (revocation icin)
        remember_me: True ise token 30 gün geçerli, False ise 24 saat

    Returns:
        JWT string (cookie içine konacak)
    """
    if remember_me:
        expire = datetime.now(timezone.utc) + timedelta(days=REMEMBER_ME_EXPIRE_DAYS)
    else:
        expire = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)

    payload = {
        "sub": str(user_id),  # JWT spec'i sub'ın string olmasını ister
        "tenant_id": tenant_id,
        "rol": rol,
        "tv": token_version,  # token version — revocation icin
        "exp": expire,
        "type": "access",
    }
    token = jwt.encode(payload, _get_secret_key(), algorithm=JWT_ALGORITHM)
    return token


def decode_token(token: str) -> Optional[dict]:
    """
    JWT token'ı doğrular ve payload'unu döndürür.
    Geçersiz/süresi dolmuş ise None döner (exception fırlatmaz).

    Returns:
        dict {user_id, tenant_id, rol, token_version} veya None
    """
    if not token:
        return None
    try:
        payload = jwt.decode(token, _get_secret_key(), algorithms=[JWT_ALGORITHM])
    except JWTError:
        return None

    # Beklenen alanları kontrol et
    sub = payload.get("sub")
    tenant_id = payload.get("tenant_id")
    rol = payload.get("rol")
    if not sub or tenant_id is None or not rol:
        return None

    try:
        user_id = int(sub)
    except (ValueError, TypeError):
        return None

    return {
        "user_id": user_id,
        "tenant_id": tenant_id,
        "rol": rol,
        "token_version": payload.get("tv", 0),  # eski tokenlarda yok = 0 = invalid
    }


# --- FastAPI Dependencies ---
# Bu helper'lar route'larda Depends() ile kullanılır.
# Örnek:
#     @router.get("/protected")
#     def protected(current_user: User = Depends(get_current_user)):
#         return {"hello": current_user.kullanici_adi}

from fastapi import Request, HTTPException, Depends, status
from sqlalchemy.orm import Session
from app.database import get_db


COOKIE_NAME = "quayt_token"


def get_current_user_optional(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Cookie'den kullanıcıyı çözer. Login değilse None döner (hata atmaz).
    Login zorunlu değilse bunu kullan (örn dashboard public görünüm).
    """
    from app.models import User  # circular import'u önlemek için içeride

    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None

    payload = decode_token(token)
    if not payload:
        return None

    user = db.query(User).filter(
        User.id == payload["user_id"],
        User.tenant_id == payload["tenant_id"],
        User.aktif == True,
    ).first()

    if not user:
        return None

    # JWT revocation kontrolu: token_version eslesmiyor mu?
    # User.token_version artirildiginda (logout, parola degisikligi) tum eski
    # tokenlar otomatik gecersiz olur.
    if payload.get("token_version", 0) != user.token_version:
        return None

    return user


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Login zorunluysa bu dependency'yi kullan. Login değilse 401 atar.
    Tüm korunan API endpoint'leri bunu kullanmalı.
    """
    user = get_current_user_optional(request, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Giris gerekli",
        )
    return user


def require_admin(current_user = Depends(get_current_user)):
    """
    Sadece admin'lerin erişebileceği endpoint'ler için.
    Örn: kullanıcı yönetimi, sistem ayarları, tarife ekleme/silme.
    """
    if current_user.rol != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu islem icin admin yetkisi gerekli",
        )
    return current_user


def require_operator(current_user = Depends(get_current_user)):
    """
    Operator+ erişimi (operator veya admin).
    Örn: hesap oluşturma, manifest yükleme, müşteri ekleme.
    """
    if current_user.rol not in ("admin", "operator"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu islem icin operator veya admin yetkisi gerekli",
        )
    return current_user


def require_veznedar(current_user = Depends(get_current_user)):
    """
    Veznedar+ erişimi (veznedar veya admin).
    Örn: tahsilat yapma, kasa raporu, hesap sorgulama (vezne tarafı).
    """
    if current_user.rol not in ("admin", "veznedar"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu islem icin veznedar veya admin yetkisi gerekli",
        )
    return current_user


def require_musteri(current_user = Depends(get_current_user)):
    """Musteri rolu (portalda kendi verilerini gorebilir)."""
    if current_user.rol not in ("musteri", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu portala musteri olarak girmeniz gerekli",
        )
    return current_user
