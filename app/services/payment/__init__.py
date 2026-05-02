"""
Quayt — Sanal POS / Online Odeme (Faz 14b)

3D Secure odeme akisi icin provider abstract layer.

Modul:
  base.py     - PaymentProvider interface + Result/Status
  mock.py     - Mock provider (dev/staging — gercek API cagri yok)
  iyzico.py   - Iyzico Sanal POS skeleton (production)
  paytr.py    - PayTR Sanal POS skeleton
  factory.py  - env-based provider secimi

Kullanim:
    from app.services.payment import get_provider
    provider = get_provider()
    session = provider.initiate(amount=120.0, callback_url="...", reference="TLP-2026-001")
    # session.redirect_url -> kullanici buraya yonlendirilir
"""

from app.services.payment.base import (
    PaymentProvider,
    PaymentInitiateResult,
    PaymentCallbackResult,
    PaymentStatus,
    PaymentError,
)
from app.services.payment.factory import get_provider, reset_provider_cache

__all__ = [
    "PaymentProvider",
    "PaymentInitiateResult",
    "PaymentCallbackResult",
    "PaymentStatus",
    "PaymentError",
    "get_provider",
    "reset_provider_cache",
]
