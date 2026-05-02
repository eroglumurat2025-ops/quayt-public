"""
Faz 14c — Notification (Email + SMS) testleri.
"""

import os
import pytest

from app.services.notification.email_mock import MockEmailProvider
from app.services.notification.sms_mock import MockSMSProvider
from app.services.notification.templates import (
    EMAIL_TEMPLATES, SMS_TEMPLATES, render_email, render_sms,
)
from app.services.notification.dispatcher import notify
from app.services.notification.base import NotificationChannel


# ===== Mock email =====

def test_mock_email_send():
    p = MockEmailProvider()
    r = p.send("test@example.com", "Test", "Body", "<p>Body</p>")
    assert r.success is True
    assert r.channel == NotificationChannel.EMAIL
    assert r.provider_message_id is not None
    assert r.sent_at is not None


def test_mock_email_invalid_address():
    p = MockEmailProvider()
    r = p.send("not-an-email", "Test", "Body")
    assert r.success is False
    assert r.error_code == "INVALID_EMAIL"


def test_mock_sms_send():
    p = MockSMSProvider()
    r = p.send("+905551234567", "", "Test mesaj")
    assert r.success is True
    assert r.channel == NotificationChannel.SMS


def test_mock_sms_invalid_phone():
    p = MockSMSProvider()
    r = p.send("123", "", "Body")
    assert r.success is False
    assert r.error_code == "INVALID_PHONE"


# ===== Templates =====

def test_email_templates_keys_match():
    """Tum email template'leri 7 yedek soz."""
    expected_keys = [
        "request.received",
        "request.received_paid",
        "payment.success",
        "payment.failed",
        "cfs.completed",
        "invoice.created",
        "invoice.acente_toplu",
    ]
    for k in expected_keys:
        assert k in EMAIL_TEMPLATES, f"Missing email template: {k}"


def test_sms_templates_count():
    assert len(SMS_TEMPLATES) >= 5


def test_render_email_payment_success():
    result = render_email("payment.success", {
        "musteri_unvan": "Test AS",
        "talep_no": "TLP-001",
        "amount": 120.50,
        "masked_card": "4111**1111",
        "transaction_id": "TXN-123",
        "cfs_no": "CFS-001",
    })
    assert result is not None
    subject, body_text, body_html = result
    assert "TLP-001" in subject
    assert "Test AS" in body_text
    assert "120.5" in body_text
    assert "TLP-001" in body_html


def test_render_email_unknown_template():
    assert render_email("non.existent", {}) is None


def test_render_email_missing_keys():
    """Eksik key -> None doner (template hatasi)."""
    r = render_email("payment.success", {"musteri_unvan": "X"})  # eksik key
    assert r is None


def test_render_sms_max_160():
    """SMS 160 karakter ile sinirli."""
    s = render_sms("payment.success", {
        "talep_no": "TLP-001", "amount": 100, "cfs_no": "CFS-1",
    })
    assert s is not None
    assert len(s) <= 160


def test_render_sms_unknown():
    assert render_sms("xxx", {}) is None


# ===== Dispatcher =====

def test_notify_email_only(db):
    """Email-only — phone yok."""
    out = notify(
        db=db,
        template="payment.success",
        context={
            "musteri_unvan": "X",
            "talep_no": "T1",
            "amount": 50,
            "masked_card": "X",
            "transaction_id": "T",
            "cfs_no": "C",
        },
        email="user@example.com",
        phone=None,
    )
    assert out["email"] is not None
    assert out["email"].success is True
    assert out["sms"] is None


def test_notify_both_channels(db):
    out = notify(
        db=db,
        template="cfs.completed",
        context={
            "musteri_unvan": "X",
            "talep_no": "T1",
            "cfs_no": "C1",
        },
        email="user@example.com",
        phone="+905551234567",
    )
    assert out["email"] is not None
    assert out["email"].success is True
    assert out["sms"] is not None
    assert out["sms"].success is True


def test_notify_unknown_template(db):
    """Bilinmeyen template -> email/sms None doner (silent skip)."""
    out = notify(
        db=db,
        template="non.existent",
        context={},
        email="user@example.com",
        phone="+905551234567",
    )
    assert out["email"] is None
    assert out["sms"] is None


def test_notify_logs_to_email_log(db):
    """Email gonderildiginde EmailLog'a yaz."""
    from app.models import EmailLog

    notify(
        db=db,
        template="payment.success",
        context={
            "musteri_unvan": "X", "talep_no": "T1", "amount": 50,
            "masked_card": "X", "transaction_id": "T", "cfs_no": "C",
        },
        email="logtest@example.com",
    )

    log = (
        db.query(EmailLog)
        .filter(EmailLog.alici == "logtest@example.com")
        .first()
    )
    assert log is not None
    assert log.durum == "sent"
    assert log.sablon == "payment.success"


# ===== Factory =====

def test_factory_default_mock():
    from app.services.notification.factory import _build_email_provider, _build_sms_provider
    os.environ.pop("EMAIL_PROVIDER", None)
    os.environ.pop("SMS_PROVIDER", None)
    e = _build_email_provider()
    s = _build_sms_provider()
    assert e.name == "mock_email"
    assert s.name == "mock_sms"


def test_factory_smtp_no_config_fallback():
    """SMTP secilmis ama host bos -> SMTPProvider yine instantiate olur ama gonderim fail."""
    from app.services.notification.factory import _build_email_provider
    os.environ["EMAIL_PROVIDER"] = "smtp"
    os.environ.pop("SMTP_HOST", None)
    try:
        p = _build_email_provider()
        assert p.name == "smtp"
        # send -> NOT_CONFIGURED
        r = p.send("test@example.com", "T", "B")
        assert r.success is False
        assert r.error_code == "NOT_CONFIGURED"
    finally:
        os.environ.pop("EMAIL_PROVIDER", None)
