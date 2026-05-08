"""
Quayt — Scale Provider Abstract Base
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


@dataclass
class ScaleReading:
    """Bir kantar tartim olcumu — provider'dan gelen veri."""
    plaka: Optional[str] = None
    konteyner_no: Optional[str] = None
    brut_kg: float = 0.0
    dara_kg: float = 0.0
    net_kg: float = 0.0
    tarih: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    kantar_kod: Optional[str] = None
    operator: Optional[str] = None
    raw_data: dict = field(default_factory=dict)


@dataclass
class ScaleResult:
    """Tartim isleme sonucu — bir webhook isleme cevabi."""
    success: bool
    weighing_id: Optional[int] = None
    message: Optional[str] = None
    error: Optional[str] = None


class ScaleProvider(ABC):
    """Soyut kantar provider — hem push hem pull akislari icin."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider adi (mock/webhook/tartim_saha vs.)"""

    @abstractmethod
    def parse_webhook(self, payload: dict, headers: dict) -> ScaleReading:
        """Webhook'tan gelen JSON'u standart ScaleReading'e cevir.

        Provider'a ozel field mapping yapilir.
        """

    def verify_signature(self, payload: dict, headers: dict) -> bool:
        """HMAC veya secret token ile imza dogrula. Default: True (acik).

        Production'da provider'a gore override edilir.
        """
        return True

    def pull_latest(self, since: Optional[datetime] = None) -> list[ScaleReading]:
        """Polling — son tartimlari cek. Mock disinda implementasyon ister."""
        return []
