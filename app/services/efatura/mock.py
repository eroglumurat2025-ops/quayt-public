"""
Mock e-Fatura Provider — Faz 14a

Development/staging icin: gercek GIB API'si cagrilmadan akisi simule eder.
Test ortaminda + kucuk pilot deploylar icin yeterli.

Akis:
  send(...) -> her zaman success, fake UUID doner
  check_status(uuid) -> fixed status (default KABUL — gercek akista bu degisken)
  cancel(uuid) -> success
"""

import uuid as uuid_lib
from datetime import datetime
from typing import Optional

from app.services.efatura.base import (
    EFaturaProvider, EFaturaResult, EFaturaStatus, EFaturaTip,
)


class MockProvider(EFaturaProvider):
    """Mock — gercek API cagri yok, ama akis tam.

    Davranis (env'le ayarlanabilir):
      - QUAYT_EFATURA_MOCK_MODE=success (default) -> KABUL doner
      - QUAYT_EFATURA_MOCK_MODE=fail -> RED doner
      - QUAYT_EFATURA_MOCK_MODE=pending -> GONDERILDI (status pending)
    """
    name = "mock"
    environment = "test"

    def __init__(self, mode: str = "success"):
        self.mode = mode  # success | fail | pending

    def _gen_uuid(self) -> str:
        """Sahte GIB UUID — formatda gercek gibi (8-4-4-4-12 hex)."""
        return str(uuid_lib.uuid4()).upper()

    def send(
        self,
        ubl_xml: str,
        fatura_tip: EFaturaTip,
        fatura_no: str,
        alici_vkn_tckn: str,
        alici_unvan: str,
        toplam_tl: float,
    ) -> EFaturaResult:
        """Mock send — env'e gore success/fail."""
        if not ubl_xml or len(ubl_xml) < 100:
            return EFaturaResult(
                success=False,
                fatura_no=fatura_no,
                status=EFaturaStatus.GONDERIM_HATA,
                error_code="INVALID_XML",
                error_message="UBL XML cok kisa veya bos",
                provider=self.name,
            )

        if not alici_vkn_tckn or len(alici_vkn_tckn) not in (10, 11):
            return EFaturaResult(
                success=False,
                fatura_no=fatura_no,
                status=EFaturaStatus.GONDERIM_HATA,
                error_code="INVALID_TCKN_VKN",
                error_message=f"VKN/TCKN gecersiz: {alici_vkn_tckn}",
                provider=self.name,
            )

        if self.mode == "fail":
            return EFaturaResult(
                success=False,
                fatura_no=fatura_no,
                status=EFaturaStatus.RED,
                error_code="MOCK_FAIL",
                error_message="Mock provider 'fail' modunda",
                provider=self.name,
                sent_at=datetime.utcnow(),
            )

        gib_uuid = self._gen_uuid()
        status = (
            EFaturaStatus.GONDERILDI if self.mode == "pending"
            else EFaturaStatus.KABUL
        )
        return EFaturaResult(
            success=True,
            gib_uuid=gib_uuid,
            fatura_no=fatura_no,
            status=status,
            raw_response={
                "mock": True,
                "mode": self.mode,
                "fatura_tip": fatura_tip.value,
                "alici_vkn": alici_vkn_tckn,
                "alici_unvan": alici_unvan,
                "toplam_tl": toplam_tl,
            },
            sent_at=datetime.utcnow(),
            provider=self.name,
        )

    def check_status(self, gib_uuid: str) -> EFaturaResult:
        if not gib_uuid:
            return EFaturaResult(
                success=False,
                error_code="NO_UUID",
                error_message="GIB UUID gerekli",
                provider=self.name,
            )
        return EFaturaResult(
            success=True,
            gib_uuid=gib_uuid,
            status=EFaturaStatus.KABUL,
            raw_response={"mock": True, "checked": True},
            provider=self.name,
        )

    def cancel(self, gib_uuid: str, reason: str) -> EFaturaResult:
        if not gib_uuid:
            return EFaturaResult(
                success=False,
                error_code="NO_UUID",
                error_message="GIB UUID gerekli",
                provider=self.name,
            )
        return EFaturaResult(
            success=True,
            gib_uuid=gib_uuid,
            status=EFaturaStatus.IPTAL,
            raw_response={"mock": True, "cancelled": True, "reason": reason},
            sent_at=datetime.utcnow(),
            provider=self.name,
        )

    def is_alici_e_fatura_mukellefi(self, vkn_tckn: str) -> bool:
        """Mock — '0' ile baslayan VKN'lerde False, digerlerinde True farzet."""
        if not vkn_tckn:
            return False
        # 11 hane TCKN -> bireysel -> e-arsiv
        if len(vkn_tckn) == 11:
            return False
        # 10 hane VKN -> sirket -> mock olarak True
        return True
