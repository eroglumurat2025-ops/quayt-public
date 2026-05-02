"""
Notification Dispatcher — Faz 14c

Yuksek seviye yardimci: template + context -> email/sms gonderim.

EmailLog tablosuna kayit yapar (audit trail).
"""

import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.services.notification.factory import (
    get_email_provider, get_sms_provider,
)
from app.services.notification.templates import render_email, render_sms
from app.services.notification.base import NotificationResult, NotificationChannel


logger = logging.getLogger(__name__)


def notify(
    db: Optional[Session],
    template: str,
    context: dict,
    *,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    log_event: bool = True,
) -> dict:
    """Template render + email/SMS gonder.

    Args:
        db: SQLAlchemy session (EmailLog yazmak icin — None ise log atlanir)
        template: 'payment.success', 'request.received', vs.
        context: render icin dict ({musteri_unvan, talep_no, ...})
        email: alici email (None ise email gonderilmez)
        phone: alici telefon (None ise SMS gonderilmez)
        log_event: EmailLog tablosuna yaz mi

    Returns:
        {"email": NotificationResult|None, "sms": NotificationResult|None}
    """
    out = {"email": None, "sms": None}

    if email:
        rendered = render_email(template, context)
        if rendered:
            subject, body_text, body_html = rendered
            provider = get_email_provider()
            result = provider.send(
                recipient=email,
                subject=subject,
                body_text=body_text,
                body_html=body_html,
            )
            out["email"] = result
            if log_event and db:
                _log_email(db, email, subject, body_text, result, sablon=template)
        else:
            logger.warning(f"Notification template bulunamadi: {template}")

    if phone:
        sms_text = render_sms(template, context)
        if sms_text:
            sms_provider = get_sms_provider()
            sms_result = sms_provider.send(
                recipient=phone,
                subject="",
                body_text=sms_text,
            )
            out["sms"] = sms_result

    return out


def notify_user(
    db: Optional[Session],
    user_or_customer,
    template: str,
    context: dict,
) -> dict:
    """User veya Customer objesinden email/phone otomatik cikar."""
    email = getattr(user_or_customer, "eposta", None)
    phone = getattr(user_or_customer, "telefon", None) or \
        getattr(user_or_customer, "iletisim_telefon", None)
    return notify(db, template, context, email=email, phone=phone)


def _log_email(
    db: Session,
    recipient: str,
    subject: str,
    body: str,
    result: NotificationResult,
    sablon: str = "notification",
):
    """EmailLog tablosuna yaz (audit)."""
    try:
        from app.models import EmailLog
        log = EmailLog(
            alici=recipient,
            konu=subject[:300],
            icerik=body[:10000],
            sablon=sablon[:50],
            durum="sent" if result.success else "failed",
            provider=result.provider,
            hata_mesaji=result.error_message,
            gonderim_zamani=result.sent_at,
        )
        db.add(log)
        db.flush()
    except Exception as e:
        logger.warning(f"EmailLog yazilamadi: {e}")
