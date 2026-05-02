"""
Notification Factory — Faz 14c

Env-based provider secimi.

Email:
  EMAIL_PROVIDER=mock|smtp|sendgrid (default: mock)

SMS:
  SMS_PROVIDER=mock|netgsm|iletimerkezi (default: mock)
"""

import os
from functools import lru_cache

from app.services.notification.base import NotificationProvider
from app.services.notification.email_mock import MockEmailProvider
from app.services.notification.email_smtp import SMTPEmailProvider
from app.services.notification.sms_mock import MockSMSProvider


def _build_email_provider() -> NotificationProvider:
    name = os.getenv("EMAIL_PROVIDER", "mock").strip().lower()
    if name == "smtp":
        return SMTPEmailProvider(
            host=os.getenv("SMTP_HOST", ""),
            port=int(os.getenv("SMTP_PORT", "587")),
            username=os.getenv("SMTP_USER", ""),
            password=os.getenv("SMTP_PASSWORD", ""),
            from_address=os.getenv("SMTP_FROM", "noreply@quayt.io"),
            from_name=os.getenv("SMTP_FROM_NAME", "Quayt"),
            use_tls=os.getenv("SMTP_USE_TLS", "true").lower() in ("true", "1"),
        )
    if name == "sendgrid":
        try:
            from app.services.notification.email_sendgrid import SendgridProvider
            return SendgridProvider(api_key=os.getenv("SENDGRID_API_KEY", ""))
        except ImportError:
            return MockEmailProvider()
    return MockEmailProvider()


def _build_sms_provider() -> NotificationProvider:
    name = os.getenv("SMS_PROVIDER", "mock").strip().lower()
    if name == "netgsm":
        try:
            from app.services.notification.sms_netgsm import NetgsmProvider
            return NetgsmProvider(
                user=os.getenv("NETGSM_USER", ""),
                password=os.getenv("NETGSM_PASSWORD", ""),
                header=os.getenv("NETGSM_HEADER", "QUAYT"),
            )
        except ImportError:
            return MockSMSProvider()
    return MockSMSProvider()


@lru_cache(maxsize=1)
def get_email_provider() -> NotificationProvider:
    return _build_email_provider()


@lru_cache(maxsize=1)
def get_sms_provider() -> NotificationProvider:
    return _build_sms_provider()


def reset_provider_cache():
    get_email_provider.cache_clear()
    get_sms_provider.cache_clear()
