"""
e-Fatura Provider Interface — Faz 14a

Tum e-Fatura entegrasyon saglayicilari (Logo Connect, Mikro, GIB direkt,
mock) bu sinifi implement eder. Abstract pattern: provider degisikligi
sadece config degisikligidir.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class EFaturaStatus(str, Enum):
    """GIB tarafinda fatura yasam dongusu durumlari."""
    BEKLEMEDE = "beklemede"        # Gonderim hazir
    GONDERIM_HATA = "gonderim_hata"  # Provider'a gonderilemedi (ag/auth)
    GONDERILDI = "gonderildi"       # Provider kabul etti, GIB'e iletildi
    KABUL = "kabul"                 # GIB onayladi (e-fatura)
    RED = "red"                     # GIB reddetti (validation/format)
    IPTAL = "iptal"                 # Fatura iptal edildi
    ITIRAZ = "itiraz"              # Alici itiraz etti


class EFaturaTip(str, Enum):
    """Fatura tipi — alicinin durumuna gore."""
    EFATURA = "efatura"   # B2B, alici GIB mukellefi (KEP)
    EARSIV = "earsiv"     # B2C veya 5K TL ustu B2B (e-mail/portal)


@dataclass
class EFaturaResult:
    """Provider gonderim sonucu."""
    success: bool
    gib_uuid: Optional[str] = None         # GIB tarafindan atanan UUID
    fatura_no: Optional[str] = None        # Quayt local fatura no (echo)
    status: EFaturaStatus = EFaturaStatus.BEKLEMEDE
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    raw_response: Optional[dict] = None    # Provider raw response (audit)
    sent_at: Optional[datetime] = None
    provider: Optional[str] = None         # 'mock', 'logo', 'gib', vs.


class EFaturaSendError(Exception):
    """e-Fatura gonderim hatasi (provider tarafi exception)."""
    def __init__(self, message: str, code: Optional[str] = None, raw: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.raw = raw


class EFaturaProvider(ABC):
    """
    e-Fatura saglayici abstract interface.

    Implementasyon ornekleri:
      - MockProvider: development/staging, gercek API cagri yok
      - LogoConnectProvider: Logo Yazilim e-Fatura entegrasyonu
      - MikroProvider: Mikro Yazilim
      - GibDirectProvider: GIB merkezine direkt SOAP/REST

    Attributes:
        name: 'mock', 'logo', 'gib', 'mikro', vs.
        environment: 'production' | 'staging' | 'test'
    """

    name: str = "abstract"
    environment: str = "test"

    @abstractmethod
    def send(
        self,
        ubl_xml: str,
        fatura_tip: EFaturaTip,
        fatura_no: str,
        alici_vkn_tckn: str,
        alici_unvan: str,
        toplam_tl: float,
    ) -> EFaturaResult:
        """Faturayi GIB'e ilet.

        Args:
            ubl_xml: UBL-TR XML string (uretildiyse)
            fatura_tip: e-fatura mi e-arsiv mi?
            fatura_no: local fatura no
            alici_vkn_tckn: alici VKN (10 hane) veya TCKN (11 hane)
            alici_unvan: alici unvani
            toplam_tl: KDV dahil toplam (mevzuat 5K esigi icin)

        Returns:
            EFaturaResult — success/failure + GIB UUID
        """
        raise NotImplementedError

    @abstractmethod
    def check_status(self, gib_uuid: str) -> EFaturaResult:
        """Daha once gonderilmis fatura durumu sorgula."""
        raise NotImplementedError

    @abstractmethod
    def cancel(self, gib_uuid: str, reason: str) -> EFaturaResult:
        """Fatura iptal (sinirli sure ve durumda mumkun)."""
        raise NotImplementedError

    def is_alici_e_fatura_mukellefi(self, vkn_tckn: str) -> bool:
        """Alici e-fatura mukellefi mi (GIB listesinde)? -> e-fatura
           Degilse -> e-arsiv. Cogu provider bunu kendi sorgular.

        Default: False (e-arsiv assume) — provider override eder.
        """
        return False
