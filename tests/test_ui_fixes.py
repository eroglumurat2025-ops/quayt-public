"""UI fix testleri (vessel/tariff/customer-tariff)."""

import pytest
from app.auth import hash_password


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="uxuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "uxuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


# ============================================================
# Sorun 1: Vessel manuel ekleme
# ============================================================


def test_vessels_page_has_new_button(client, login):
    """+ Yeni Gemi butonu var."""
    r = client.get("/vessels")
    assert r.status_code == 200
    assert "newVesselModal" in r.text
    assert "Yeni Gemi" in r.text


def test_vessels_page_has_ais_info(client, login):
    """Sayfa bilgi notu var (aktif takip kapsami)."""
    r = client.get("/vessels")
    # /vessels artik sadece aktif subscription'i olan gemileri gosteriyor;
    # AIS_PROVIDER env var notu kaldirildi, yerine takip kapsami aciklamasi kondu.
    assert "aktif takipte" in r.text
    assert "demir alan" in r.text


def test_vessel_create_via_api(client, login):
    """Yeni gemi POST /api/vessels/ ile eklenir."""
    r = client.post("/api/vessels/", json={
        "imo": 9876543,
        "name": "MV TEST UI",
        "ship_type": 70,
        "flag": "TR",
        "teu": 5000,
        "length_m": 280.5,
    })
    assert r.status_code == 201
    d = r.json()
    assert d["imo"] == 9876543
    assert d["name"] == "MV TEST UI"


# ============================================================
# Sorun 2: Customer tarife — hizmet seçim
# ============================================================


def test_customer_detail_has_service_search(client, login, db):
    """Customer detail sayfasında arama input + buildServiceList var."""
    from app.models import Customer, ServiceCategory, Service
    cat = ServiceCategory(kod="UTC", ad="UI Test Cat", sira=1, aktif=True)
    db.add(cat); db.flush()
    db.add(Service(
        hizmet_kodu="ut_test1", hizmet_adi="UI Test Hizmet 1",
        category_id=cat.id, olcum_birimi="adet", kapsam="ship",
        formul_tipi="duz", aktif=True,
    ))
    c = Customer(unvan="UI Test Musteri", aktif=True)
    db.add(c); db.flush()

    r = client.get(f"/customers/{c.id}")
    assert r.status_code == 200
    assert "newTariffSearch" in r.text  # Arama input
    assert "buildServiceList" in r.text  # JS function
    assert "UI Test Cat" in r.text  # Kategori adı görünüyor


def test_customer_detail_services_grouped_by_category(client, login, db):
    """services_data context'inde kategori bilgisi var."""
    from app.models import Customer, ServiceCategory, Service
    cat = ServiceCategory(kod="GRP", ad="Group Test", sira=1, aktif=True)
    db.add(cat); db.flush()
    db.add(Service(
        hizmet_kodu="grp_test", hizmet_adi="Group Test Service",
        category_id=cat.id, olcum_birimi="adet", kapsam="ship",
        formul_tipi="duz", aktif=True,
    ))
    c = Customer(unvan="Group Test Musteri", aktif=True)
    db.add(c); db.flush()

    r = client.get(f"/customers/{c.id}")
    assert r.status_code == 200
    # tojson|safe ile services_data render edilir
    assert "kategori_kod" in r.text
    assert "kategori_ad" in r.text


# ============================================================
# Sorun 3: /tariff redirect
# ============================================================


def test_tariff_redirects_to_services(client, login):
    """Legacy /tariff -> /services redirect."""
    r = client.get("/tariff", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/services"


def test_sidebar_has_no_tariff_link(client, login):
    """Sidebar'da artık /tariff linki yok."""
    r = client.get("/dashboard")
    assert r.status_code == 200
    # data-key="/tariff" sidebar'da olmamalı (data-fav da olmamalı)
    assert 'data-key="/tariff"' not in r.text
