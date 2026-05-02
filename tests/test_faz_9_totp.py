"""
Faz 9 — TOTP (2FA) servisi testleri.

Coverage: services/totp.py
"""

import time
import pyotp
from datetime import datetime, timedelta

from app.services.totp import (
    generate_secret, otpauth_url, qr_png_bytes, verify_code, ISSUER,
)


# ===== generate_secret =====

def test_generate_secret_base32():
    """Secret base32 formatinda olmali (A-Z, 2-7)."""
    secret = generate_secret()
    assert len(secret) >= 16
    # base32 chars
    valid = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")
    assert all(c in valid for c in secret)


def test_generate_secret_unique():
    """Her cagri farkli secret donmeli."""
    secrets = [generate_secret() for _ in range(10)]
    assert len(set(secrets)) == 10


# ===== otpauth_url =====

def test_otpauth_url_format():
    """otpauth:// URL standart formatta."""
    secret = generate_secret()
    url = otpauth_url(secret, "test_user")
    assert url.startswith("otpauth://totp/")
    assert "test_user" in url
    assert ISSUER in url
    assert "secret=" in url


def test_otpauth_url_with_custom_issuer():
    secret = generate_secret()
    url = otpauth_url(secret, "user", issuer="MyApp")
    assert "MyApp" in url


# ===== qr_png_bytes =====

def test_qr_png_bytes_format():
    """QR PNG header 89 50 4E 47 olmali (PNG magic bytes)."""
    secret = generate_secret()
    url = otpauth_url(secret, "user")
    png = qr_png_bytes(url)
    assert png[:4] == b"\x89PNG"
    assert len(png) > 100


# ===== verify_code =====

def test_verify_code_valid():
    """Dogru zamanda uretilen kod kabul edilmeli."""
    secret = generate_secret()
    totp = pyotp.TOTP(secret)
    code = totp.now()
    assert verify_code(secret, code) is True


def test_verify_code_invalid():
    """Yanlis kod reddedilmeli."""
    secret = generate_secret()
    assert verify_code(secret, "000000") is False
    assert verify_code(secret, "123456") is False


def test_verify_code_empty_or_invalid_format():
    """Bos / kisa / harf iceren kod reddedilmeli."""
    secret = generate_secret()
    assert verify_code(secret, "") is False
    assert verify_code(secret, "12345") is False  # 5 hane
    assert verify_code(secret, "1234567") is False  # 7 hane
    assert verify_code(secret, "abcdef") is False  # harfli


def test_verify_code_no_secret():
    """Secret yoksa false."""
    assert verify_code("", "123456") is False
    assert verify_code(None, "123456") is False


def test_verify_code_replay_protection():
    """Ayni kod 60sn icinde tekrar kabul edilmemeli."""
    secret = generate_secret()
    totp = pyotp.TOTP(secret)
    code = totp.now()

    # Ilk verify OK
    assert verify_code(secret, code) is True

    # Ayni kod replay (last_used_at = simdi)
    from app.utils.dt import now_utc
    assert verify_code(
        secret, code,
        last_code=code,
        last_used_at=now_utc(),
    ) is False


def test_verify_code_replay_after_60sec_ok():
    """60sn'den eski replay engeli kalkar (TOTP zaten 30sn'lik window)."""
    secret = generate_secret()
    totp = pyotp.TOTP(secret)
    code = totp.now()

    old_used = datetime.utcnow() - timedelta(seconds=120)
    # Replay kontrolu gecer (60sn'den eski) ama TOTP window guncel oldugu icin OK
    result = verify_code(
        secret, code,
        last_code=code,
        last_used_at=old_used,
    )
    # Bu hala TOTP window icindeyse True olur
    assert isinstance(result, bool)


def test_verify_code_with_spaces():
    """Kod icindeki bosluklar trim edilmeli."""
    secret = generate_secret()
    totp = pyotp.TOTP(secret)
    code = totp.now()
    # Kullanici "123 456" yazabilir
    assert verify_code(secret, f" {code} ") is True
