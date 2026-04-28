"""Operasyonel sprint — email + 6 yeni rapor + BI testleri."""

import pytest
from app.auth import hash_password


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="opsuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "opsuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


# ============================================================
# Email Notifications
# ============================================================


def test_email_status(client, login):
    r = client.get("/api/notifications/email-status")
    assert r.status_code == 200
    s = r.json()
    assert s["provider"] == "mock"  # default mock
    assert s["ready"] is True


def test_test_email_endpoint(client, login):
    r = client.post("/api/notifications/test-email", json={
        "alici": "test@quayt.io",
        "sablon": "tenant_signup",
    })
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["durum"] == "mock"
    assert d["log_id"] > 0


def test_test_email_invalid_template(client, login):
    r = client.post("/api/notifications/test-email", json={
        "alici": "x@y.com", "sablon": "nonexistent",
    })
    assert r.status_code == 400


def test_email_logs_listed(client, login):
    """Demo request gönderince email log'a yazar."""
    client.post("/api/saas/demo-request", json={
        "ad_soyad": "Email Test", "eposta": "emailtest@example.com",
        "firma": "Test AS",
    })
    r = client.get("/api/notifications/email-logs")
    assert r.status_code == 200
    logs = r.json()
    assert any(l["sablon"] == "demo_request_received" for l in logs)


def test_signup_triggers_welcome_email(client, db):
    """Yeni tenant sign-up'ta tenant_signup e-postası tetiklenir."""
    r = client.post("/api/saas/sign-up", json={
        "tenant_ad": "Welcome Test", "slug": "welcome-test-1",
        "admin_kullanici_adi": "welcomeu",
        "admin_eposta": "welcome@test.com",
        "admin_parola": "verysecurepw1",
    })
    assert r.status_code == 201

    # Admin login + check email logs
    from app.models import User
    admin = User(
        tenant_id=1, kullanici_adi="checkadmin",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(admin); db.flush()
    client.post("/api/auth/login", json={"kullanici_adi": "checkadmin", "parola": "test1234"})

    logs = client.get("/api/notifications/email-logs").json()
    assert any(
        l["sablon"] == "tenant_signup" and l["alici"] == "welcome@test.com"
        for l in logs
    )


# ============================================================
# 6 yeni rapor
# ============================================================


def test_demuraj_report(client, login):
    r = client.get("/api/reports/demuraj/run?esik_gun=7")
    assert r.status_code == 200
    d = r.json()
    assert d["title"].startswith("Demuraj")
    assert "rows" in d


def test_ekipman_kullanim(client, login):
    r = client.get("/api/reports/ekipman-kullanim/run")
    assert r.status_code == 200


def test_top_performers(client, login):
    r = client.get("/api/reports/top-performers/run")
    assert r.status_code == 200


def test_musteri_yaslandirma(client, login):
    r = client.get("/api/reports/musteri-yaslandirma/run")
    assert r.status_code == 200
    d = r.json()
    # Sütunlar: 0_30, 31_60, 61_90, 90_plus
    cols = [c["key"] for c in d["columns"]]
    assert "0_30" in cols and "90_plus" in cols


def test_hizmet_kullanim(client, login):
    r = client.get("/api/reports/hizmet-kullanim/run")
    assert r.status_code == 200


def test_gate_heatmap(client, login):
    r = client.get("/api/reports/gate-heatmap/run")
    assert r.status_code == 200
    d = r.json()
    # 24 saat satır
    assert len(d["rows"]) == 24


def test_reports_list_includes_new(client, login):
    """Yeni 6 rapor listede."""
    r = client.get("/api/reports")
    keys = [x["key"] for x in r.json()]
    for k in ["demuraj", "ekipman-kullanim", "top-performers",
              "musteri-yaslandirma", "hizmet-kullanim", "gate-heatmap"]:
        assert k in keys


# ============================================================
# BI Dashboard endpoints
# ============================================================


def test_bi_revenue_trend(client, login):
    r = client.get("/api/bi/revenue-trend?days=30")
    assert r.status_code == 200
    d = r.json()
    assert len(d["labels"]) == 30
    assert len(d["datasets"]) == 2
    assert "toplam" in d


def test_bi_gate_heatmap(client, login):
    r = client.get("/api/bi/gate-heatmap?days=30")
    assert r.status_code == 200
    d = r.json()
    assert len(d["data"]) == 7  # 7 hafta günü
    assert len(d["data"][0]) == 24  # 24 saat


def test_bi_yard_occupancy(client, login):
    r = client.get("/api/bi/yard-occupancy-trend?days=14")
    assert r.status_code == 200
    d = r.json()
    assert len(d["labels"]) == 14


def test_bi_top_customers(client, login):
    r = client.get("/api/bi/top-customers?limit=10")
    assert r.status_code == 200
    d = r.json()
    assert "labels" in d and "values" in d


def test_bi_calc_status_pie(client, login):
    r = client.get("/api/bi/calc-status-pie")
    assert r.status_code == 200


def test_bi_hourly_activity(client, login):
    r = client.get("/api/bi/hourly-activity?days=7")
    assert r.status_code == 200
    d = r.json()
    assert len(d["labels"]) == 24  # 24 saat


def test_bi_page_loads(client, login):
    r = client.get("/bi")
    assert r.status_code == 200
    assert "chartRevenue" in r.text
    assert "Chart" in r.text
