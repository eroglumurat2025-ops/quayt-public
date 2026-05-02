"""
Mock Payment Provider — Faz 14b

Development/staging icin gercek POS API cagrisi olmadan akisi simule eder.

Modlar (env QUAYT_PAYMENT_MOCK_MODE):
  - success (default): callback'te SUCCESS doner
  - fail: callback'te FAILED doner
  - cancelled: kullanici iptal etmis gibi
"""

import uuid as uuid_lib
from datetime import datetime, timedelta
from typing import Optional

from app.services.payment.base import (
    PaymentProvider, PaymentInitiateResult, PaymentCallbackResult, PaymentStatus,
)


class MockProvider(PaymentProvider):
    """Mock — gercek API cagri yok.

    initiate() -> redirect_url = /api/payments/mock-3d-secure?session=...
                  (UI'da bu sayfa Mock 3D ekranini gosterir)
    handle_callback() -> mode'a gore success/fail
    """
    name = "mock"
    environment = "test"

    def __init__(self, mode: str = "success", base_url: str = ""):
        self.mode = mode
        self.base_url = base_url or "http://localhost:8000"

    def _gen_session_id(self) -> str:
        return f"MOCK-{uuid_lib.uuid4().hex[:16].upper()}"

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
        if amount <= 0:
            return PaymentInitiateResult(
                success=False,
                error_code="INVALID_AMOUNT",
                error_message="Tutar 0 veya negatif olamaz",
                provider=self.name,
            )

        session = self._gen_session_id()
        # Mock 3D Secure sayfasi — UI'da sahte kart girisi formu
        redirect = (
            f"{self.base_url}/payment-3d-mock"
            f"?session={session}"
            f"&amount={amount}"
            f"&ref={reference}"
            f"&callback={callback_url}"
        )
        return PaymentInitiateResult(
            success=True,
            provider_session_id=session,
            redirect_url=redirect,
            expires_at=datetime.utcnow() + timedelta(minutes=15),
            raw_response={
                "mock": True,
                "amount": amount,
                "currency": currency,
                "reference": reference,
                "callback_url": callback_url,
            },
            provider=self.name,
        )

    def handle_callback(
        self,
        payload: dict,
        signature: Optional[str] = None,
    ) -> PaymentCallbackResult:
        session_id = payload.get("session") or payload.get("provider_session_id")
        if not session_id:
            return PaymentCallbackResult(
                success=False,
                error_code="NO_SESSION",
                error_message="Session ID yok",
                provider=self.name,
            )

        # Mock: payload'da 'mock_outcome' varsa onu kullan, yoksa env mode
        outcome = payload.get("mock_outcome", self.mode)

        if outcome == "fail":
            return PaymentCallbackResult(
                success=False,
                provider_session_id=session_id,
                status=PaymentStatus.FAILED,
                amount=float(payload.get("amount", 0)),
                reference=payload.get("reference") or payload.get("ref"),
                error_code="MOCK_FAIL",
                error_message="Mock provider 'fail' modunda — banka reddetti",
                provider=self.name,
            )

        if outcome == "cancelled":
            return PaymentCallbackResult(
                success=False,
                provider_session_id=session_id,
                status=PaymentStatus.CANCELLED,
                amount=float(payload.get("amount", 0)),
                reference=payload.get("reference") or payload.get("ref"),
                error_code="USER_CANCEL",
                error_message="Kullanici 3D ekranini kapatti",
                provider=self.name,
            )

        # Success
        return PaymentCallbackResult(
            success=True,
            provider_session_id=session_id,
            transaction_id=f"TXN-{uuid_lib.uuid4().hex[:12].upper()}",
            amount=float(payload.get("amount", 0)),
            currency=payload.get("currency", "TRY"),
            status=PaymentStatus.SUCCESS,
            masked_card=payload.get("masked_card", "411111****1111"),
            bank=payload.get("bank", "MOCK_BANK"),
            installment=int(payload.get("installment", 1)),
            reference=payload.get("reference") or payload.get("ref"),
            paid_at=datetime.utcnow(),
            raw_response={"mock": True, **payload},
            provider=self.name,
        )

    def check_status(self, provider_session_id: str) -> PaymentCallbackResult:
        if not provider_session_id:
            return PaymentCallbackResult(
                success=False,
                error_code="NO_SESSION",
                error_message="Session ID gerekli",
                provider=self.name,
            )
        return PaymentCallbackResult(
            success=True,
            provider_session_id=provider_session_id,
            status=PaymentStatus.SUCCESS if self.mode == "success" else PaymentStatus.PENDING,
            provider=self.name,
            raw_response={"mock": True, "checked": True},
        )

    def refund(
        self,
        provider_transaction_id: str,
        amount: float,
        reason: str = "",
    ) -> PaymentCallbackResult:
        return PaymentCallbackResult(
            success=True,
            transaction_id=provider_transaction_id,
            amount=amount,
            status=PaymentStatus.REFUNDED,
            raw_response={"mock": True, "reason": reason},
            paid_at=datetime.utcnow(),
            provider=self.name,
        )
