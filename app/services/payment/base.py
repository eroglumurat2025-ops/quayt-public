"""
Payment Provider Interface — Faz 14b

3D Secure online odeme provider'lari icin abstract.

Akis:
  1. initiate(amount, ...) -> PaymentInitiateResult
     - provider_session_id (Iyzico token, PayTR oid)
     - redirect_url (kullaniciya gosterilecek 3D Secure sayfasi)
  2. Kullanici karti gerir, banka onaylar
  3. Provider callback'e POST atar
  4. handle_callback(payload) -> PaymentCallbackResult
     - success, amount, currency, transaction_id
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class PaymentStatus(str, Enum):
    """Odeme durumu."""
    PENDING = "pending"           # Initiate edildi, kullanici henuz odemedi
    SUCCESS = "success"           # Basarili
    FAILED = "failed"             # Banka reddi
    CANCELLED = "cancelled"       # Kullanici iptal
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"
    CHARGEBACK = "chargeback"     # Itiraz


@dataclass
class PaymentInitiateResult:
    """Sanal POS sayfasina yonlendirme sonucu."""
    success: bool
    provider_session_id: Optional[str] = None  # Iyzico token / PayTR oid
    redirect_url: Optional[str] = None         # 3D Secure sayfa URL
    expires_at: Optional[datetime] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    raw_response: Optional[dict] = None
    provider: Optional[str] = None


@dataclass
class PaymentCallbackResult:
    """Provider callback'inden cikan sonuc."""
    success: bool
    provider_session_id: Optional[str] = None
    transaction_id: Optional[str] = None       # Banka islem no
    amount: Optional[float] = None
    currency: str = "TRY"
    status: PaymentStatus = PaymentStatus.PENDING
    masked_card: Optional[str] = None          # 411111****1111
    bank: Optional[str] = None
    installment: int = 1
    reference: Optional[str] = None            # Quayt tarafi reference (talep_no)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    raw_response: Optional[dict] = None
    paid_at: Optional[datetime] = None
    provider: Optional[str] = None


class PaymentError(Exception):
    """Sanal POS provider hatasi."""
    def __init__(self, message: str, code: Optional[str] = None, raw: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.raw = raw


class PaymentProvider(ABC):
    """
    Sanal POS provider abstract.

    Implementasyon:
      - MockProvider: dev/staging
      - IyzicoProvider: Iyzico tek tikla odeme + 3D Secure
      - PayTRProvider: PayTR API
      - GarantiVPOSProvider: Garanti BBVA Sanal POS
      - ZiraatVPOSProvider: Ziraat Bankasi
      - vs.

    name: 'mock' | 'iyzico' | 'paytr' | ...
    environment: 'production' | 'sandbox' | 'test'
    """
    name: str = "abstract"
    environment: str = "test"

    @abstractmethod
    def initiate(
        self,
        amount: float,
        currency: str = "TRY",
        reference: str = "",
        customer_email: Optional[str] = None,
        customer_phone: Optional[str] = None,
        customer_name: Optional[str] = None,
        callback_url: str = "",
        description: str = "",
    ) -> PaymentInitiateResult:
        """Sanal POS oturumu baslat (3D Secure).

        Args:
            amount: TL tutar (KDV dahil)
            currency: 'TRY' (default)
            reference: Quayt tarafi tekil ID (talep_no veya invoice_id)
            customer_*: musteri bilgileri (banka 3D ekraninda gosterir)
            callback_url: provider basarili/basarisiz callback
            description: aciklama (banka istemiyorsa rapor icin)

        Returns:
            PaymentInitiateResult — redirect_url ile kullanici 3D'e gider
        """
        raise NotImplementedError

    @abstractmethod
    def handle_callback(
        self,
        payload: dict,
        signature: Optional[str] = None,
    ) -> PaymentCallbackResult:
        """Provider callback POST body'sini parse et + dogrula.

        Args:
            payload: provider raw POST body
            signature: HMAC veya benzeri imza (provider verirse)

        Returns:
            PaymentCallbackResult — success/failed
        """
        raise NotImplementedError

    @abstractmethod
    def check_status(self, provider_session_id: str) -> PaymentCallbackResult:
        """Daha once initiate edilmis odeme durumu sorgu."""
        raise NotImplementedError

    def refund(
        self,
        provider_transaction_id: str,
        amount: float,
        reason: str = "",
    ) -> PaymentCallbackResult:
        """Iade — opsiyonel (her provider implement etmek zorunda degil)."""
        return PaymentCallbackResult(
            success=False,
            error_code="NOT_IMPLEMENTED",
            error_message="Refund bu provider'da implement edilmedi",
            provider=self.name,
        )
