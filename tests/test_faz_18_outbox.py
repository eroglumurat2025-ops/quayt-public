"""
Faz 18 — Outbox dispatcher testleri.
"""
import pytest
from datetime import datetime, timedelta, timezone

from app.models import OutboxMessage
from app.services.outbox_dispatcher import (
    enqueue, dispatch_pending, calculate_backoff,
)


def test_enqueue_creates_message(db):
    msg = enqueue(
        db, target="webhook", message_type="test.event",
        payload={"foo": "bar"}, tenant_id=1,
    )
    assert msg.id is not None
    assert msg.status == "pending"
    assert msg.retry_count == 0


def test_enqueue_idempotent(db):
    """Ayni idempotency_key ile ikinci enqueue mevcut mesaji doner."""
    key = "unique-key-001"
    msg1 = enqueue(
        db, target="webhook", message_type="test", payload={"x": 1},
        idempotency_key=key, tenant_id=1,
    )
    msg2 = enqueue(
        db, target="webhook", message_type="test", payload={"x": 2},
        idempotency_key=key, tenant_id=1,
    )
    assert msg1.id == msg2.id
    # Payload degismedi (idempotency)
    assert msg2.payload == {"x": 1}


def test_calculate_backoff():
    assert calculate_backoff(0) == 30
    assert calculate_backoff(1) == 60
    assert calculate_backoff(2) == 120
    assert calculate_backoff(3) == 240
    # Max 1 saat (3600)
    assert calculate_backoff(20) == 3600


def test_dispatch_mock_handler_success(db):
    """Mock handler basarili oldugunda status=sent."""
    msg = enqueue(
        db, target="gumruk_edi", message_type="vessel_arrival",
        payload={"sefer_no": "TEST123"}, tenant_id=1,
    )
    msg_id = msg.id

    stats = dispatch_pending(db)
    assert stats["sent"] >= 1

    db.expire_all()
    msg = db.query(OutboxMessage).filter(OutboxMessage.id == msg_id).first()
    assert msg.status == "sent"
    assert msg.sent_at is not None


def test_dispatch_unknown_target_marks_failed(db):
    """Bilinmeyen target -> failed."""
    msg = enqueue(
        db, target="unknown_xyz", message_type="test",
        payload={}, tenant_id=1,
    )
    msg_id = msg.id

    stats = dispatch_pending(db)
    assert stats["no_handler"] >= 1

    db.expire_all()
    msg = db.query(OutboxMessage).filter(OutboxMessage.id == msg_id).first()
    assert msg.status == "failed"


def test_dispatch_skips_future_next_attempt(db):
    """next_attempt_at gelecekteyse ele alinmamali."""
    future = datetime.now(timezone.utc) + timedelta(minutes=10)
    msg = OutboxMessage(
        tenant_id=1, target="webhook", message_type="test",
        payload={}, status="pending", next_attempt_at=future,
    )
    db.add(msg)
    db.commit()
    msg_id = msg.id

    stats = dispatch_pending(db)
    db.expire_all()
    msg = db.query(OutboxMessage).filter(OutboxMessage.id == msg_id).first()
    # Hala pending, dispatch atlandi
    assert msg.status == "pending"
