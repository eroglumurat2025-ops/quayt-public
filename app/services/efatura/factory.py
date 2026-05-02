"""
e-Fatura Provider Factory — Faz 14a

env-based provider secimi.

Env:
  E_FATURA_PROVIDER=mock|logo|mikro|gib  (default: mock)
  E_FATURA_MOCK_MODE=success|fail|pending  (mock icin)
  E_FATURA_ENVIRONMENT=production|staging|test
  LOGO_CONNECT_URL=...
  LOGO_CONNECT_USER=...
  LOGO_CONNECT_PASSWORD=...
  GIB_USER=...
  GIB_PASSWORD=...
"""

import os
from functools import lru_cache

from app.services.efatura.base import EFaturaProvider
from app.services.efatura.mock import MockProvider


def _get_provider_uncached() -> EFaturaProvider:
    """Provider olustur — env'e gore."""
    name = os.getenv("E_FATURA_PROVIDER", "mock").strip().lower()

    if name == "mock":
        mode = os.getenv("E_FATURA_MOCK_MODE", "success").strip().lower()
        return MockProvider(mode=mode)

    if name == "logo":
        # Skeleton — gercek implementasyon icin app/services/efatura/logo.py
        try:
            from app.services.efatura.logo import LogoConnectProvider
            return LogoConnectProvider(
                url=os.getenv("LOGO_CONNECT_URL", ""),
                user=os.getenv("LOGO_CONNECT_USER", ""),
                password=os.getenv("LOGO_CONNECT_PASSWORD", ""),
            )
        except ImportError:
            # Henuz implement edilmedi — mock'a dus
            return MockProvider()

    if name == "gib":
        try:
            from app.services.efatura.gib import GibDirectProvider
            return GibDirectProvider(
                user=os.getenv("GIB_USER", ""),
                password=os.getenv("GIB_PASSWORD", ""),
            )
        except ImportError:
            return MockProvider()

    if name == "mikro":
        try:
            from app.services.efatura.mikro import MikroProvider
            return MikroProvider(
                api_key=os.getenv("MIKRO_API_KEY", ""),
            )
        except ImportError:
            return MockProvider()

    # Bilinmeyen provider — mock'a dus
    return MockProvider()


@lru_cache(maxsize=1)
def get_provider() -> EFaturaProvider:
    """Provider singleton (env degisirse process restart gerek)."""
    return _get_provider_uncached()


def reset_provider_cache():
    """Test/dev icin: env degisirse cache sifirla."""
    get_provider.cache_clear()
