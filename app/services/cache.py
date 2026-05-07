"""
Quayt — In-process Cache Layer (Faz 15.3)

Hot path'ler icin TTL-based cache. Wallboard, dashboard, AIS gibi sik
sorgulanan endpoint'lerin DB yukunu azaltir.

Mevcut: in-process (thread-safe TTLCache) — tek-worker ortamda calisir.
Gelecek: Redis backend (env CACHE_BACKEND=redis) — multi-worker scale icin.

Kullanim:

    from app.services.cache import cache, cached

    # Decorator:
    @cached(ttl=30, key_prefix="dashboard.kpis")
    def get_kpis(db: Session) -> dict:
        ...  # ag^ir hesaplama

    # Manuel:
    cache.set("aktif_seferler", result, ttl=60)
    cached_val = cache.get("aktif_seferler")

NOT: Cache invalidation — DB yazisi yapan endpoint'ler ilgili key'i silmeli:
    cache.delete_prefix("dashboard.")
veya specific:
    cache.delete("dashboard.kpis")
"""

import time
import threading
from functools import wraps
from typing import Any, Callable, Optional


class TTLCache:
    """Thread-safe in-process TTL cache.

    Tek-worker ortamda Redis yerine kullanilir. Multi-worker scale icin
    bu sinifi RedisCache ile degistirmek yeterli (ayni interface).
    """

    def __init__(self, default_ttl: int = 30):
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = threading.RLock()
        self.default_ttl = default_ttl
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                return None
            expire_at, value = entry
            if time.monotonic() > expire_at:
                # Expired
                del self._store[key]
                self.misses += 1
                return None
            self.hits += 1
            return value

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        with self._lock:
            t = ttl if ttl is not None else self.default_ttl
            self._store[key] = (time.monotonic() + t, value)

    def delete(self, key: str) -> bool:
        with self._lock:
            return self._store.pop(key, None) is not None

    def delete_prefix(self, prefix: str) -> int:
        """prefix ile baslayan tum key'leri sil. Cache invalidation icin."""
        with self._lock:
            keys = [k for k in self._store.keys() if k.startswith(prefix)]
            for k in keys:
                del self._store[k]
            return len(keys)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0

    def cleanup_expired(self) -> int:
        """Suresi dolan kayitlari sil. Periyodik cagirilabilir."""
        with self._lock:
            now = time.monotonic()
            expired = [k for k, (e, _) in self._store.items() if now > e]
            for k in expired:
                del self._store[k]
            return len(expired)

    def stats(self) -> dict:
        with self._lock:
            total = self.hits + self.misses
            return {
                "backend": "in-process",
                "size": len(self._store),
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate": round(self.hits / total, 3) if total > 0 else 0.0,
                "default_ttl_seconds": self.default_ttl,
            }


# Global singleton
cache = TTLCache(default_ttl=30)


def _build_key(fn_name: str, args: tuple, kwargs: dict, prefix: str = "") -> str:
    """Cache key'i fonksiyon imzasindan olustur. SQLAlchemy Session'i atla."""
    parts = [prefix or fn_name]
    for arg in args:
        # SQLAlchemy Session veya benzeri non-hashable param atla
        if hasattr(arg, "execute") and hasattr(arg, "query"):
            continue
        if hasattr(arg, "__dict__"):  # User obj, vs.
            parts.append(f"<{arg.__class__.__name__}#{getattr(arg, 'id', '?')}>")
        else:
            parts.append(repr(arg))
    for k in sorted(kwargs.keys()):
        v = kwargs[k]
        if hasattr(v, "execute") and hasattr(v, "query"):
            continue
        if hasattr(v, "__dict__"):
            parts.append(f"{k}=<{v.__class__.__name__}#{getattr(v, 'id', '?')}>")
        else:
            parts.append(f"{k}={v!r}")
    return ":".join(parts)


def cached(ttl: int = 30, key_prefix: str = "") -> Callable:
    """Decorator — fonksiyon sonucunu cache'le.

    Args:
        ttl: cache suresi (saniye)
        key_prefix: cache key prefix'i (invalidation icin)

    Ornek:
        @cached(ttl=15, key_prefix="dashboard.kpis")
        def get_kpis(db: Session) -> dict:
            return db.query(...).all()

    NOT: SQLAlchemy Session arg'i otomatik atlanir (cache key'e dahil olmaz).
    Bu sayede ayni request'in farkli session'lari ayni cache'i goruyor.
    """
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            cache_key = _build_key(fn.__name__, args, kwargs, prefix=key_prefix)
            cached_val = cache.get(cache_key)
            if cached_val is not None:
                return cached_val
            result = fn(*args, **kwargs)
            cache.set(cache_key, result, ttl=ttl)
            return result
        # Test/debug icin orijinal fonksiyona erisim
        wrapper._original = fn  # type: ignore[attr-defined]
        wrapper._cache_prefix = key_prefix or fn.__name__  # type: ignore[attr-defined]
        return wrapper
    return decorator


def invalidate(prefix: str) -> int:
    """Verilen prefix ile baslayan tum cache kayitlarini sil.

    Yazma endpoint'leri (POST/PUT/DELETE) bunu cagirmali.

    Ornek:
        @router.post("/calculations")
        def create_calc(...):
            ...
            invalidate("dashboard.")  # KPI'lar guncellensin
    """
    return cache.delete_prefix(prefix)
