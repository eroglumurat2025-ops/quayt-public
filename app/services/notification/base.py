"""
Notification Provider Interface — Faz 14c

Email + SMS provider'lari icin ortak arayuz.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class NotificationChannel(str, Enum):
    EMAIL = "email"
    SMS = "sms"
    PUSH = "push"        # ileride mobile push
    WEBHOOK = "webhook"  # ileride


@dataclass
class NotificationResult:
    """Tek gonderim sonucu."""
    success: bool
    channel: NotificationChannel
    recipient: str  # email adresi veya telefon
    provider: Optional[str] = None
    provider_message_id: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    sent_at: Optional[datetime] = None
    raw_response: Optional[dict] = None


class NotificationProvider(ABC):
    name: str = "abstract"
    channel: NotificationChannel = NotificationChannel.EMAIL

    @abstractmethod
    def send(
        self,
        recipient: str,
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
        from_name: Optional[str] = None,
    ) -> NotificationResult:
        raise NotImplementedError
