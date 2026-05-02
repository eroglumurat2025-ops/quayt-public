"""
Quayt — TOTP / 2FA Service (Faz 9a)

Per-user TOTP secret yonetimi + dogrulama.

pyotp kullanir, Google Authenticator / Authy / 1Password ile uyumlu.

Replay koruma: ayni kod (sn -> 6 hane) 30 sn icinde tekrar kabul edilmez.
"""

from datetime import datetime, timedelta
from io import BytesIO
from typing import Optional

import pyotp
import qrcode

from app.utils.dt import now_utc


ISSUER = "Quayt"


def generate_secret() -> str:
    """Yeni base32 TOTP secret uret (160 bit)."""
    return pyotp.random_base32()


def otpauth_url(secret: str, kullanici_adi: str, issuer: str = ISSUER) -> str:
    """otpauth:// URL — QR olarak gosterilir."""
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=kullanici_adi, issuer_name=issuer)


def qr_png_bytes(otpauth: str) -> bytes:
    """otpauth URL'i PNG QR'a cevir."""
    img = qrcode.make(otpauth, box_size=6, border=2)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def verify_code(
    secret: str,
    code: str,
    last_code: Optional[str] = None,
    last_used_at: Optional[datetime] = None,
    valid_window: int = 1,
) -> bool:
    """TOTP kodunu dogrula.

    - secret: User.totp_secret
    - code: kullanicinin girdigi 6 hane
    - last_code/last_used_at: replay koruma (ayni kod 60sn icinde tekrar olamaz)
    - valid_window: 1 -> +/-30sn tolerans (saat senkronizasyonu icin)

    Returns: True if valid + not replay, else False
    """
    if not secret or not code:
        return False
    code = code.strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False

    # Replay kontrol
    if last_code and last_used_at and code == last_code:
        # Ayni kod 60 saniyeden yeni ise reddet
        delta = (now_utc() - last_used_at).total_seconds()
        if delta < 60:
            return False

    totp = pyotp.TOTP(secret)
    return totp.verify(code, valid_window=valid_window)
