"""Faz 2F — Entegrasyonlar kompakt smoke testler.

Kapsam:
  - Demo seeder (POST /api/admin/seed-demo)
  - Wipe (POST /api/admin/wipe-demo)
  - Baplie parse + generate
  - Baplie sample + import
  - Customs inquire (mock)
  - Crane command (mock)
  - Status endpoint
  - UI sayfası
"""

import pytest
from app.auth import hash_password


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="intuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "intuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


# ============================================================
# Demo Seeder
# ============================================================


def test_seed_demo_creates_data(client, login):
    r = client.post("/api/admin/seed-demo")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    counts = d["yuklenen"]
    assert counts["customers"] >= 5
    assert counts["containers"] >= 25
    assert counts["calculations"] >= 5
    assert counts["gyt"] >= 4
    assert counts["cfs"] >= 6
    assert counts["page_visits"] >= 50
    assert d["toplam"] >= 100


def test_wipe_demo_removes_data(client, login):
    # Önce yükle
    client.post("/api/admin/seed-demo")
    # Sonra sil
    r = client.post("/api/admin/wipe-demo")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["toplam"] > 0


def test_seed_demo_requires_admin(client, db):
    """Admin olmayan kullanıcı seed yapamaz."""
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="noadmin",
        parola_hash=hash_password("test1234"), rol="operator", aktif=True,
    )
    db.add(u); db.flush()
    client.post("/api/auth/login", json={
        "kullanici_adi": "noadmin", "parola": "test1234",
    })
    r = client.post("/api/admin/seed-demo")
    assert r.status_code == 403


# ============================================================
# Baplie EDI
# ============================================================


def test_baplie_sample_generates(client, login):
    r = client.get("/api/integrations/baplie/sample")
    assert r.status_code == 200
    text = r.text
    assert "UNB+UNOA" in text
    assert "BAPLIE" in text
    assert "MAEU1234567" in text


def test_baplie_parse_sample(client, login):
    sample = client.get("/api/integrations/baplie/sample").text
    # Sample içeriğini parse et
    r = client.post(
        "/api/integrations/baplie/import",
        json={"icerik": sample},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["parse"]["konteyner_sayisi"] == 5
    assert d["olusturulan_konteyner"] >= 1
    # Konteyner numaraları parse edildi
    konts = [c["konteyner_no"] for c in d["parse"]["konteynerler"]]
    assert "MAEU1234567" in konts
    assert "MSCU2345678" in konts


def test_baplie_export_empty(client, login):
    """Yard boş -> minimum Baplie döner."""
    r = client.get("/api/integrations/baplie/export")
    assert r.status_code == 200
    assert "UNB+UNOA" in r.text
    assert "UNZ+1+" in r.text


def test_baplie_parse_invalid(client, login):
    r = client.post(
        "/api/integrations/baplie/import",
        json={"icerik": "invalid garbage data"},
    )
    # Boş parse hatası vermez ama 0 konteyner döner
    assert r.status_code in (200, 400)


# ============================================================
# Customs (mock)
# ============================================================


def test_customs_inquire_mock(client, login):
    r = client.post(
        "/api/integrations/customs/inquire",
        json={"konteyner_no": "MAEU1234567"},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["konteyner_no"] == "MAEU1234567"
    assert d["mock"] is True
    assert d["durum"] in ("beklemede", "tescil_edildi", "cikis_izinli", "red")


def test_customs_deterministic_for_same_kontainer(client, login):
    """Aynı konteyner aynı yanıtı üretir (deterministic mock)."""
    r1 = client.post("/api/integrations/customs/inquire", json={"konteyner_no": "TEST1234567"})
    r2 = client.post("/api/integrations/customs/inquire", json={"konteyner_no": "TEST1234567"})
    assert r1.json()["durum"] == r2.json()["durum"]


# ============================================================
# Crane (mock)
# ============================================================


def test_crane_command_mock(client, login):
    r = client.post(
        "/api/integrations/crane/command",
        json={"vinc_kod": "RTG-3", "komut": "pickup"},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["vinc_kod"] == "RTG-3"
    assert d["komut"] == "pickup"
    assert d["mock"] is True
    assert d["is_no"].startswith("WO")


# ============================================================
# Status & UI
# ============================================================


def test_integrations_status(client, login):
    r = client.get("/api/integrations/status")
    assert r.status_code == 200
    s = r.json()
    assert "baplie" in s and "customs" in s and "crane" in s


def test_integrations_page(client, login):
    r = client.get("/integrations")
    assert r.status_code == 200
    assert "Baplie EDI" in r.text
    assert "BİLGE" in r.text or "GUMSIS" in r.text or "Gümrük" in r.text
