"""
Quayt — 2FA Auth Endpoints (Faz 9a)

Endpoints:
  POST /api/auth/2fa/setup     yeni TOTP secret olustur (qr + secret),
                              kullanicinin onaylamasini bekler (henuz aktif degil)
  GET  /api/auth/2fa/qr        son setup'taki QR'i PNG olarak indir
  POST /api/auth/2fa/verify    setup'tan sonra ilk kodu dogrula -> totp_enabled=True
  POST /api/auth/2fa/disable   2FA'i kapat (mevcut kod + parola gerekir)
  GET  /api/auth/2fa/status    mevcut kullanicinin 2FA durumu

Setup akisi:
  1) POST /setup -> secret olustur, kullaniciya QR + base32 goster (henuz enabled=False)
  2) Kullanici Google Auth/Authy'a ekle
  3) POST /verify {code: "123456"} -> dogrula, basarili ise enabled=True
  4) Sonraki login'lerde parola + TOTP kodu istenir
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.auth import get_current_user, verify_password
from app.services.totp import (
    generate_secret, otpauth_url, qr_png_bytes, verify_code,
)
from app.utils.dt import now_utc


router = APIRouter(prefix="/api/auth/2fa", tags=["auth-2fa"])


# ---- Schemas ----

class SetupResponse(BaseModel):
    secret: str
    otpauth_url: str
    qr_url: str  # GET /api/auth/2fa/qr endpoint
    enabled: bool  # daima False (henuz verify olmadi)


class VerifyRequest(BaseModel):
    code: str = Field(..., min_length=4, max_length=10)


class DisableRequest(BaseModel):
    code: str = Field(..., min_length=4, max_length=10)
    parola: str = Field(..., min_length=1)


class StatusResponse(BaseModel):
    enabled: bool
    pending_secret: bool  # secret yaratilmis ama henuz verify edilmemis


# ---- Endpoints ----

@router.get("/status", response_model=StatusResponse)
def get_2fa_status(
    current_user: User = Depends(get_current_user),
):
    return StatusResponse(
        enabled=bool(current_user.totp_enabled),
        pending_secret=bool(current_user.totp_secret and not current_user.totp_enabled),
    )


@router.post("/setup", response_model=SetupResponse)
def setup_2fa(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Yeni TOTP secret uret + QR URL hazirla. Henuz aktif degil — verify gerekli."""
    if current_user.totp_enabled:
        raise HTTPException(400, "2FA zaten aktif. Once kapatip yeniden kurun.")

    secret = generate_secret()
    current_user.totp_secret = secret
    current_user.totp_enabled = False
    current_user.totp_last_code = None
    current_user.totp_last_used_at = None
    db.commit()

    url = otpauth_url(secret, current_user.kullanici_adi)
    return SetupResponse(
        secret=secret,
        otpauth_url=url,
        qr_url="/api/auth/2fa/qr",
        enabled=False,
    )


@router.get("/qr")
def get_2fa_qr(
    current_user: User = Depends(get_current_user),
):
    """QR PNG bytes — sadece pending secret varken calisir."""
    if not current_user.totp_secret:
        raise HTTPException(404, "Once /setup ile secret olusturun")
    if current_user.totp_enabled:
        raise HTTPException(400, "2FA zaten aktif — QR gosterilmez")
    url = otpauth_url(current_user.totp_secret, current_user.kullanici_adi)
    png = qr_png_bytes(url)
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@router.post("/verify")
def verify_2fa_setup(
    payload: VerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Setup sonrasi ilk kodu dogrula -> totp_enabled=True."""
    if not current_user.totp_secret:
        raise HTTPException(400, "Once /setup ile secret olusturun")
    if current_user.totp_enabled:
        raise HTTPException(400, "2FA zaten aktif")

    ok = verify_code(
        secret=current_user.totp_secret,
        code=payload.code,
        last_code=current_user.totp_last_code,
        last_used_at=current_user.totp_last_used_at,
    )
    if not ok:
        raise HTTPException(401, "TOTP kodu hatali")

    current_user.totp_enabled = True
    current_user.totp_last_code = payload.code.strip()
    current_user.totp_last_used_at = now_utc()
    db.commit()

    return {"message": "2FA aktif edildi", "enabled": True}


@router.post("/disable")
def disable_2fa(
    payload: DisableRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """2FA'i kapat — parola + mevcut TOTP kodu gerekir."""
    if not current_user.totp_enabled:
        raise HTTPException(400, "2FA aktif degil")

    if not verify_password(payload.parola, current_user.parola_hash):
        raise HTTPException(401, "Parola hatali")

    ok = verify_code(
        secret=current_user.totp_secret,
        code=payload.code,
        last_code=current_user.totp_last_code,
        last_used_at=current_user.totp_last_used_at,
    )
    if not ok:
        raise HTTPException(401, "TOTP kodu hatali")

    current_user.totp_enabled = False
    current_user.totp_secret = None
    current_user.totp_last_code = None
    current_user.totp_last_used_at = None
    db.commit()

    return {"message": "2FA devre disi birakildi", "enabled": False}
