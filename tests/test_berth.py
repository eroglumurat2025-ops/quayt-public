"""
Faz 2B.3 Berth (Rihtim) testleri.

Coverage:
    - Berth CRUD + duplicate kod
    - Allocation create + cakisma kontrolu
    - Allocation update (zaman degisikligi cakisma kontrolu, sira degisimi)
    - Allocation cancel + delete (sadece planli/iptal)
    - Timeline endpoint (range + servis filter)
"""

from datetime import datetime, timedelta
import pytest

from app.auth import hash_password


@pytest.fixture
def make_user(db):
    from app.models import User
    def _make(kullanici_adi="testuser", parola="test1234", rol="admin"):
        u = User(
            tenant_id=1, kullanici_adi=kullanici_adi,
            parola_hash=hash_password(parola), rol=rol, aktif=True,
        )
        db.add(u); db.flush()
        return u
    return _make


@pytest.fixture
def login(client, make_user):
    def _login(rol="admin"):
        make_user(kullanici_adi="testadmin", parola="test1234", rol=rol)
        r = client.post("/api/auth/login", json={
            "kullanici_adi": "testadmin", "parola": "test1234",
        })
        assert r.status_code == 200
        return r
    return _login


def _payload(berth_id, *, hours_offset=0, dur_hours=8, vessel_name="MS TEST", **extra):
    """Helper: bugünden offset saatlik bir atama payload'ı."""
    base = datetime.utcnow().replace(microsecond=0, second=0, minute=0)
    basla = base + timedelta(hours=hours_offset)
    bitis = basla + timedelta(hours=dur_hours)
    return {
        "berth_id": berth_id,
        "vessel_name": vessel_name,
        "basla": basla.isoformat(),
        "bitis": bitis.isoformat(),
        **extra,
    }


# ============================================================
# Berth CRUD
# ============================================================


def test_create_berth_admin(client, login):
    login()
    r = client.post("/api/berth/berths", json={
        "kod": "PIER-T1", "ad": "Test Pier", "max_grt": 50000,
    })
    assert r.status_code == 201
    assert r.json()["kod"] == "PIER-T1"


def test_create_berth_requires_admin(client, login):
    login(rol="operator")
    r = client.post("/api/berth/berths", json={"kod": "X", "ad": "X"})
    assert r.status_code == 403


def test_create_berth_duplicate(client, login):
    login()
    p = {"kod": "PIER-DUP", "ad": "Dup"}
    assert client.post("/api/berth/berths", json=p).status_code == 201
    r = client.post("/api/berth/berths", json=p)
    assert r.status_code == 400


def test_list_berths(client, login):
    login()
    client.post("/api/berth/berths", json={"kod": "P-A", "ad": "A", "sira": 1})
    client.post("/api/berth/berths", json={"kod": "P-B", "ad": "B", "sira": 2})
    r = client.get("/api/berth/berths")
    assert r.status_code == 200
    assert len(r.json()) == 2


# ============================================================
# Allocation
# ============================================================


@pytest.fixture
def berth_setup(client, login):
    login()
    b = client.post("/api/berth/berths", json={"kod": "PIER-X", "ad": "X"}).json()
    return b


def test_alloc_create(client, berth_setup):
    r = client.post("/api/berth/allocations", json=_payload(
        berth_setup["id"], vessel_name="MS ALPHA",
    ))
    assert r.status_code == 201
    assert r.json()["vessel_name"] == "MS ALPHA"
    assert r.json()["berth_kod"] == "PIER-X"


def test_alloc_overlap_rejected(client, berth_setup):
    """Ayni rihtimda ust uste atama 400."""
    bid = berth_setup["id"]
    r1 = client.post("/api/berth/allocations", json=_payload(bid, vessel_name="A"))
    assert r1.status_code == 201
    # Ayni saat araligi
    r2 = client.post("/api/berth/allocations", json=_payload(bid, vessel_name="B"))
    assert r2.status_code == 400
    assert "cakisma" in r2.json()["detail"].lower()


def test_alloc_no_overlap_after_first_ends(client, berth_setup):
    """Iki ardisik atama (hours_offset farkli) cakismaz."""
    bid = berth_setup["id"]
    client.post("/api/berth/allocations", json=_payload(bid, hours_offset=0, dur_hours=4, vessel_name="A"))
    r = client.post("/api/berth/allocations", json=_payload(bid, hours_offset=4, dur_hours=4, vessel_name="B"))
    assert r.status_code == 201


def test_alloc_invalid_time_range(client, berth_setup):
    """bitis <= basla 422 (Pydantic field validator)."""
    base = datetime.utcnow().replace(microsecond=0, second=0, minute=0)
    r = client.post("/api/berth/allocations", json={
        "berth_id": berth_setup["id"],
        "vessel_name": "X",
        "basla": base.isoformat(),
        "bitis": base.isoformat(),
    })
    assert r.status_code == 422


def test_alloc_update_zaman_overlap(client, berth_setup):
    """PATCH ile zamanı baska bir atama uzerine cakistirma 400."""
    bid = berth_setup["id"]
    a1 = client.post("/api/berth/allocations", json=_payload(bid, hours_offset=0, dur_hours=4, vessel_name="A")).json()
    a2 = client.post("/api/berth/allocations", json=_payload(bid, hours_offset=10, dur_hours=4, vessel_name="B")).json()

    # a2'yi a1'in zamanina kaydır → çakışma
    base = datetime.utcnow().replace(microsecond=0, second=0, minute=0)
    r = client.patch(f"/api/berth/allocations/{a2['id']}", json={
        "basla": base.isoformat(),
        "bitis": (base + timedelta(hours=2)).isoformat(),
    })
    assert r.status_code == 400


def test_alloc_cancel(client, berth_setup):
    a = client.post("/api/berth/allocations", json=_payload(berth_setup["id"])).json()
    r = client.post(f"/api/berth/allocations/{a['id']}/cancel", json={
        "sebep": "Gemi gelmedi - test",
    })
    assert r.status_code == 200
    assert r.json()["durum"] == "iptal"


def test_alloc_cancelled_doesnt_block_overlap(client, berth_setup):
    """Iptal edilmis atama cakisma sayilmamali."""
    bid = berth_setup["id"]
    a1 = client.post("/api/berth/allocations", json=_payload(bid, vessel_name="A")).json()
    client.post(f"/api/berth/allocations/{a1['id']}/cancel", json={"sebep": "test"})

    # Aynı saat aralığına yeni atama → 201
    r = client.post("/api/berth/allocations", json=_payload(bid, vessel_name="B"))
    assert r.status_code == 201


def test_alloc_delete_only_planli(client, berth_setup, login):
    """yanasti durumdaki allocation silinememeli."""
    bid = berth_setup["id"]
    a = client.post("/api/berth/allocations", json=_payload(bid, vessel_name="A")).json()
    # Durumu yanasti yap
    client.patch(f"/api/berth/allocations/{a['id']}", json={"durum": "yanasti"})
    r = client.delete(f"/api/berth/allocations/{a['id']}")
    assert r.status_code == 400

    # planli'ye geri al, sil
    client.patch(f"/api/berth/allocations/{a['id']}", json={"durum": "planli"})
    r2 = client.delete(f"/api/berth/allocations/{a['id']}")
    assert r2.status_code == 204


# ============================================================
# Timeline
# ============================================================


def test_timeline_basic(client, berth_setup):
    bid = berth_setup["id"]
    client.post("/api/berth/allocations", json=_payload(bid, vessel_name="MS T1"))

    r = client.get("/api/berth/timeline")
    assert r.status_code == 200
    data = r.json()
    assert "berths" in data
    assert "from" in data and "to" in data
    bx = next(b for b in data["berths"] if b["kod"] == "PIER-X")
    assert len(bx["allocations"]) == 1
    assert bx["allocations"][0]["vessel_name"] == "MS T1"


def test_timeline_servis_filter(client, berth_setup):
    bid = berth_setup["id"]
    client.post("/api/berth/allocations", json=_payload(bid, vessel_name="A", servis_tipi="konteyner"))
    client.post("/api/berth/allocations", json=_payload(bid, hours_offset=12, vessel_name="B", servis_tipi="roro"))

    r = client.get("/api/berth/timeline?servis_tipi=konteyner")
    bx = next(b for b in r.json()["berths"] if b["kod"] == "PIER-X")
    assert len(bx["allocations"]) == 1
    assert bx["allocations"][0]["vessel_name"] == "A"


def test_timeline_excludes_cancelled(client, berth_setup):
    bid = berth_setup["id"]
    a = client.post("/api/berth/allocations", json=_payload(bid, vessel_name="A")).json()
    client.post(f"/api/berth/allocations/{a['id']}/cancel", json={"sebep": "test"})

    r = client.get("/api/berth/timeline")
    bx = next(b for b in r.json()["berths"] if b["kod"] == "PIER-X")
    assert len(bx["allocations"]) == 0
