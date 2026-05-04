"""Faz 2C kompakt smoke testler."""

from datetime import datetime, timedelta
import pytest

from app.auth import hash_password


@pytest.fixture
def make_user(db):
    from app.models import User
    def _make(rol="admin"):
        u = User(
            tenant_id=1, kullanici_adi="testadmin",
            parola_hash=hash_password("test1234"), rol=rol, aktif=True,
        )
        db.add(u); db.flush()
        return u
    return _make


@pytest.fixture
def login(client, make_user):
    def _login(rol="admin"):
        make_user(rol=rol)
        client.post("/api/auth/login", json={
            "kullanici_adi": "testadmin", "parola": "test1234",
        })
    return _login


# ============================================================
# 2C.1 GYT (Arrival Request)
# ============================================================


def test_arrival_create_and_workflow(client, login):
    login()
    r = client.post("/api/arrival/requests", json={
        "servis_tipi": "konteyner", "gemi_adi": "MS TEST",
        "imo": 9999999, "acente": "TEST AS",
    })
    assert r.status_code == 201
    arr = r.json()
    assert arr["talep_no"].startswith("GYT-")
    assert arr["durum"] == "acik"

    # Onayla
    r2 = client.post(f"/api/arrival/requests/{arr['id']}/approve", json={})
    assert r2.status_code == 200
    assert r2.json()["durum"] == "onaylandi"

    # Operasyona al
    r3 = client.post(f"/api/arrival/requests/{arr['id']}/start-operation")
    assert r3.status_code == 200
    assert r3.json()["durum"] == "operasyonda"

    # Tamamla
    r4 = client.post(f"/api/arrival/requests/{arr['id']}/complete")
    assert r4.status_code == 200
    assert r4.json()["durum"] == "tamamlandi"


def test_arrival_approve_with_berth_creates_allocation(client, login):
    """GYT onaylanırken berth_id verilirse otomatik BerthAllocation oluşmalı."""
    login()
    berth = client.post("/api/berth/berths", json={
        "kod": "PIER-G", "ad": "GYT Test", "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1,
    }).json()

    arr = client.post("/api/arrival/requests", json={
        "servis_tipi": "konteyner", "gemi_adi": "MS BERTH",
        "eta": datetime.utcnow().isoformat(),
        "etd": (datetime.utcnow() + timedelta(hours=8)).isoformat(),
    }).json()

    r = client.post(f"/api/arrival/requests/{arr['id']}/approve", json={
        "berth_id": berth["id"],
    })
    assert r.status_code == 200
    assert r.json()["berth_kod"] == "PIER-G"


def test_arrival_cancel(client, login):
    login()
    arr = client.post("/api/arrival/requests", json={
        "servis_tipi": "roro", "gemi_adi": "X",
    }).json()
    r = client.post(f"/api/arrival/requests/{arr['id']}/cancel", json={
        "sebep": "Gemi gelmedi - test",
    })
    assert r.status_code == 200
    assert r.json()["durum"] == "iptal"


# ============================================================
# 2C.2 CFS
# ============================================================


def test_cfs_workflow(client, login):
    login()
    r = client.post("/api/cfs/requests", json={
        "tip": "stuffing", "konteyner_no": "CFSU0000001",
        "toplam_agirlik_kg": 18000, "paket_sayisi": 200,
    })
    assert r.status_code == 201
    cfs = r.json()
    assert cfs["talep_no"].startswith("CFS-")

    # approve -> start -> complete
    assert client.post(f"/api/cfs/requests/{cfs['id']}/approve").status_code == 200
    assert client.post(f"/api/cfs/requests/{cfs['id']}/start").status_code == 200
    r = client.post(f"/api/cfs/requests/{cfs['id']}/complete")
    assert r.status_code == 200
    assert r.json()["durum"] == "tamamlandi"


# ============================================================
# 2C.3 Liquid
# ============================================================


def test_liquid_tank_create_and_op(client, login):
    login()
    tank = client.post("/api/liquid/tanks", json={
        "kod": "T1", "ad": "Tank 1", "akiskan_tipi": "petrol_urunleri",
        "kapasite_m3": 10000,
    })
    assert tank.status_code == 201
    tank_data = tank.json()
    assert tank_data["doluluk_pct"] == 0

    # Tahliye operasyonu (gemi -> tank)
    op = client.post("/api/liquid/operations", json={
        "yon": "tahliye", "tank_id": tank_data["id"],
        "gemi_adi": "MV LIQUID", "akiskan_tipi": "petrol_urunleri",
        "plan_miktar_m3": 5000,
    })
    assert op.status_code == 201
    op_data = op.json()
    assert op_data["operasyon_no"].startswith("SVI-")

    # Başlat
    assert client.post(f"/api/liquid/operations/{op_data['id']}/start").status_code == 200

    # Tamamla — tank dolar
    r = client.post(f"/api/liquid/operations/{op_data['id']}/complete", json={
        "gerceklesen_m3": 4800,
    })
    assert r.status_code == 200

    # Tank stoku güncellendi
    tanks = client.get("/api/liquid/tanks").json()
    t = next(t for t in tanks if t["kod"] == "T1")
    assert t["mevcut_m3"] == 4800


# ============================================================
# 2C.4 Service Requests
# ============================================================


def test_service_request_workflow(client, login):
    login()
    r = client.post("/api/service-requests/", json={
        "kategori": "ekipman", "baslik": "RTG-3 ariza tespit",
        "oncelik": "yuksek",
    })
    assert r.status_code == 201
    sr = r.json()
    assert sr["durum"] == "yeni"

    # Ata
    client.post(f"/api/service-requests/{sr['id']}/assign", json={
        "atanan_kullanici": "tekniker1",
    })
    # Başlat
    client.post(f"/api/service-requests/{sr['id']}/start")
    # Çöz
    r = client.post(f"/api/service-requests/{sr['id']}/resolve", json={
        "yanit": "Hidrolik kacagı tamir edildi",
    })
    assert r.status_code == 200
    assert r.json()["durum"] == "tamamlandi"


# ============================================================
# 2C.5 Tally
# ============================================================


def test_tally_record(client, login):
    login()
    r = client.post("/api/tally/", json={
        "nokta": "kapi", "konteyner_no": "TALU1234567",
        "sayim_adet": 1, "durum_tespit": "saglam",
    })
    assert r.status_code == 201
    assert r.json()["puantor"] == "testadmin"


def test_tally_filter_by_durum(client, login):
    login()
    client.post("/api/tally/", json={"nokta": "yard", "durum_tespit": "saglam"})
    client.post("/api/tally/", json={"nokta": "yard", "durum_tespit": "hasarli"})
    client.post("/api/tally/", json={"nokta": "kapi", "durum_tespit": "saglam"})

    r = client.get("/api/tally/?durum_tespit=hasarli")
    assert len(r.json()) == 1


# ============================================================
# Sprint 16 — Kapsamli tespit (hasar/muhur/VGM/DG/foto/belge/detay)
# ============================================================


def test_tally_kapi_kapsamli_tespit(client, login):
    """Kapi noktasi: hasar + muhur + foto + belge + detay JSON."""
    login()
    r = client.post("/api/tally/", json={
        "nokta": "kapi",
        "konteyner_no": "MSCU1234567",
        "hasar_var": True,
        "muhur_durumu": "kirik",
        "foto_urls": ["https://cdn/fotoa.jpg", "https://cdn/fotob.jpg"],
        "belge_urls": ["https://cdn/eir.pdf"],
        "detay": {
            "hasar_yerleri": ["sag", "ust"],
            "hasar_tipleri": ["ezik"],
            "muhur_no_musteri": "MSC-12345",
            "muhur_no_liman": "ALP-99",
        },
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["hasar_var"] is True
    assert body["muhur_durumu"] == "kirik"
    assert body["foto_urls"] == ["https://cdn/fotoa.jpg", "https://cdn/fotob.jpg"]
    assert body["belge_urls"] == ["https://cdn/eir.pdf"]
    assert body["detay"]["hasar_yerleri"] == ["sag", "ust"]
    assert body["detay"]["muhur_no_musteri"] == "MSC-12345"


def test_tally_gemi_vgm_dg(client, login):
    """Gemi noktasi: brut + VGM + DG."""
    login()
    r = client.post("/api/tally/", json={
        "nokta": "gemi",
        "konteyner_no": "ZIMU2222222",
        "brut_kg": 24500.5,
        "vgm_onayli": True,
        "dg_var": True,
        "detay": {"imo_class": "3", "un_no": "UN1203", "etiket_saglam": True},
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["brut_kg"] == 24500.5
    assert body["vgm_onayli"] is True
    assert body["dg_var"] is True
    assert body["detay"]["imo_class"] == "3"


def test_tally_filter_by_hasar_muhur_dg(client, login):
    """Yeni filtreler: hasar_var, muhur_durumu, dg_var."""
    login()
    client.post("/api/tally/", json={"nokta": "kapi", "hasar_var": True, "muhur_durumu": "kirik"})
    client.post("/api/tally/", json={"nokta": "kapi", "hasar_var": False, "muhur_durumu": "saglam"})
    client.post("/api/tally/", json={"nokta": "gemi", "dg_var": True})

    r = client.get("/api/tally/?hasar_var=true")
    assert len(r.json()) == 1

    r = client.get("/api/tally/?muhur_durumu=saglam")
    assert len(r.json()) == 1

    r = client.get("/api/tally/?dg_var=true")
    assert len(r.json()) == 1


def test_tally_yard_reefer(client, login):
    """Yard noktasi: reefer durumu + sicaklik detay."""
    login()
    r = client.post("/api/tally/", json={
        "nokta": "yard",
        "konteyner_no": "MAEU3333333",
        "reefer_durumu": "calisiyor",
        "detay": {"set_temp": -18.0, "real_temp": -17.5},
    })
    assert r.status_code == 201
    body = r.json()
    assert body["reefer_durumu"] == "calisiyor"
    assert body["detay"]["set_temp"] == -18.0


def test_tally_muhur_durumu_pattern_validation(client, login):
    """muhur_durumu sadece saglam/kirik/kayip/degisik kabul eder."""
    login()
    r = client.post("/api/tally/", json={
        "nokta": "kapi", "muhur_durumu": "gecersiz",
    })
    assert r.status_code == 422
