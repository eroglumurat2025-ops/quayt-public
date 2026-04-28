"""Faz 2B.6 Event Stream + record_event testleri."""

import pytest

from app.auth import hash_password
from app.events import record_event
from app.models import EventLog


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
        r = client.post("/api/auth/login", json={
            "kullanici_adi": "testadmin", "parola": "test1234",
        })
        assert r.status_code == 200
        return r
    return _login


# ============================================================
# record_event
# ============================================================


def test_record_event_writes_to_db(db):
    ev = record_event(
        db,
        tip="test.unit",
        mesaj="Unit test",
        entity_tipi="test", entity_id=1,
        kullanici="tester", seviye="info",
        detaylar={"foo": "bar"},
    )
    assert ev.id is not None
    saved = db.query(EventLog).filter(EventLog.id == ev.id).first()
    assert saved.mesaj == "Unit test"
    assert saved.detaylar == {"foo": "bar"}
    assert saved.seviye == "info"


def test_record_event_seviye_default(db):
    ev = record_event(db, tip="t.x", mesaj="x")
    assert ev.seviye == "info"


# ============================================================
# /api/events list
# ============================================================


def test_list_events_filtered(client, login, db):
    login()
    record_event(db, tip="yard.assignment_created", mesaj="A1")
    record_event(db, tip="yard.assignment_released", mesaj="A2")
    record_event(db, tip="gate.gate_in", mesaj="G1")
    db.commit()

    r = client.get("/api/events?limit=10")
    assert r.status_code == 200
    assert len(r.json()) >= 3


def test_list_events_wildcard_filter(client, login, db):
    login()
    record_event(db, tip="yard.assignment_created", mesaj="X")
    record_event(db, tip="yard.assignment_released", mesaj="Y")
    record_event(db, tip="gate.gate_in", mesaj="Z")
    db.commit()

    r = client.get("/api/events?tip=yard.*")
    rows = r.json()
    assert all(e["tip"].startswith("yard.") for e in rows)
    assert len(rows) >= 2


def test_list_events_seviye_filter(client, login, db):
    login()
    record_event(db, tip="t.a", mesaj="ok", seviye="success")
    record_event(db, tip="t.b", mesaj="err", seviye="danger")
    db.commit()

    r = client.get("/api/events?seviye=danger")
    rows = r.json()
    assert all(e["seviye"] == "danger" for e in rows)


def test_events_stats(client, login, db):
    login()
    record_event(db, tip="x.y", mesaj="m")
    record_event(db, tip="x.y", mesaj="m2")
    record_event(db, tip="z.w", mesaj="m3")
    db.commit()

    r = client.get("/api/events/stats")
    data = r.json()
    assert "son_24sa" in data
    tip_set = {row["tip"] for row in data["son_24sa"]}
    assert "x.y" in tip_set
    assert "z.w" in tip_set


# ============================================================
# Auto-recording from yard / gate / vezne actions
# ============================================================


def test_yard_assignment_creates_event(client, login, db):
    """Yard slot ataması yapılınca yard.assignment_created event'i kaydedilmeli."""
    from app.models import (
        Manifesto, BL, Container,
    )
    from datetime import datetime as dt

    login()
    # Setup: blok + slot + container
    blk = client.post("/api/yard/blocks", json={
        "kod": "EV1", "ad": "Event Test",
        "max_sira": 1, "max_kolon": 1, "max_yukseklik": 1,
    }).json()
    client.post(f"/api/yard/blocks/{blk['id']}/slots/bulk", json={})
    slots = client.get(f"/api/yard/blocks/{blk['id']}/slots").json()

    ts = int(dt.utcnow().timestamp() * 1_000_000) % 1_000_000
    m = Manifesto(
        manifesto_no=f"E-{ts}", gemi_adi="X", acente="Y",
        dosya_adi=f"e-{ts}.xml", dosya_hash=f"h-{ts}",
        dosya_format="xml", parse_status="success",
    )
    db.add(m); db.flush()
    bl = BL(manifesto_id=m.id, bl_no=f"E-{m.id}", shipper="S", consignee="C", pol="P", pod="D")
    db.add(bl); db.flush()
    c = Container(manifesto_id=m.id, bl_id=bl.id, konteyner_no="EVT0000001", tip="40", durum="dolu", sinif="gp")
    db.add(c); db.flush()

    # Atama yap
    r = client.post("/api/yard/assignments", json={
        "container_id": c.id, "slot_id": slots[0]["id"],
    })
    assert r.status_code == 201

    # Event kaydedildi mi?
    events = db.query(EventLog).filter(EventLog.tip == "yard.assignment_created").all()
    assert len(events) >= 1
    assert "EVT0000001" in events[-1].mesaj
