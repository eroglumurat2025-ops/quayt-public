"""Improvement sprint testler.

Kapsam:
  - now_utc helper
  - Pagination helper
  - Security headers
  - init_db idempotent
"""

from datetime import datetime
import pytest

from app.utils.dt import now_utc
from app.utils.pagination import PageParams, paginate


def test_now_utc_returns_naive():
    """now_utc naive datetime dondurur (eski utcnow ile uyumlu)."""
    n = now_utc()
    assert isinstance(n, datetime)
    assert n.tzinfo is None  # naive


def test_now_utc_close_to_real_time():
    """now_utc gercekten su anki UTC zamanini dondurur."""
    from datetime import timezone
    n = now_utc()
    real = datetime.now(timezone.utc).replace(tzinfo=None)
    diff = abs((real - n).total_seconds())
    assert diff < 1


def test_pagination_offset_limit():
    p = PageParams.__new__(PageParams)
    p.page = 3
    p.page_size = 25
    assert p.offset == 50
    assert p.limit == 25


def test_pagination_first_page():
    p = PageParams.__new__(PageParams)
    p.page = 1
    p.page_size = 50
    assert p.offset == 0
    assert p.limit == 50


def test_paginate_with_query(client, db):
    """SQLAlchemy query ile pagination."""
    from app.models import Customer
    from app.auth import hash_password
    from app.models import User

    # Önce login
    u = User(
        tenant_id=1, kullanici_adi="pageuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    client.post("/api/auth/login", json={"kullanici_adi": "pageuser", "parola": "test1234"})

    # 12 müşteri oluştur
    for i in range(12):
        db.add(Customer(unvan=f"Pagination Test {i}", aktif=True))
    db.flush()

    q = db.query(Customer)
    p = PageParams.__new__(PageParams)
    p.page = 1
    p.page_size = 5
    result = paginate(q, p)
    assert len(result["items"]) == 5
    assert result["meta"]["total"] >= 12
    assert result["meta"]["page"] == 1
    assert result["meta"]["page_size"] == 5
    assert result["meta"]["has_next"] is True


def test_security_headers_present(client):
    """X-Frame-Options, X-Content-Type-Options vs gelir."""
    r = client.get("/landing")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert "Referrer-Policy" in r.headers


def test_security_headers_on_api(client):
    """API endpoint'lerinde de headers var."""
    r = client.get("/health")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"


def test_init_db_idempotent():
    """init_db iki kez cagrildigi zaman patlamamali."""
    from app.database import init_db
    # Test session zaten init_db cagirdi (conftest setup_database).
    # Tekrar cagri bir hata vermemeli (advisory lock + IF NOT EXISTS).
    # NOTE: Test DB SQLite ise advisory lock skip edilir, dogrudan create_all calisir.
    init_db()  # Should not raise
    init_db()
