"""Faz 2D — UX Hub kompakt smoke testler.

Kapsam:
  - PageVisit kaydi + most-used + summary
  - Dashboard KPI endpoint
  - Wallboard sayfasi yuklenir
  - Sidebar HTML (base.html) eklenmis mi
"""

import pytest

from app.auth import hash_password


@pytest.fixture
def make_user(db):
    from app.models import User
    def _make(rol="admin", username="dashuser"):
        u = User(
            tenant_id=1, kullanici_adi=username,
            parola_hash=hash_password("test1234"), rol=rol, aktif=True,
        )
        db.add(u); db.flush()
        return u
    return _make


@pytest.fixture
def login(client, make_user):
    def _login(rol="admin", username="dashuser"):
        make_user(rol=rol, username=username)
        r = client.post("/api/auth/login", json={
            "kullanici_adi": username, "parola": "test1234",
        })
        assert r.status_code == 200
    return _login


# ============================================================
# 2D.1 Page Visit (Kullanim sayaci)
# ============================================================


def test_page_visit_log(client, login):
    login()
    r = client.post("/api/usage/visit", json={"path": "/yard"})
    assert r.status_code == 201
    assert r.json()["ok"] is True


def test_page_visit_most_used(client, login):
    login()
    # 3 farkli path'e ziyaretler
    for _ in range(5):
        client.post("/api/usage/visit", json={"path": "/yard"})
    for _ in range(3):
        client.post("/api/usage/visit", json={"path": "/gate"})
    for _ in range(1):
        client.post("/api/usage/visit", json={"path": "/calculations"})

    r = client.get("/api/usage/most-used?limit=5")
    assert r.status_code == 200
    data = r.json()
    assert len(data) >= 3
    # Yard en cok ziyaret edilen olmali
    assert data[0]["path"] == "/yard"
    assert data[0]["sayac"] == 5
    # Gate ikinci
    assert data[1]["path"] == "/gate"


def test_page_visit_unknown_path_normalizes_to_root(client, login):
    """Detay yollari (orn /calculations/123) ana modul olarak normalize edilir."""
    login()
    r = client.post("/api/usage/visit", json={"path": "/calculations/123"})
    assert r.status_code == 201
    # most-used /calculations'i goz onunde bulundurmali
    client.post("/api/usage/visit", json={"path": "/calculations/123"})
    client.post("/api/usage/visit", json={"path": "/calculations"})
    r = client.get("/api/usage/most-used")
    paths = [m["path"] for m in r.json()]
    assert "/calculations" in paths


def test_usage_summary(client, login):
    login()
    client.post("/api/usage/visit", json={"path": "/yard"})
    client.post("/api/usage/visit", json={"path": "/gate"})

    r = client.get("/api/usage/summary?days=7")
    assert r.status_code == 200
    s = r.json()
    assert s["gun"] == 7
    assert s["toplam_ziyaret"] >= 2
    assert s["aktif_kullanici"] >= 1
    assert s["kullanilan_modul"] >= 2


# ============================================================
# 2D.2 Dashboard KPI
# ============================================================


def test_dashboard_kpis(client, login):
    login()
    r = client.get("/api/dashboard/kpis")
    assert r.status_code == 200
    k = r.json()
    # Sema dogrulama
    assert "finans" in k and "yard" in k and "gate" in k
    assert "berth" in k and "operasyon" in k and "sivi" in k
    assert "doluluk_pct" in k["yard"]
    assert "bugun_tahsilat_usd" in k["finans"]


def test_dashboard_timeline(client, login):
    login()
    # En azindan bos array doner
    r = client.get("/api/dashboard/timeline?limit=10")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_dashboard_active_vessels_empty(client, login):
    login()
    r = client.get("/api/dashboard/active-vessels")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ============================================================
# 2D.3 UI sayfalari
# ============================================================


def test_wallboard_page_loads(client, login):
    login()
    r = client.get("/wallboard")
    assert r.status_code == 200
    # Wallboard'da kritik elemanlar HTML'de olmali
    assert "kYardPct" in r.text
    assert "wbVessels" in r.text


def test_dashboard_page_has_widgets(client, login):
    login()
    r = client.get("/dashboard")
    assert r.status_code == 200
    # Yeni widget'lar
    assert "dYardPct" in r.text
    assert "dashTimeline" in r.text
    assert "dashUsage" in r.text


def test_sidebar_in_base(client, login):
    login()
    r = client.get("/dashboard")
    assert r.status_code == 200
    # Sidebar HTML'i base'den geliyor
    assert 'class="sidebar"' in r.text or "id=\"sidebar\"" in r.text
    assert "sb-section" in r.text
    assert "sbFavs" in r.text  # favori bolum
