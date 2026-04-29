"""
Quayt - Rate Limiting (SlowAPI)

Brute-force ve abuse korumasi:
  - Login: 5/dakika (per IP)
  - Sign-up: 3/dakika (per IP)
  - Demo request: 5/saat (per IP)
  - AI Co-Pilot: 30/dakika (per kullanici)
  - Default: 200/dakika (per IP) — genel guvenlik

Mevcut In-memory storage (tek worker yeterli).
Production'da Redis: storage_uri="redis://localhost:6379"
"""

import os
from slowapi import Limiter
from slowapi.util import get_remote_address


# Rate limit storage — Redis varsa kullan, yoksa in-memory
RATE_LIMIT_STORAGE = os.getenv("RATE_LIMIT_STORAGE", "memory://").strip()

# Test ortaminda rate limit'i devre disi birak (testler hizli sira ile login yapiyor)
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() == "true"


class _NoOpLimiter:
    """Test/dev ortami icin: tum decorator'lari no-op olarak gecirir."""
    def limit(self, *args, **kwargs):
        def decorator(fn):
            return fn
        return decorator

    def reset(self):
        pass


if RATE_LIMIT_ENABLED:
    # Genel limit + key function (IP bazli)
    limiter = Limiter(
        key_func=get_remote_address,
        default_limits=["200/minute"],  # Genel default
        storage_uri=RATE_LIMIT_STORAGE,
        headers_enabled=True,  # Response header'da kalan limit'i goster
    )
else:
    limiter = _NoOpLimiter()


def get_user_or_ip_key(request):
    """Login olunca kullanici_adi'i, login degilken IP'yi key olarak kullan."""
    if hasattr(request.state, "user_id") and request.state.user_id:
        return f"user:{request.state.user_id}"
    return f"ip:{get_remote_address(request)}"
