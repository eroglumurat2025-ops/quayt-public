"""
Quayt — Scale Provider Factory

Env'e gore provider sec:
  SCALE_PROVIDER=mock | webhook | tartim_saha | bilkar
"""
import os
from app.services.scale.base import ScaleProvider
from app.services.scale.mock import MockScaleProvider
from app.services.scale.webhook import WebhookScaleProvider


_provider_cache: dict[str, ScaleProvider] = {}


def get_scale_provider(name: str = None) -> ScaleProvider:
    """Provider instance dondur. Env veya parametre ile.

    Default: env SCALE_PROVIDER, yoksa 'mock'.

    Cache'lenir — singleton.
    """
    if name is None:
        name = os.environ.get("SCALE_PROVIDER", "mock").lower()

    if name in _provider_cache:
        return _provider_cache[name]

    provider: ScaleProvider
    if name == "mock":
        provider = MockScaleProvider()
    elif name == "webhook":
        provider = WebhookScaleProvider()
    else:
        # Bilinmeyen provider — mock'a dus + uyari
        import logging
        logging.getLogger(__name__).warning(
            "Unknown SCALE_PROVIDER='%s', falling back to mock", name
        )
        provider = MockScaleProvider()

    _provider_cache[name] = provider
    return provider


def list_providers() -> list[dict]:
    """Available provider'lari listele (UI dropdown icin)."""
    return [
        {"key": "mock", "name": "Mock (geliştirme/test)"},
        {"key": "webhook", "name": "Generic HTTP Webhook"},
        # Gelecek: {"key": "tartim_saha", "name": "Tartım Saha"},
        # Gelecek: {"key": "bilkar", "name": "Bilkar"},
    ]
