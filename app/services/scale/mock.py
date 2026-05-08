"""
Quayt — Mock Scale Provider (development / staging)
"""
import random
from datetime import datetime, timezone
from typing import Optional

from app.services.scale.base import ScaleProvider, ScaleReading


class MockScaleProvider(ScaleProvider):
    """Mock kantar — webhook'tan gelen veriyi olduğu gibi parse eder.

    Test/dev icin: rastgele agirliklarla simulasyon yapabilir.
    """

    @property
    def name(self) -> str:
        return "mock"

    def parse_webhook(self, payload: dict, headers: dict) -> ScaleReading:
        """Generic JSON: {plaka, brut, dara, net, kantar_kod, operator}"""
        return ScaleReading(
            plaka=payload.get("plaka") or payload.get("plate"),
            konteyner_no=payload.get("konteyner_no") or payload.get("container_no"),
            brut_kg=float(payload.get("brut", 0) or payload.get("brut_kg", 0)),
            dara_kg=float(payload.get("dara", 0) or payload.get("dara_kg", 0)),
            net_kg=float(payload.get("net", 0) or payload.get("net_kg", 0)),
            tarih=_parse_dt(payload.get("tarih")),
            kantar_kod=payload.get("kantar_kod"),
            operator=payload.get("operator"),
            raw_data=payload,
        )

    def verify_signature(self, payload: dict, headers: dict) -> bool:
        # Mock'ta dogrulama yok — production'da override
        return True

    def simulate_reading(
        self,
        plaka: Optional[str] = None,
        konteyner_no: Optional[str] = None,
    ) -> ScaleReading:
        """Test icin rastgele tartim uret."""
        brut = round(random.uniform(20000, 35000), 0)
        dara = round(random.uniform(6000, 9000), 0)
        return ScaleReading(
            plaka=plaka or f"34TEST{random.randint(100, 999)}",
            konteyner_no=konteyner_no,
            brut_kg=brut,
            dara_kg=dara,
            net_kg=brut - dara,
            tarih=datetime.now(timezone.utc),
            kantar_kod="MOCK-K1",
            operator="mock_op",
        )


def _parse_dt(s) -> datetime:
    if isinstance(s, datetime):
        return s
    if isinstance(s, str):
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            pass
    return datetime.now(timezone.utc)
