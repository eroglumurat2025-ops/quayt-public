"""
Payment Provider Factory — Faz 14b

env-based provider secimi.

Env:
  QUAYT_PAYMENT_PROVIDER=mock|iyzico|paytr|garanti|ziraat (default: mock)
  QUAYT_PAYMENT_MOCK_MODE=success|fail|cancelled
  QUAYT_BASE_URL=https://tos.quayt.io  (callback URL'i ureteceği base)
  IYZICO_API_KEY=...
  IYZICO_SECRET_KEY=...
  IYZICO_BASE_URL=https://api.iyzipay.com (production) / https://sandbox-api.iyzipay.com
  PAYTR_MERCHANT_ID=...
  PAYTR_MERCHANT_KEY=...
  PAYTR_MERCHANT_SALT=...
"""

import os
from functools import lru_cache

from app.services.payment.base import PaymentProvider
from app.services.payment.mock import MockProvider


def _get_provider_uncached() -> PaymentProvider:
    name = os.getenv("QUAYT_PAYMENT_PROVIDER", "mock").strip().lower()
    base_url = os.getenv("QUAYT_BASE_URL", "http://localhost:8000").strip()

    if name == "mock":
        mode = os.getenv("QUAYT_PAYMENT_MOCK_MODE", "success").strip().lower()
        return MockProvider(mode=mode, base_url=base_url)

    if name == "iyzico":
        try:
            from app.services.payment.iyzico import IyzicoProvider
            return IyzicoProvider(
                api_key=os.getenv("IYZICO_API_KEY", ""),
                secret_key=os.getenv("IYZICO_SECRET_KEY", ""),
                base_url=os.getenv("IYZICO_BASE_URL", "https://sandbox-api.iyzipay.com"),
                callback_base=base_url,
            )
        except ImportError:
            return MockProvider(base_url=base_url)

    if name == "paytr":
        try:
            from app.services.payment.paytr import PayTRProvider
            return PayTRProvider(
                merchant_id=os.getenv("PAYTR_MERCHANT_ID", ""),
                merchant_key=os.getenv("PAYTR_MERCHANT_KEY", ""),
                merchant_salt=os.getenv("PAYTR_MERCHANT_SALT", ""),
                callback_base=base_url,
            )
        except ImportError:
            return MockProvider(base_url=base_url)

    # Fallback
    return MockProvider(base_url=base_url)


@lru_cache(maxsize=1)
def get_provider() -> PaymentProvider:
    return _get_provider_uncached()


def reset_provider_cache():
    get_provider.cache_clear()
