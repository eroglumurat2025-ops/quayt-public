"""
SMTP Email Provider — Faz 14c

Standard SMTP (Gmail, SES, herhangi bir mail sunucu) ile email gonderim.

Env:
  SMTP_HOST=smtp.gmail.com
  SMTP_PORT=587
  SMTP_USER=
  SMTP_PASSWORD=
  SMTP_FROM=noreply@quayt.io
  SMTP_FROM_NAME="Quayt"
  SMTP_USE_TLS=true
"""

import smtplib
import uuid as _uuid
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

from app.services.notification.base import (
    NotificationProvider, NotificationResult, NotificationChannel,
)


class SMTPEmailProvider(NotificationProvider):
    name = "smtp"
    channel = NotificationChannel.EMAIL

    def __init__(
        self,
        host: str,
        port: int = 587,
        username: str = "",
        password: str = "",
        from_address: str = "noreply@quayt.io",
        from_name: str = "Quayt",
        use_tls: bool = True,
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.from_address = from_address
        self.from_name = from_name
        self.use_tls = use_tls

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
                success=False, channel=self.channel, recipient=recipient,
                provider=self.name,
                error_code="INVALID_EMAIL",
                error_message="Gecersiz email",
            )
        if not self.host or not self.from_address:
            return NotificationResult(
                success=False, channel=self.channel, recipient=recipient,
                provider=self.name,
                error_code="NOT_CONFIGURED",
                error_message="SMTP_HOST/SMTP_FROM ayarlanmamis",
            )

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{from_name or self.from_name} <{self.from_address}>"
        msg["To"] = recipient

        msg.attach(MIMEText(body_text, "plain", "utf-8"))
        if body_html:
            msg.attach(MIMEText(body_html, "html", "utf-8"))

        try:
            with smtplib.SMTP(self.host, self.port, timeout=20) as server:
                if self.use_tls:
                    server.starttls()
                if self.username and self.password:
                    server.login(self.username, self.password)
                server.send_message(msg)
            return NotificationResult(
                success=True,
                channel=self.channel,
                recipient=recipient,
                provider=self.name,
                provider_message_id=f"SMTP-{_uuid.uuid4().hex[:12]}",
                sent_at=datetime.utcnow(),
            )
        except Exception as e:
            return NotificationResult(
                success=False, channel=self.channel, recipient=recipient,
                provider=self.name,
                error_code="SMTP_ERROR",
                error_message=str(e),
            )
