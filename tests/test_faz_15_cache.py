"""
Faz 15.3 — Cache layer testleri.
"""
import time

import pytest

from app.services.cache import TTLCache, cached, cache, invalidate


@pytest.fixture(autouse=True)
def clean_cache():
    """Her test bagimsiz baslar."""
    cache.clear()
    yield
    cache.clear()


# ============ Temel TTLCache ============


def test_cache_get_set():
    c = TTLCache()
    c.set("k", "v")
    assert c.get("k") == "v"


def test_cache_miss():
    c = TTLCache()
    assert c.get("nope") is None


def test_cache_ttl_expires():
    c = TTLCache(default_ttl=1)
    c.set("k", "v")
    assert c.get("k") == "v"
    time.sleep(1.1)
    assert c.get("k") is None  # expired


def test_cache_custom_ttl():
    c = TTLCache(default_ttl=60)
    c.set("k", "v", ttl=1)  # override
    time.sleep(1.1)
    assert c.get("k") is None


def test_cache_delete():
    c = TTLCache()
    c.set("k", "v")
    assert c.delete("k") is True
    assert c.get("k") is None
    assert c.delete("k") is False  # ikinci silme


def test_cache_delete_prefix():
    c = TTLCache()
    c.set("foo.a", 1)
    c.set("foo.b", 2)
    c.set("bar.c", 3)
    deleted = c.delete_prefix("foo.")
    assert deleted == 2
    assert c.get("foo.a") is None
    assert c.get("foo.b") is None
    assert c.get("bar.c") == 3  # silinmedi


def test_cache_clear():
    c = TTLCache()
    c.set("a", 1)
    c.set("b", 2)
    c.clear()
    assert c.get("a") is None
    assert c.get("b") is None


def test_cache_stats():
    c = TTLCache()
    c.get("miss1")  # miss
    c.set("hit", "v")
    c.get("hit")  # hit
    c.get("hit")  # hit
    stats = c.stats()
    assert stats["size"] == 1
    assert stats["hits"] == 2
    assert stats["misses"] == 1
    assert abs(stats["hit_rate"] - (2 / 3)) < 0.01


def test_cleanup_expired():
    c = TTLCache(default_ttl=1)
    c.set("a", 1)
    c.set("b", 2, ttl=60)
    time.sleep(1.1)
    expired = c.cleanup_expired()
    assert expired == 1
    assert c.get("a") is None
    assert c.get("b") == 2


# ============ @cached decorator ============


def test_cached_decorator_basic():
    call_count = {"n": 0}

    @cached(ttl=10)
    def expensive():
        call_count["n"] += 1
        return "result"

    r1 = expensive()
    r2 = expensive()
    r3 = expensive()
    assert r1 == r2 == r3 == "result"
    assert call_count["n"] == 1  # sadece ilk cagri DB'ye gitti


def test_cached_decorator_with_args():
    call_count = {"n": 0}

    @cached(ttl=10, key_prefix="test.fn")
    def fn(a: int, b: int):
        call_count["n"] += 1
        return a + b

    fn(1, 2)
    fn(1, 2)
    fn(2, 3)  # farkli args -> ayri cache key
    assert call_count["n"] == 2


def test_cached_skips_session_arg():
    """SQLAlchemy Session benzeri arg cache key'e dahil olmamali."""
    class FakeSession:
        def execute(self): pass
        def query(self): pass

    call_count = {"n": 0}

    @cached(ttl=10)
    def get_data(db, key: str):
        call_count["n"] += 1
        return f"data-{key}"

    s1 = FakeSession()
    s2 = FakeSession()
    # ayni key, farkli session — cache hit beklenir
    get_data(s1, "abc")
    get_data(s2, "abc")
    assert call_count["n"] == 1


def test_cached_kwargs():
    call_count = {"n": 0}

    @cached(ttl=10)
    def fn(*, name: str = "x"):
        call_count["n"] += 1
        return name.upper()

    fn(name="alice")
    fn(name="alice")
    fn(name="bob")
    assert call_count["n"] == 2


def test_invalidate_prefix():
    @cached(ttl=60, key_prefix="dashboard.kpis")
    def kpis():
        return {"x": 1}

    @cached(ttl=60, key_prefix="dashboard.timeline")
    def timeline():
        return [1, 2, 3]

    kpis()
    timeline()
    assert cache.stats()["size"] == 2

    deleted = invalidate("dashboard.")
    assert deleted == 2
    assert cache.stats()["size"] == 0
