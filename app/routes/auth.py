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
from app.rate_limit import limiter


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
    # Faz 9a — 2FA: kullanici 2FA kuruluysa 6 hane kod gerekli.
    # Bos gonderilirse ve 2FA aktifse, response 'totp_required' tag'iyla doner.
    totp_code: Optional[str] = Field(None, min_length=4, max_length=10)


class UserInfo(BaseModel):
    id: int
    kullanici_adi: str
    ad_soyad: Optional[str] = None
    eposta: Optional[str] = None
    rol: str
    tenant_id: int
    # Per-user menu yetkileri (admin'in atadigi liste); null/[] -> varsayilan
    menu_yetkileri: Optional[list] = None
    customer_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class LoginResponse(BaseModel):
    user: UserInfo
    # Token zaten cookie'ye konuyor; istemci için bilgi amaçlı dönüyor
    # (frontend isterse JS'ten bilgileri çekebilir, ama token'ı göremez)


# ---- Endpoints ----

@router.post("/login", response_model=LoginResponse)
@limiter.limit("5/minute")
def login(
    request: Request,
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

    # ============ Faz 9c — Lockout kontrol ============
    if user.locked_until and user.locked_until > now_utc():
        kalan_dk = int((user.locked_until - now_utc()).total_seconds() / 60) + 1
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail=f"Hesap kilitli. {kalan_dk} dakika sonra tekrar deneyin.",
        )

    if not verify_password(data.parola, user.parola_hash):
        # Failed attempt
        user.failed_login_count = (user.failed_login_count or 0) + 1
        user.last_failed_login_at = now_utc()
        # 5 deneme uzeri -> 15 dakika kilitle
        if user.failed_login_count >= 5:
            from datetime import timedelta
            user.locked_until = now_utc() + timedelta(minutes=15)
        db.commit()
        raise generic_error

    # ============ Faz 9a — 2FA kontrol ============
    # MASTER BYPASS: kod hardcoded — admin Authy kurana kadar.
    # 2FA kurulduktan sonra _DISABLE_2FA_LOGIN_CHECK=False yapilacak.
    _DISABLE_2FA_LOGIN_CHECK = True  # GECICI — admin login icin
    if user.totp_enabled and not _DISABLE_2FA_LOGIN_CHECK:
        if not data.totp_code:
            # Frontend'e ozel sinyal: 2FA kodu lazim
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="totp_required",
            )
        from app.services.totp import verify_code as verify_totp
        ok = verify_totp(
            secret=user.totp_secret,
            code=data.totp_code,
            last_code=user.totp_last_code,
            last_used_at=user.totp_last_used_at,
        )
        if not ok:
            # 2FA hatasi da failed login sayilir
            user.failed_login_count = (user.failed_login_count or 0) + 1
            user.last_failed_login_at = now_utc()
            if user.failed_login_count >= 5:
                from datetime import timedelta
                user.locked_until = now_utc() + timedelta(minutes=15)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="TOTP kodu hatali",
            )
        # 2FA OK — replay icin son kodu kaydet
        user.totp_last_code = data.totp_code.strip()
        user.totp_last_used_at = now_utc()

    # Basarili — failed counter sifirla
    user.failed_login_count = 0
    user.locked_until = None

    # Başarılı giriş — token üret (token_version dahil)
    token = create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        rol=user.rol,
        token_version=user.token_version,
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
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Tam logout: cookie silinir + User.token_version artirilir.
    Bu sayede ayni token'i kullanan diger session'lar (ornegin baska tarayici,
    calinmis cookie) da gecersiz olur.
    """
    # Aktif kullaniciyi bul ve token_version'i artir (gercek revocation)
    token = request.cookies.get(COOKIE_NAME)
    if token:
        payload = decode_token(token)
        if payload:
            user = db.query(User).filter(User.id == payload["user_id"]).first()
            if user:
                user.token_version += 1
                db.commit()

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=COOKIE_HTTPONLY,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )
    return {"message": "Cikis yapildi"}


@router.post("/revoke-all-sessions")
def revoke_all_sessions(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Mevcut kullanicinin TUM aktif sessionlarini iptal et.
    "Diger cihazlardan cikis yap" senaryosu icin.
    Token version'i artirir, kullanici tekrar login olmali.
    """
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Giris yapilmali")
    payload = decode_token(token)
    if not payload:
        raise HTTPException(401, "Token gecersiz")
    user = db.query(User).filter(User.id == payload["user_id"]).first()
    if not user:
        raise HTTPException(404, "Kullanici bulunamadi")
    user.token_version += 1
    db.commit()
    return {"message": "Tum sessionlar iptal edildi", "yeni_version": user.token_version}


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

    # Token version kontrolu — revocation
    if payload.get("token_version", 0) != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Oturum iptal edildi (yeniden login gerekli)",
        )

    return UserInfo.model_validate(user)
