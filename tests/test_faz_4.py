"""Faz 4 — SaaS + Marka kompakt smoke testler.

Kapsam:
  - Public landing/about/demo sayfaları (auth gerektirmez)
  - Demo request lead capture
  - Sign-up: yeni tenant + admin
  - Tenant + lead listesi (admin)
"""

import pytest
from app.auth import hash_password


@pytest.fixture
def admin_login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="saasadmin",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "saasadmin", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


# ============================================================
# Public pages (auth yok)
# ============================================================


def test_landing_public(client):
    """Landing sayfası login olmadan erişilebilir."""
    r = client.get("/landing")
    assert r.status_code == 200
    assert "Quayt" in r.text
    assert "Demo İste" in r.text or "Demo Iste" in r.text


def test_about_public(client):
    r = client.get("/about")
    assert r.status_code == 200
    assert "Quayt" in r.text


def test_demo_page_public(client):
    r = client.get("/demo")
    assert r.status_code == 200
    assert "demo" in r.text.lower()


# ============================================================
# Demo request (public)
# ============================================================


def test_demo_request_creates(client):
    """Login olmadan demo isteği oluşturulabilir."""
    r = client.post("/api/saas/demo-request", json={
        "ad_soyad": "Murat Eroglu",
        "firma": "Test Liman A.Ş.",
        "eposta": "murat@test.com",
        "telefon": "0532 100 00 00",
        "liman": "Mersin",
        "mesaj": "Konteyner operasyonları için demo istiyoruz",
    })
    assert r.status_code == 201
    d = r.json()
    assert d["ok"] is True
    assert d["id"] > 0


def test_demo_request_invalid_email(client):
    r = client.post("/api/saas/demo-request", json={
        "ad_soyad": "Test User",
        "eposta": "not-an-email",
    })
    assert r.status_code == 422


def test_demo_request_minimal(client):
    """Sadece zorunlu alanlarla."""
    r = client.post("/api/saas/demo-request", json={
        "ad_soyad": "Mini Test",
        "eposta": "mini@test.com",
    })
    assert r.status_code == 201


# ============================================================
# Sign-up (public)
# ============================================================


def test_signup_creates_tenant_and_admin(client, db):
    r = client.post("/api/saas/sign-up", json={
        "tenant_ad": "Demo Liman A.Ş.",
        "slug": "demo-liman-test",
        "admin_kullanici_adi": "demouser1",
        "admin_eposta": "demo1@test.com",
        "admin_parola": "verysecurepw1",
        "admin_ad_soyad": "Demo Admin",
    })
    assert r.status_code == 201
    d = r.json()
    assert d["ok"] is True
    assert d["tenant_slug"] == "demo-liman-test"
    assert d["admin_kullanici_adi"] == "demouser1"
    assert "trial_bitis" in d


def test_signup_duplicate_slug(client):
    """Aynı slug iki kez kullanılamaz."""
    payload = {
        "tenant_ad": "Test 1", "slug": "duplicate-test",
        "admin_kullanici_adi": "user1a", "admin_eposta": "a@test.com",
        "admin_parola": "verysecurepw1",
    }
    r1 = client.post("/api/saas/sign-up", json=payload)
    assert r1.status_code == 201
    payload["admin_kullanici_adi"] = "user2b"
    payload["admin_eposta"] = "b@test.com"
    r2 = client.post("/api/saas/sign-up", json=payload)
    assert r2.status_code == 409


def test_signup_invalid_slug(client):
    r = client.post("/api/saas/sign-up", json={
        "tenant_ad": "Test", "slug": "INVALID UPPERCASE",
        "admin_kullanici_adi": "u", "admin_eposta": "e@e.com",
        "admin_parola": "x" * 10,
    })
    assert r.status_code == 422


def test_signup_short_password(client):
    r = client.post("/api/saas/sign-up", json={
        "tenant_ad": "Test", "slug": "short-pw-test",
        "admin_kullanici_adi": "shortuser",
        "admin_eposta": "short@test.com",
        "admin_parola": "abc",
    })
    assert r.status_code == 422


# ============================================================
# Admin endpoints
# ============================================================


def test_list_tenants_requires_admin(client):
    """Login yoksa 401."""
    r = client.get("/api/saas/tenants")
    assert r.status_code == 401


def test_list_tenants_admin(client, admin_login):
    r = client.get("/api/saas/tenants")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_list_leads_admin(client, admin_login):
    """Lead capture sonra admin listesinde görünür."""
    client.post("/api/saas/demo-request", json={
        "ad_soyad": "Lead Test", "eposta": "lead@test.com",
    })
    r = client.get("/api/saas/leads")
    assert r.status_code == 200
    leads = r.json()
    assert any(l["eposta"] == "lead@test.com" for l in leads)


def test_update_lead_status(client, admin_login):
    """Admin lead durumunu güncelleyebilir."""
    r = client.post("/api/saas/demo-request", json={
        "ad_soyad": "Status Test", "eposta": "status@test.com",
    })
    lead_id = r.json()["id"]
    r2 = client.put(f"/api/saas/leads/{lead_id}/durum?durum=demo_yapildi")
    assert r2.status_code == 200
    assert r2.json()["durum"] == "demo_yapildi"


def test_update_lead_invalid_status(client, admin_login):
    r = client.post("/api/saas/demo-request", json={
        "ad_soyad": "Bad Status", "eposta": "badstatus@test.com",
    })
    lead_id = r.json()["id"]
    r2 = client.put(f"/api/saas/leads/{lead_id}/durum?durum=invalid_status")
    assert r2.status_code == 400
