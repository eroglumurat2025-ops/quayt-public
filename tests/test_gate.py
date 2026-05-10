"""
Faz 2B.2 Gate (Kapi) operasyon testleri.

Coverage:
    - Gate-in / gate-out happy path
    - Cifte gate-in/out validasyonu
    - Slot ile birlikte gate-in (Yard entegrasyonu)
    - auto_release_slot ile gate-out (otomatik tahliye)
    - in-yard endpoint dogru calisma
    - Iptal eventi (admin only)
    - Yetki kontrolu (operator+ vs admin)
"""

from datetime import datetime
import pytest

from app.auth import hash_password


@pytest.fixture
def make_user(db):
    from app.models import User
    def _make(kullanici_adi="testuser", parola="test1234", rol="admin"):
        u = User(
            tenant_id=1,
            kullanici_adi=kullanici_adi,
            parola_hash=hash_password(parola),
            rol=rol,
            aktif=True,
        )
        db.add(u)
        db.flush()
        return u
    return _make


@pytest.fixture
def login(client, make_user):
    def _login(rol="admin", kullanici_adi="testadmin", parola="test1234"):
        make_user(kullanici_adi=kullanici_adi, parola=parola, rol=rol)
        r = client.post("/api/auth/login", json={
            "kullanici_adi": kullanici_adi, "parola": parola,
        })
        assert r.status_code == 200
        return r
    return _login


@pytest.fixture
def make_container(db):
    from app.models import Container, Manifesto, BL
    def _make(
        konteyner_no="GATE1234567",
        tip="40",
        sinif="gp",
        durum="dolu",
        bl_rejim=None,
        container_rejim=None,
    ):
        ts = int(datetime.utcnow().timestamp() * 1_000_000) % 1_000_000
        m = Manifesto(
            manifesto_no=f"GTM-{ts:06d}",
            gemi_adi="MS GATE TEST",
            acente="GATE TEST AS",
            dosya_adi=f"gtest-{ts}.xml",
            dosya_hash=f"ghash-{ts}",
            dosya_format="xml",
            parse_status="success",
        )
        db.add(m); db.flush()
        bl = BL(
            manifesto_id=m.id, bl_no=f"GBL-{m.id}",
            shipper="GATE SHIPPER", consignee="GATE CONS",
            pol="TR ALG", pod="DE HAM",
            rejim=bl_rejim,
        )
        db.add(bl); db.flush()
        c = Container(
            manifesto_id=m.id, bl_id=bl.id,
            konteyner_no=konteyner_no, tip=tip, sinif=sinif, durum=durum,
            rejim=container_rejim,
        )
        db.add(c); db.flush()
        return c
    return _make


# ============================================================
# Basic gate-in / gate-out
# ============================================================


def test_gate_in_basic(client, login, make_container):
    login()
    c = make_container(konteyner_no="GIN0000001")
    r = client.post("/api/gate/events/in", json={
        "container_id": c.id,
        "tir_plaka": "34 ABC 123",
        "surucu_ad": "Test Şoför",
        "nakliye_firmasi": "Test Lojistik AS",
    })
    assert r.status_code == 201
    body = r.json()
    assert body["tip"] == "gate_in"
    assert body["container_no"] == "GIN0000001"
    assert body["tir_plaka"] == "34 ABC 123"
    assert body.get("konteyner_durum") == "dolu"


def test_gate_in_snapshot_rejim_from_bl(client, login, make_container):
    login()
    c = make_container(konteyner_no="SNAP000001", bl_rejim="transit")
    r = client.post("/api/gate/events/in", json={"container_id": c.id})
    assert r.status_code == 201
    body = r.json()
    assert body["konteyner_durum"] == "dolu"
    assert body["rejim"] == "transit"


def test_gate_in_snapshot_container_rejim_overrides_bl(client, login, make_container):
    login()
    c = make_container(
        konteyner_no="SNAP000002",
        bl_rejim="ithal",
        container_rejim="ihrac",
    )
    r = client.post("/api/gate/events/in", json={"container_id": c.id})
    assert r.status_code == 201
    assert r.json()["rejim"] == "ihrac"


def test_gate_in_double_rejected(client, login, make_container):
    """Konteyner zaten icerideyse gate-in 400."""
    login()
    c = make_container(konteyner_no="DBL0000001")
    client.post("/api/gate/events/in", json={"container_id": c.id})
    r = client.post("/api/gate/events/in", json={"container_id": c.id})
    assert r.status_code == 400
    assert "zaten icerde" in r.json()["detail"].lower()


def test_gate_out_without_in_rejected(client, login, make_container):
    """Konteyner icerde degilse gate-out 400."""
    login()
    c = make_container(konteyner_no="OUT0000001")
    r = client.post("/api/gate/events/out", json={"container_id": c.id})
    assert r.status_code == 400
    assert "gate-in yok" in r.json()["detail"].lower()


def test_gate_in_then_out(client, login, make_container):
    login()
    c = make_container(konteyner_no="ROUNDTRIP1")
    in_r = client.post("/api/gate/events/in", json={"container_id": c.id, "tir_plaka": "34 IN 001"})
    assert in_r.status_code == 201
    out_r = client.post("/api/gate/events/out", json={"container_id": c.id, "tir_plaka": "34 OUT 001"})
    assert out_r.status_code == 201
    assert out_r.json()["tip"] == "gate_out"

    # Tekrar gate-in artik mumkun
    r = client.post("/api/gate/events/in", json={"container_id": c.id})
    assert r.status_code == 201


# ============================================================
# Yard entegrasyonu
# ============================================================


def test_gate_in_with_slot(client, login, make_container):
    """Gate-in'de slot_id verilirse otomatik yard yerlesim."""
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "GIY1", "ad": "Gate Yard 1",
        "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    slots = client.get(f"/api/yard/blocks/{blk['id']}/slots").json()

    c = make_container(konteyner_no="YARDLINK001")
    r = client.post("/api/gate/events/in", json={
        "container_id": c.id, "slot_id": slots[0]["id"],
    })
    assert r.status_code == 201
    body = r.json()
    assert body["yard_assignment_id"] is not None
    assert body["yard_slot_kod"] == slots[0]["kod"]

    # Slot dolu olmali
    after = client.get(f"/api/yard/blocks/{blk['id']}/slots").json()
    assert after[0]["dolu"] is True
    assert after[0]["container_no"] == "YARDLINK001"


def test_gate_in_with_full_slot_rejected(client, login, make_container):
    """Slot dolu ise gate-in 400."""
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "GFY1", "ad": "Full Yard",
        "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    slots = client.get(f"/api/yard/blocks/{blk['id']}/slots").json()

    c1 = make_container(konteyner_no="FULL000001")
    c2 = make_container(konteyner_no="FULL000002")
    r1 = client.post("/api/gate/events/in", json={
        "container_id": c1.id, "slot_id": slots[0]["id"],
    })
    assert r1.status_code == 201

    r2 = client.post("/api/gate/events/in", json={
        "container_id": c2.id, "slot_id": slots[0]["id"],
    })
    assert r2.status_code == 400
    assert "dolu" in r2.json()["detail"].lower()


def test_gate_out_auto_release_slot(client, login, make_container):
    """Gate-out auto_release_slot=True ile slot tahliye edilir."""
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "GOR1", "ad": "Out Release",
        "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    slots = client.get(f"/api/yard/blocks/{blk['id']}/slots").json()

    c = make_container(konteyner_no="AUTOREL001")
    client.post("/api/gate/events/in", json={
        "container_id": c.id, "slot_id": slots[0]["id"],
    })
    # Slot dolu
    assert client.get(f"/api/yard/blocks/{blk['id']}/slots").json()[0]["dolu"] is True

    # Gate-out (auto_release default True)
    r = client.post("/api/gate/events/out", json={"container_id": c.id})
    assert r.status_code == 201
    assert r.json()["yard_assignment_id"] is not None  # tahliye edildi

    # Slot bos
    assert client.get(f"/api/yard/blocks/{blk['id']}/slots").json()[0]["dolu"] is False


def test_gate_out_no_release_keeps_slot(client, login, make_container):
    """auto_release_slot=False ile slot dolu kalir (manuel tahliye gerekir)."""
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "GNR1", "ad": "No Release",
        "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    slots = client.get(f"/api/yard/blocks/{blk['id']}/slots").json()

    c = make_container(konteyner_no="NOREL00001")
    client.post("/api/gate/events/in", json={
        "container_id": c.id, "slot_id": slots[0]["id"],
    })

    r = client.post("/api/gate/events/out", json={
        "container_id": c.id, "auto_release_slot": False,
    })
    assert r.status_code == 201

    # Slot hala dolu (manuel tahliye gerekir)
    assert client.get(f"/api/yard/blocks/{blk['id']}/slots").json()[0]["dolu"] is True


# ============================================================
# in-yard listesi
# ============================================================


def test_in_yard_endpoint(client, login, make_container):
    login()
    c1 = make_container(konteyner_no="INYARD0001")
    c2 = make_container(konteyner_no="INYARD0002")
    c3 = make_container(konteyner_no="INYARD0003")

    client.post("/api/gate/events/in", json={"container_id": c1.id, "tir_plaka": "34 A 1"})
    client.post("/api/gate/events/in", json={"container_id": c2.id, "tir_plaka": "34 B 2"})
    client.post("/api/gate/events/in", json={"container_id": c3.id, "tir_plaka": "34 C 3"})
    # c2'yi disari cikar
    client.post("/api/gate/events/out", json={"container_id": c2.id})

    r = client.get("/api/gate/in-yard")
    assert r.status_code == 200
    data = r.json()
    assert data["toplam"] == 2
    nos = [c["container_no"] for c in data["konteynerler"]]
    assert "INYARD0001" in nos
    assert "INYARD0003" in nos
    assert "INYARD0002" not in nos


def test_events_filter_by_plaka(client, login, make_container):
    login()
    c1 = make_container(konteyner_no="PLK0000001")
    c2 = make_container(konteyner_no="PLK0000002")
    client.post("/api/gate/events/in", json={"container_id": c1.id, "tir_plaka": "34 ABC 999"})
    client.post("/api/gate/events/in", json={"container_id": c2.id, "tir_plaka": "06 DEF 111"})

    r = client.get("/api/gate/events?tir_plaka=34 ABC")
    assert r.status_code == 200
    list_ = r.json()
    assert len(list_) == 1
    assert list_[0]["container_no"] == "PLK0000001"


# ============================================================
# Iptal (admin)
# ============================================================


def test_cancel_event_admin(client, login, make_container):
    login()
    c = make_container(konteyner_no="CANCEL0001")
    inev = client.post("/api/gate/events/in", json={"container_id": c.id}).json()

    r = client.post(f"/api/gate/events/{inev['id']}/iptal", json={
        "sebep": "Yanlış kayıt - test",
    })
    assert r.status_code == 200
    assert r.json()["tip"] == "iptal"


def test_cancel_requires_admin(client, make_user, make_container):
    """Operator iptal yapamaz."""
    make_user(kullanici_adi="oper", parola="oper1234", rol="operator")
    client.post("/api/auth/login", json={"kullanici_adi": "oper", "parola": "oper1234"})

    c = make_container(konteyner_no="OPCAN00001")
    inev = client.post("/api/gate/events/in", json={"container_id": c.id}).json()
    r = client.post(f"/api/gate/events/{inev['id']}/iptal", json={"sebep": "test"})
    assert r.status_code == 403
