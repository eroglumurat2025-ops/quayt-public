"""
Quayt - Auth API Routes
Login, logout, "ben kimim" (whoami) endpoint'leri.

Tasarım:
    - JWT token httpOnly cookie içinde saklanıyor (XSS'e karşı güvenli).
    - SameSite=Lax: CSRF koruması için makul default.
    - Production'da secure=True gerekecek (HTTPS şart). Dev'de False.
    - Cookie adı: 'quayt_token'.
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response, Request, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field, ConfigDict

from app.database import get_db
from app.models import User
from app.auth import verify_password, create_access_token, decode_token
from app.config import settings


router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE_NAME = "quayt_token"
# Cookie ayarları — dev/prod farkı
COOKIE_SECURE = settings.ENVIRONMENT == "production"
# httponly: JavaScript erişemez (XSS koruması)
# samesite=lax: CSRF koruması
COOKIE_HTTPONLY = True
COOKIE_SAMESITE = "lax"


# ---- Schemas ----

class LoginRequest(BaseModel):
    kullanici_adi: str = Field(..., min_length=1, max_length=50)
    parola: str = Field(..., min_length=1)
    beni_hatirla: bool = False


class UserInfo(BaseModel):
    id: int
    kullanici_adi: str
    ad_soyad: Optional[str] = None
    eposta: Optional[str] = None
    rol: str
    tenant_id: int

    model_config = ConfigDict(from_attributes=True)


class LoginResponse(BaseModel):
    user: UserInfo
    # Token zaten cookie'ye konuyor; istemci için bilgi amaçlı dönüyor
    # (frontend isterse JS'ten bilgileri çekebilir, ama token'ı göremez)


# ---- Endpoints ----

@router.post("/login", response_model=LoginResponse)
def login(
    data: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Kullanıcı girişi. Başarılıysa JWT token httpOnly cookie'ye konur.
    """
    # Kullanıcıyı bul (default tenant=1, multi-tenant'a açıldığında
    # tenant tarayıcıda tanımlanır veya subdomain'den alınır)
    user = db.query(User).filter(
        User.tenant_id == 1,
        User.kullanici_adi == data.kullanici_adi,
    ).first()

    # Bilinçli olarak "kullanıcı yok" ile "parola yanlış" arasında
    # ayırt edilebilir hata mesajı vermiyoruz (timing attack + enumeration koruması)
    generic_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Kullanici adi veya parola hatali",
    )

    if not user:
        # Boş bir hash ile verify çağır — timing'i sabitle
        verify_password(data.parola, "$2b$12$" + "x" * 53)
        raise generic_error

    if not user.aktif:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hesap pasif durumda. Yoneticinizle iletisime gecin.",
        )

    if not verify_password(data.parola, user.parola_hash):
        raise generic_error

    # Başarılı giriş — token üret
    token = create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        rol=user.rol,
        remember_me=data.beni_hatirla,
    )

    # Cookie süresi (saniye)
    if data.beni_hatirla:
        max_age = 30 * 24 * 60 * 60  # 30 gün
    else:
        max_age = 24 * 60 * 60  # 24 saat

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=COOKIE_HTTPONLY,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )

    # Son giriş zamanını güncelle
    user.son_giris = now_utc()
    db.commit()

    return LoginResponse(user=UserInfo.model_validate(user))


@router.post("/logout")
def logout(response: Response):
    """
    Cookie'yi sil. Token JWT olduğu için server tarafında "iptal" edilemez,
    sadece istemcide silinir. Süresi dolduğunda zaten geçersiz olur.
    """
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=COOKIE_HTTPONLY,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )
    return {"message": "Cikis yapildi"}


@router.get("/me", response_model=UserInfo)
def whoami(request: Request, db: Session = Depends(get_db)):
    """
    Aktif kullanıcının bilgilerini döner. Cookie'den token okuyup doğrular.
    Kimlik yoksa 401.
    """
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Giris yapilmamis",
        )

    payload = decode_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Oturum suresi dolmus veya gecersiz token",
        )

    user = db.query(User).filter(
        User.id == payload["user_id"],
        User.tenant_id == payload["tenant_id"],
    ).first()

    if not user or not user.aktif:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kullanici bulunamadi veya pasif",
        )

    return UserInfo.model_validate(user)
