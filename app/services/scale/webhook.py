"""
Quayt — Generic HTTP Webhook Scale Provider

Cogu kantar yazilimina taban — tartim sonucu JSON olarak POST edilir.
HMAC-SHA256 imza kontrolu yapar.
"""
import hashlib
import hmac
import os
from datetime import datetime, timezone
from typing import Optional

from app.services.scale.base import ScaleProvider, ScaleReading


class WebhookScaleProvider(ScaleProvider):
    """Generic webhook — cogu Turk kantar yazilimi bu pattern'i destekler.

    Beklenen JSON:
      {
        "plaka": "34ABC123",
        "konteyner_no": "MSCU1234567",  // opsiyonel
        "brut_kg": 18250,
        "dara_kg": 6500,
        "net_kg": 11750,
        "tarih": "2026-05-09T14:23:00Z",
        "kantar_kod": "K-1",
        "operator": "ahmet"
      }

    Imza dogrulama:
      Header: X-Quayt-Signature: sha256=<hex>
      HMAC-SHA256(SCALE_WEBHOOK_SECRET, raw_body)
    """

    @property
    def name(self) -> str:
        return "webhook"

    def parse_webhook(self, payload: dict, headers: dict) -> ScaleReading:
        return ScaleReading(
            plaka=payload.get("plaka") or payload.get("plate"),
            konteyner_no=payload.get("konteyner_no") or payload.get("container_no"),
            brut_kg=float(payload.get("brut_kg", 0) or payload.get("brut", 0)),
            dara_kg=float(payload.get("dara_kg", 0) or payload.get("dara", 0)),
            net_kg=float(payload.get("net_kg", 0) or payload.get("net", 0)),
            tarih=_parse_dt(payload.get("tarih")),
            kantar_kod=payload.get("kantar_kod"),
            operator=payload.get("operator"),
            raw_data=payload,
        )

    def verify_signature(self, payload: dict, headers: dict) -> bool:
        secret = os.environ.get("SCALE_WEBHOOK_SECRET")
        if not secret:
            # Secret kurulmamissa dogrulama yapma (dev mode)
            return True

        sig = headers.get("x-quayt-signature") or headers.get("X-Quayt-Signature")
        if not sig:
            return False

        # 'sha256=...' veya direk hex
        if sig.startswith("sha256="):
            sig = sig[len("sha256="):]

        # raw body — payload dict'inden tekrar olusturuyoruz (idempotent JSON)
        # Production'da middleware raw bytes saklamali
        import json
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)


def _parse_dt(s):
    if isinstance(s, datetime):
        return s
    if isinstance(s, str):
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            pass
    return datetime.now(timezone.utc)
