"""
Quayt — Outbox Dispatcher (Faz 18)

Outbox tablosundaki bekleyen mesajlari dis sistemlere gonderir.
Cron'dan dakikada bir cagrilir.

Akis:
  1. status='pending' AND next_attempt_at<=now mesajlari sec
  2. Hedef sisteme gore handler cagir (gumruk_edi/erp/vts/webhook)
  3. Basarili -> status=sent
  4. Basarisiz -> retry_count++, exponential backoff
  5. retry_count >= max_retries -> status=failed (DLQ)
"""
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.models import OutboxMessage


logger = logging.getLogger(__name__)


# Hedef sistem -> handler fonksiyonu
# Her handler payload alir, (success: bool, response: dict, error: str)
# tuple'i doner.
_HANDLERS: dict[str, Callable] = {}


def register_handler(target: str):
    """Decorator: hedef sistem icin handler kaydet."""
    def decorator(fn):
        _HANDLERS[target] = fn
        return fn
    return decorator


@register_handler("webhook")
def handle_webhook(message: OutboxMessage) -> tuple[bool, dict, Optional[str]]:
    """Generic webhook POST.

    payload: {url, body, headers}
    """
    import urllib.request
    import urllib.error
    import json as _json

    url = message.endpoint_url or message.payload.get("url")
    if not url:
        return False, {}, "endpoint_url veya payload.url gerekli"

    body = message.payload.get("body", {})
    headers = message.payload.get("headers", {"Content-Type": "application/json"})

    try:
        req = urllib.request.Request(
            url,
            data=_json.dumps(body).encode("utf-8") if isinstance(body, (dict, list)) else str(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            response_body = resp.read().decode("utf-8", errors="replace")[:1000]
            return True, {
                "status_code": resp.status,
                "response_body": response_body,
            }, None
    except urllib.error.HTTPError as e:
        return False, {"status_code": e.code}, f"HTTP {e.code}: {e.reason}"
    except Exception as e:
        return False, {}, str(e)


@register_handler("gumruk_edi")
def handle_gumruk_edi(message: OutboxMessage) -> tuple[bool, dict, Optional[str]]:
    """Turkiye Gumruk EDI — BAGS/BPS/LDM mesajlari.

    Uretim entegrasyonu icin gercek SOAP/REST endpoint gerekir.
    Su an: mock (basarili kaydet, request log'la).
    """
    import os
    if os.environ.get("GUMRUK_EDI_PROVIDER", "mock") == "mock":
        # Mock — sadece log
        logger.info("[gumruk_edi MOCK] %s -> %s",
                    message.message_type, str(message.payload)[:200])
        return True, {
            "mock": True,
            "message_type": message.message_type,
            "received_at": datetime.now(timezone.utc).isoformat(),
        }, None
    # TODO: gercek SOAP/REST cagrisi (BAGS, BPS, LDM)
    return False, {}, "Gumruk EDI provider yapilandirilmamis"


@register_handler("erp_logo")
@register_handler("erp_sap")
@register_handler("erp_mikro")
def handle_erp(message: OutboxMessage) -> tuple[bool, dict, Optional[str]]:
    """ERP entegrasyon — Logo/SAP/Mikro.

    Uretim icin SOAP/REST veya XML upload gerekir.
    Su an: mock + ozet log.
    """
    import os
    provider_env = f"{message.target.upper()}_PROVIDER"
    if os.environ.get(provider_env, "mock") == "mock":
        logger.info("[%s MOCK] %s -> %s",
                    message.target, message.message_type, str(message.payload)[:200])
        return True, {
            "mock": True,
            "target": message.target,
            "message_type": message.message_type,
        }, None
    return False, {}, f"{message.target} provider yapilandirilmamis"


@register_handler("vts")
def handle_vts(message: OutboxMessage) -> tuple[bool, dict, Optional[str]]:
    """VTS (Vessel Traffic System) bildirimi."""
    import os
    if os.environ.get("VTS_PROVIDER", "mock") == "mock":
        logger.info("[vts MOCK] %s -> %s",
                    message.message_type, str(message.payload)[:200])
        return True, {"mock": True, "message_type": message.message_type}, None
    return False, {}, "VTS provider yapilandirilmamis"


def calculate_backoff(retry_count: int, base_seconds: int = 30) -> int:
    """Exponential backoff: 30s, 1m, 2m, 4m, 8m, 16m..."""
    return min(base_seconds * (2 ** retry_count), 3600)  # Max 1 saat


def dispatch_pending(db: Session, batch_size: int = 50) -> dict:
    """Bekleyen mesajlari isle. Cron'dan cagrilir.

    Returns:
        {selected, sent, failed, retried}
    """
    now = datetime.now(timezone.utc)
    candidates = (
        db.query(OutboxMessage)
        .filter(OutboxMessage.status == "pending")
        .filter(
            (OutboxMessage.next_attempt_at == None) |  # noqa: E711
            (OutboxMessage.next_attempt_at <= now)
        )
        .order_by(OutboxMessage.created_at)
        .limit(batch_size)
        .all()
    )

    stats = {
        "selected": len(candidates),
        "sent": 0,
        "retried": 0,
        "failed": 0,
        "no_handler": 0,
    }

    for msg in candidates:
        # Mark sending (race condition koruma)
        msg.status = "sending"
        db.commit()

        handler = _HANDLERS.get(msg.target)
        if not handler:
            msg.status = "failed"
            msg.last_error = f"Hedef icin handler yok: {msg.target}"
            db.commit()
            stats["no_handler"] += 1
            continue

        try:
            success, response, error = handler(msg)
        except Exception as e:
            success, response, error = False, {}, str(e)
            logger.exception("Handler exception: %s", msg.target)

        if success:
            msg.status = "sent"
            msg.sent_at = datetime.now(timezone.utc)
            msg.response_data = response
            msg.last_error = None
            stats["sent"] += 1
        else:
            msg.retry_count += 1
            msg.last_error = error or "Bilinmeyen hata"
            msg.response_data = response

            if msg.retry_count >= msg.max_retries:
                # DLQ
                msg.status = "failed"
                stats["failed"] += 1
                logger.warning(
                    "Outbox DLQ: msg #%d %s/%s -> %s",
                    msg.id, msg.target, msg.message_type, error,
                )
            else:
                # Schedule retry
                backoff = calculate_backoff(msg.retry_count)
                msg.status = "pending"
                msg.next_attempt_at = (
                    datetime.now(timezone.utc) + timedelta(seconds=backoff)
                )
                stats["retried"] += 1

        db.commit()

    return stats


def enqueue(
    db: Session,
    target: str,
    message_type: str,
    payload: dict,
    *,
    endpoint_url: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    max_retries: int = 5,
    tenant_id: int = 1,
    user_id: Optional[int] = None,
) -> OutboxMessage:
    """Outbox'a yeni mesaj ekle (uygulama kodundan kullanilir).

    Idempotency: ayni idempotency_key ile ikinci enqueue, mevcut mesaji doner.
    """
    if idempotency_key:
        existing = db.query(OutboxMessage).filter(
            OutboxMessage.idempotency_key == idempotency_key,
        ).first()
        if existing:
            return existing

    msg = OutboxMessage(
        tenant_id=tenant_id,
        target=target,
        message_type=message_type,
        payload=payload,
        endpoint_url=endpoint_url,
        idempotency_key=idempotency_key,
        max_retries=max_retries,
        status="pending",
        created_by_user_id=user_id,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg
