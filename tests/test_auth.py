"""
Auth sistemi testleri.

Bölümler:
    1) hash_password / verify_password (unit)
    2) create_access_token / decode_token (unit)
    3) Login endpoint (integration: HTTP)
    4) Logout endpoint
    5) /api/auth/me (whoami)
    6) Middleware koruma (integration)
"""

import pytest

from app.auth import (
    hash_password,
    verify_password,
    create_access_token,
    decode_token,
)


# Kullanıcı yaratan helper fixture
@pytest.fixture
def make_user(db):
    """User objesi yaratan factory fixture."""
    from app.models import User

    def _make(
        kullanici_adi: str = "testuser",
        parola: str = "test1234",
        rol: str = "operator",
        aktif: bool = True,
        ad_soyad: str = None,
        eposta: str = None,
        tenant_id: int = 1,
    ):
        u = User(
            tenant_id=tenant_id,
            kullanici_adi=kullanici_adi,
            parola_hash=hash_password(parola),
            rol=rol,
            aktif=aktif,
            ad_soyad=ad_soyad,
            eposta=eposta,
        )
        db.add(u)
        db.flush()
        return u

    return _make


# ===========================================================
# 1) Parola hash/verify (unit)
# ===========================================================

def test_hash_password_returns_bcrypt_format():
    """Hash bcrypt formatında olmalı: $2b$12$..."""
    h = hash_password("test1234")
    assert h.startswith("$2b$") or h.startswith("$2a$") or h.startswith("$2y$")
    assert len(h) >= 50  # bcrypt hash en az 50+ karakter


def test_hash_password_different_each_time():
    """Aynı parola, farklı hash (salt sayesinde)."""
    h1 = hash_password("test1234")
    h2 = hash_password("test1234")
    assert h1 != h2


def test_verify_password_correct():
    """Doğru parola True döner."""
    h = hash_password("supersecret")
    assert verify_password("supersecret", h) is True


def test_verify_password_wrong():
    """Yanlış parola False döner."""
    h = hash_password("supersecret")
    assert verify_password("WRONG", h) is False


def test_verify_password_empty_returns_false():
    """Boş parola False döner (exception fırlatmamalı)."""
    h = hash_password("supersecret")
    assert verify_password("", h) is False
    assert verify_password("supersecret", "") is False


def test_verify_password_invalid_hash():
    """Bozuk hash False döner (exception fırlatmamalı)."""
    assert verify_password("test", "not_a_bcrypt_hash") is False


# ===========================================================
# 2) JWT (unit)
# ===========================================================

def test_create_and_decode_token():
    """Token üretilir, decode edilir, payload doğru."""
    token = create_access_token(user_id=42, tenant_id=1, rol="admin")
    payload = decode_token(token)
    assert payload is not None
    assert payload["user_id"] == 42
    assert payload["tenant_id"] == 1
    assert payload["rol"] == "admin"


def test_decode_invalid_token():
    """Bozuk token None döner."""
    assert decode_token("invalid.token.here") is None
    assert decode_token("") is None
    assert decode_token(None) is None


def test_decode_token_with_remember_me():
    """Remember me ile uzun süreli token."""
    token = create_access_token(user_id=1, tenant_id=1, rol="admin", remember_me=True)
    payload = decode_token(token)
    assert payload["user_id"] == 1


# ===========================================================
# 3) Login endpoint (integration)
# ===========================================================

def test_login_success(client, make_user):
    """Doğru kullanıcı/parola → 200 + cookie."""
    make_user(kullanici_adi="alice", parola="alice123!")

    response = client.post("/api/auth/login", json={
        "kullanici_adi": "alice",
        "parola": "alice123!",
    })
    assert response.status_code == 200
    data = response.json()
    assert data["user"]["kullanici_adi"] == "alice"
    assert "quayt_token" in response.cookies


def test_login_wrong_password(client, make_user):
    """Yanlış parola → 401."""
    make_user(kullanici_adi="bob", parola="bob1234")

    response = client.post("/api/auth/login", json={
        "kullanici_adi": "bob",
        "parola": "WRONG",
    })
    assert response.status_code == 401


def test_login_unknown_user(client):
    """Olmayan kullanıcı → 401 (kullanıcı keşfini önle)."""
    response = client.post("/api/auth/login", json={
        "kullanici_adi": "nobody",
        "parola": "doesntmatter",
    })
    assert response.status_code == 401


def test_login_inactive_user_blocked(client, make_user):
    """Pasif kullanıcı → 403."""
    make_user(kullanici_adi="charlie", parola="ch12345!", aktif=False)

    response = client.post("/api/auth/login", json={
        "kullanici_adi": "charlie",
        "parola": "ch12345!",
    })
    assert response.status_code == 403


def test_login_missing_fields(client):
    """Eksik alan → 422 (validation error)."""
    response = client.post("/api/auth/login", json={"kullanici_adi": "alice"})
    assert response.status_code == 422


# ===========================================================
# 4) Whoami (/api/auth/me)
# ===========================================================

def test_whoami_without_login(client):
    """Login değilken /me → 401."""
    response = client.get("/api/auth/me")
    assert response.status_code == 401


def test_whoami_after_login(client, make_user):
    """Login olduktan sonra /me → user info."""
    make_user(kullanici_adi="diana", parola="diana123!", rol="admin", ad_soyad="Diana D.")

    # Login
    client.post("/api/auth/login", json={
        "kullanici_adi": "diana",
        "parola": "diana123!",
    })

    # Whoami
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    data = response.json()
    assert data["kullanici_adi"] == "diana"
    assert data["rol"] == "admin"
    assert data["ad_soyad"] == "Diana D."


# ===========================================================
# 5) Logout
# ===========================================================

def test_logout_clears_cookie(client, make_user):
    """Logout sonrası cookie silinmeli."""
    make_user(kullanici_adi="eve", parola="eve12345")
    client.post("/api/auth/login", json={
        "kullanici_adi": "eve",
        "parola": "eve12345",
    })

    # Logout
    response = client.post("/api/auth/logout")
    assert response.status_code == 200

    # Logout sonrası whoami → 401
    response = client.get("/api/auth/me")
    assert response.status_code == 401


# ===========================================================
# 6) Middleware (UI redirect, API 401)
# ===========================================================

def test_protected_ui_redirects_when_not_logged_in(client):
    """Login değilken UI sayfası → /login'e yönlendir."""
    response = client.get("/customers", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/login"


def test_protected_api_returns_401_when_not_logged_in(client):
    """Login değilken API → 401 JSON."""
    response = client.get("/api/customers/")
    assert response.status_code == 401


def test_login_page_accessible_without_auth(client):
    """Login sayfası login olmadan açılabilmeli."""
    response = client.get("/login")
    assert response.status_code == 200


def test_static_files_accessible_without_auth(client):
    """Static dosyalar (CSS) login olmadan erişilebilir olmalı."""
    response = client.get("/static/css/style.css")
    # 200 (varsa) veya 404 (yoksa), 401/302 olmamalı
    assert response.status_code != 401
    assert response.status_code != 302
