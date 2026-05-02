"""
Quayt — e-Fatura / e-Arsiv Entegrasyonu (Faz 14a)

Turkiye GIB e-Fatura mevzuati uyumlu fatura iletim altyapisi.

Modul yapisi:
  base.py     - EFaturaProvider abstract interface + EFaturaResult / EFaturaStatus
  mock.py     - Mock provider (development/staging — gercek API cagri yok)
  logo.py     - Logo Connect entegrasyon skeleton
  gib.py      - GIB direkt entegrasyon skeleton
  ubl_xml.py  - UBL-TR XML generator (UBL 2.1 + TR uyarlamasi)
  factory.py  - env-based provider secimi

Kullanim:
    from app.services.efatura import get_provider
    provider = get_provider()
    result = provider.send(invoice, ubl_xml)
    # result.success, result.gib_uuid, result.error
"""

from app.services.efatura.base import (
    EFaturaProvider,
    EFaturaResult,
    EFaturaStatus,
    EFaturaSendError,
)
from app.services.efatura.factory import get_provider

__all__ = [
    "EFaturaProvider",
    "EFaturaResult",
    "EFaturaStatus",
    "EFaturaSendError",
    "get_provider",
]
