"""
Quayt — Notification (Email + SMS) — Faz 14c

Modul yapisi:
  base.py        - NotificationProvider abstract + Result
  email_mock.py  - Mock email (DB log only)
  email_smtp.py  - SMTP gonderim (genel)
  email_sendgrid.py - SendGrid API skeleton
  sms_mock.py    - Mock SMS
  sms_netgsm.py  - Netgsm SMS skeleton
  templates.py   - HTML/text email + SMS sablonlari
  factory.py     - env-based secim
  events.py      - DB event hook -> notification

Kullanim:
    from app.services.notification import notify_user
    notify_user(
        user_or_email="cust@example.com",
        template="payment.success",
        context={"talep_no": "TLP-001", "amount": 120},
    )
"""

from app.services.notification.base import (
    NotificationProvider,
    NotificationResult,
    NotificationChannel,
)
from app.services.notification.factory import (
    get_email_provider,
    get_sms_provider,
)
from app.services.notification.dispatcher import notify, notify_user

__all__ = [
    "NotificationProvider",
    "NotificationResult",
    "NotificationChannel",
    "get_email_provider",
    "get_sms_provider",
    "notify",
    "notify_user",
]
