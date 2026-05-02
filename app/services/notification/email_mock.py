"""
Mock Email Provider — Faz 14c

Gercek SMTP/SendGrid yerine sadece EmailLog tablosuna yazar.
Development/staging/test icin yeterli.
"""

import uuid as _uuid
from datetime import datetime
from typing import Optional

from app.services.notification.base import (
    NotificationProvider, NotificationResult, NotificationChannel,
)


class MockEmailProvider(NotificationProvider):
    name = "mock_email"
    channel = NotificationChannel.EMAIL

    def send(
        self,
        recipient: str,
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
        from_name: Optional[str] = None,
    ) -> NotificationResult:
        if not recipient or "@" not in recipient:
            return NotificationResult(
                success=False,
                channel=self.channel,
                recipient=recipient,
                provider=self.name,
                error_code="INVALID_EMAIL",
                error_message=f"Gecersiz email: {recipient}",
            )
        return NotificationResult(
            success=True,
            channel=self.channel,
            recipient=recipient,
            provider=self.name,
            provider_message_id=f"MOCK-{_uuid.uuid4().hex[:12]}",
            sent_at=datetime.utcnow(),
            raw_response={
                "mock": True,
                "subject": subject,
                "body_text_len": len(body_text),
                "body_html_len": len(body_html or ""),
                "from_name": from_name,
            },
        )
