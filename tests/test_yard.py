"""
Faz 2B.1 Yard yonetim testleri.

Coverage:
    1) Block CRUD + permission (admin only)
    2) Bulk slot grid + idempotent
    3) Assignment akisi (gate-in / gate-out)
    4) Cifte atama korumalari (slot dolu, container baska slotta)
    5) Block summary + occupancy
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
    """Minimal container record for assignment tests."""
    from app.models import Container, Manifesto, BL
    def _make(konteyner_no="TESTU1234567", tip="40", sinif="gp", durum="dolu"):
        # Need a manifesto + BL for FK
        ts = int(datetime.utcnow().timestamp() * 1_000_000) % 1_000_000
        m = Manifesto(
            manifesto_no=f"M-{ts:06d}",
            gemi_adi="MS TEST",
            acente="TEST AS",
            dosya_adi=f"test-{ts}.xml",
            dosya_hash=f"hash-{ts}",
            dosya_format="xml",
            parse_status="success",
        )
        db.add(m)
        db.flush()
        bl = BL(
            manifesto_id=m.id,
            bl_no=f"BL-{m.id}",
            shipper="TEST SHIPPER",
            consignee="TEST CONS",
            pol="TR ALG",
            pod="DE HAM",
        )
        db.add(bl)
        db.flush()
        c = Container(
            manifesto_id=m.id,
            bl_id=bl.id,
            konteyner_no=konteyner_no,
            tip=tip, sinif=sinif, durum=durum,
        )
        db.add(c)
        db.flush()
        return c
    return _make


# ============================================================
# Block tests
# ============================================================


def test_create_block_admin(client, login):
    login()
    r = client.post("/api/yard/blocks", json={
        "kod": "A1", "ad": "Test", "tip": "genel",
        "max_sira": 3, "max_kolon": 2, "max_yukseklik": 2,
    })
    assert r.status_code == 201
    body = r.json()
    assert body["kod"] == "A1"
    assert body["kapasite"] == 12  # 3*2*2


def test_create_block_requires_admin(client, login):
    login(rol="operator")
    r = client.post("/api/yard/blocks", json={
        "kod": "A2", "ad": "Test", "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1,
    })
    assert r.status_code == 403


def test_create_block_duplicate_kod(client, login):
    login()
    payload = {"kod": "A3", "ad": "Test", "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1}
    assert client.post("/api/yard/blocks", json=payload).status_code == 201
    r2 = client.post("/api/yard/blocks", json=payload)
    assert r2.status_code == 400
    assert "zaten var" in r2.json()["detail"].lower()


def test_list_blocks_includes_occupancy(client, login):
    login()
    client.post("/api/yard/blocks", json={
        "kod": "B1", "ad": "B1", "max_sira": 2, "max_kolon": 2, "max_yukseklik": 1,
    })
    r = client.get("/api/yard/blocks")
    assert r.status_code == 200
    blocks = r.json()
    assert any(b["kod"] == "B1" for b in blocks)
    b1 = next(b for b in blocks if b["kod"] == "B1")
    assert b1["kapasite"] == 4
    assert b1["slot_sayisi"] == 0  # bulk yapilmadi yet
    assert b1["dolu_slot"] == 0


# ============================================================
# Slot bulk tests
# ============================================================


def test_bulk_slot_creates_grid(client, login):
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "C1", "ad": "C1", "max_sira": 4, "max_kolon": 3, "max_yukseklik": 2,
    }).json()
    r = client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    assert r.status_code == 201
    assert r.json()["added"] == 24
    assert r.json()["total_slots"] == 24


def test_bulk_slot_idempotent(client, login):
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "C2", "ad": "C2", "max_sira": 2, "max_kolon": 2, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    r2 = client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    assert r2.status_code == 201
    assert r2.json()["added"] == 0
    assert r2.json()["total_slots"] == 4


def test_list_block_slots(client, login):
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "C3", "ad": "C3", "max_sira": 2, "max_kolon": 2, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    r = client.get(f"/api/yard/blocks/{blk['id']}/slots")
    slots = r.json()
    assert len(slots) == 4
    # Slot kod format
    assert slots[0]["kod"] == "C3-01-01-01"
    # All empty initially
    assert all(not s["dolu"] for s in slots)


# ============================================================
# Assignment tests
# ============================================================


@pytest.fixture
def yard_setup(client, login, make_container):
    """Helper: admin login + 1 block with 4 slots + 2 containers."""
    login()
    blk = client.post("/api/yard/blocks", json={
        "kod": "Y1", "ad": "Yard 1", "max_sira": 2, "max_kolon": 2, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    slots = client.get(f"/api/yard/blocks/{blk['id']}/slots").json()
    c1 = make_container(konteyner_no="ABCD1234567")
    c2 = make_container(konteyner_no="EFGH7654321")
    return {"block": blk, "slots": slots, "c1": c1.id, "c2": c2.id}


def test_assignment_create_and_release(client, yard_setup):
    s = yard_setup
    r = client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][0]["id"],
    })
    assert r.status_code == 201
    a = r.json()
    assert a["aktif"] is True
    assert a["container_no"] == "ABCD1234567"
    assert a["slot_kod"] == s["slots"][0]["kod"]

    # Release
    r2 = client.post(f"/api/yard/assignments/{a['id']}/release", json={})
    assert r2.status_code == 200
    assert r2.json()["aktif"] is False


def test_assignment_double_slot_rejected(client, yard_setup):
    s = yard_setup
    r1 = client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][0]["id"],
    })
    assert r1.status_code == 201
    # Second container to same slot
    r2 = client.post("/api/yard/assignments", json={
        "container_id": s["c2"], "slot_id": s["slots"][0]["id"],
    })
    assert r2.status_code == 400
    assert "dolu" in r2.json()["detail"].lower()


def test_assignment_double_container_rejected(client, yard_setup):
    s = yard_setup
    client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][0]["id"],
    })
    # Same container, different slot
    r2 = client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][1]["id"],
    })
    assert r2.status_code == 400
    assert "yerlesik" in r2.json()["detail"].lower()


def test_assignment_release_then_reassign(client, yard_setup):
    s = yard_setup
    r1 = client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][0]["id"],
    })
    a1 = r1.json()
    client.post(f"/api/yard/assignments/{a1['id']}/release", json={})
    # Now slot 0 should accept another container
    r3 = client.post("/api/yard/assignments", json={
        "container_id": s["c2"], "slot_id": s["slots"][0]["id"],
    })
    assert r3.status_code == 201


def test_assignment_double_release_rejected(client, yard_setup):
    s = yard_setup
    a = client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][0]["id"],
    }).json()
    client.post(f"/api/yard/assignments/{a['id']}/release", json={})
    r2 = client.post(f"/api/yard/assignments/{a['id']}/release", json={})
    assert r2.status_code == 400
    assert "zaten tahliye" in r2.json()["detail"].lower()


def test_block_summary_reflects_occupancy(client, yard_setup):
    s = yard_setup
    client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][0]["id"],
    })
    summary = client.get(f"/api/yard/blocks/{s['block']['id']}").json()
    assert summary["dolu_slot"] == 1
    assert summary["bos_slot"] == 3
    assert summary["doluluk_pct"] == 25.0


def test_only_full_filter(client, yard_setup):
    s = yard_setup
    client.post("/api/yard/assignments", json={
        "container_id": s["c1"], "slot_id": s["slots"][0]["id"],
    })
    full = client.get(f"/api/yard/blocks/{s['block']['id']}/slots?only_full=true").json()
    assert len(full) == 1
    assert full[0]["dolu"] is True
    assert full[0]["container_no"] == "ABCD1234567"

    empty = client.get(f"/api/yard/blocks/{s['block']['id']}/slots?only_empty=true").json()
    assert len(empty) == 3
