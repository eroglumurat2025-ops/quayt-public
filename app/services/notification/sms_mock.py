"""
Mock SMS Provider — Faz 14c

Gercek SMS gateway yerine sadece DB log.
"""

import uuid as _uuid
from datetime import datetime
from typing import Optional

from app.services.notification.base import (
    NotificationProvider, NotificationResult, NotificationChannel,
)


class MockSMSProvider(NotificationProvider):
    name = "mock_sms"
    channel = NotificationChannel.SMS

    def send(
        self,
        recipient: str,
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
        from_name: Optional[str] = None,
    ) -> NotificationResult:
        # SMS recipient = telefon
        if not recipient or len(recipient.strip().replace("+", "").replace(" ", "")) < 10:
            return NotificationResult(
                success=False,
                channel=self.channel,
                recipient=recipient,
                provider=self.name,
                error_code="INVALID_PHONE",
                error_message="Gecersiz telefon",
            )
        return NotificationResult(
            success=True,
            channel=self.channel,
            recipient=recipient,
            provider=self.name,
            provider_message_id=f"SMS-MOCK-{_uuid.uuid4().hex[:12]}",
            sent_at=datetime.utcnow(),
            raw_response={
                "mock": True, "body": body_text[:160], "from": from_name,
            },
        )
