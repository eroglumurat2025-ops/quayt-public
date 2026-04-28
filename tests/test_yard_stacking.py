"""Yard stacking (yer cekimi) kurali testleri.

Konteyner havada kalamaz:
  - Ust kati silinmeden alt kati silmek YASAK
  - Alt katta destek yoksa ust kata atama YASAK
  - Ust katta dolu konteyner varsa alt kati tahliye etmek YASAK
"""

import pytest
from app.auth import hash_password
from app.utils.dt import now_utc


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="stackuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "stackuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


@pytest.fixture
def stacked_block(client, login, db):
    """3-kat blok hazirla: sira 1, kolon 1'de kat 1, 2, 3 slotlari."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(
        kod="STK-A", ad="Stacking Test",
        max_sira=1, max_kolon=2, max_yukseklik=3, aktif=True,
    )
    db.add(b); db.flush()
    slots = []
    for k in [1, 2, 3]:
        s = YardSlot(
            block_id=b.id, sira=1, kolon=1, kat=k,
            kod=f"STK-A-01-01-{k:02d}",
            slot_tipi="genel", aktif=True,
        )
        db.add(s)
        slots.append(s)
    db.flush()
    return b, slots


# ============================================================
# Slot Delete: Ust kat varsa silme YASAK
# ============================================================


def test_delete_lower_slot_with_upper_rejected(client, login, stacked_block):
    """Kat 1'i silmek istenirse, kat 2/3 var = reddet."""
    b, slots = stacked_block
    s1 = slots[0]  # kat 1

    r = client.delete(f"/api/yard/slots/{s1.id}")
    assert r.status_code == 400
    detail = r.json()["detail"].lower()
    assert "stacking" in detail or "havada" in detail
    assert "kat" in detail


def test_delete_top_slot_allowed(client, login, stacked_block):
    """Kat 3 (en ust) silinebilir — ustunde slot yok."""
    b, slots = stacked_block
    s_top = slots[2]  # kat 3

    r = client.delete(f"/api/yard/slots/{s_top.id}")
    assert r.status_code == 204


def test_delete_middle_slot_with_upper_rejected(client, login, stacked_block):
    """Kat 2 silmek istenirse, kat 3 var = reddet."""
    b, slots = stacked_block
    s2 = slots[1]  # kat 2

    r = client.delete(f"/api/yard/slots/{s2.id}")
    assert r.status_code == 400


def test_delete_after_top_removed(client, login, stacked_block):
    """Kat 3 silindikten sonra kat 2 silinebilir."""
    b, slots = stacked_block
    # Once kat 3'u sil
    r1 = client.delete(f"/api/yard/slots/{slots[2].id}")
    assert r1.status_code == 204
    # Simdi kat 2 silinebilir
    r2 = client.delete(f"/api/yard/slots/{slots[1].id}")
    assert r2.status_code == 204


# ============================================================
# Assignment Create: Alt katta destek yoksa YASAK
# ============================================================


@pytest.fixture
def container_factory(db):
    from app.models import Manifesto, BL, Container
    m = Manifesto(manifesto_no="STK-MAN", gemi_adi="X", sefer_no="V", acente="-",
                  dosya_adi="x.xml", dosya_format="xml", dosya_hash="h",
                  parse_status="success", toplam_bl=0, toplam_konteyner=0)
    db.add(m); db.flush()
    bl = BL(manifesto_id=m.id, bl_no="STK-BL", shipper="-", consignee="-",
            pol="-", pod="-", acente="-")
    db.add(bl); db.flush()

    counter = [0]
    def _make():
        counter[0] += 1
        c = Container(
            manifesto_id=m.id, bl_id=bl.id,
            konteyner_no=f"STKU{counter[0]:07d}",
            iso_kod="22G1", tip="20", sinif="gp",
            durum="dolu", rejim="ithal",
        )
        db.add(c); db.flush()
        return c
    return _make


def test_assign_kat2_without_kat1_support_rejected(client, login, db, container_factory):
    """Kat 2'ye atama yapilirken kat 1 yoksa reddet."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(kod="STK-NS", ad="No Support", max_sira=1, max_kolon=1, max_yukseklik=2, aktif=True)
    db.add(b); db.flush()
    # Sadece kat 2 olustur (kat 1 yok!)
    s_top = YardSlot(block_id=b.id, sira=1, kolon=1, kat=2, kod="STK-NS-01-01-02", aktif=True)
    db.add(s_top); db.flush()

    c = container_factory()
    r = client.post("/api/yard/assignments", json={
        "container_id": c.id, "slot_id": s_top.id,
    })
    assert r.status_code == 400
    assert "stacking" in r.json()["detail"].lower() or "havada" in r.json()["detail"].lower()


def test_assign_kat2_with_empty_kat1_rejected(client, login, db, container_factory):
    """Kat 1 var ama bos -> kat 2'ye atama yine reddedilir."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(kod="STK-EM", ad="Empty Lower", max_sira=1, max_kolon=1, max_yukseklik=2, aktif=True)
    db.add(b); db.flush()
    YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="STK-EM-01-01-01", aktif=True)
    s1 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="STK-EM-01-01-01", aktif=True)
    s2 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=2, kod="STK-EM-01-01-02", aktif=True)
    db.add_all([s1, s2]); db.flush()

    c = container_factory()
    r = client.post("/api/yard/assignments", json={
        "container_id": c.id, "slot_id": s2.id,
    })
    assert r.status_code == 400


def test_assign_kat1_zemin_allowed(client, login, db, container_factory):
    """Kat 1 (zemin) atama her zaman OK — destek gerekmez."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(kod="STK-Z", ad="Zemin", max_sira=1, max_kolon=1, max_yukseklik=1, aktif=True)
    db.add(b); db.flush()
    s = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="STK-Z-01-01-01", aktif=True)
    db.add(s); db.flush()

    c = container_factory()
    r = client.post("/api/yard/assignments", json={
        "container_id": c.id, "slot_id": s.id,
    })
    assert r.status_code == 201


def test_assign_kat2_with_kat1_full_allowed(client, login, db, container_factory):
    """Kat 1 dolu -> kat 2'ye atama OK."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(kod="STK-OK", ad="OK Stack", max_sira=1, max_kolon=1, max_yukseklik=2, aktif=True)
    db.add(b); db.flush()
    s1 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="STK-OK-01-01-01", aktif=True)
    s2 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=2, kod="STK-OK-01-01-02", aktif=True)
    db.add_all([s1, s2]); db.flush()

    # Kat 1 doldur
    c1 = container_factory()
    r1 = client.post("/api/yard/assignments", json={"container_id": c1.id, "slot_id": s1.id})
    assert r1.status_code == 201

    # Kat 2'ye atama
    c2 = container_factory()
    r2 = client.post("/api/yard/assignments", json={"container_id": c2.id, "slot_id": s2.id})
    assert r2.status_code == 201


# ============================================================
# Release: Ustunde dolu varsa YASAK
# ============================================================


def test_release_lower_with_upper_full_rejected(client, login, db, container_factory):
    """Kat 1 tahliye edilirken kat 2 dolu = reddet."""
    from app.models import YardBlock, YardSlot, ContainerSlotAssignment
    b = YardBlock(kod="STK-RL", ad="Release Test", max_sira=1, max_kolon=1, max_yukseklik=2, aktif=True)
    db.add(b); db.flush()
    s1 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="STK-RL-01-01-01", aktif=True)
    s2 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=2, kod="STK-RL-01-01-02", aktif=True)
    db.add_all([s1, s2]); db.flush()

    c1 = container_factory()
    c2 = container_factory()
    a1 = ContainerSlotAssignment(slot_id=s1.id, container_id=c1.id, gate_in_tarihi=now_utc(), yerlestirme_kullanici="t")
    a2 = ContainerSlotAssignment(slot_id=s2.id, container_id=c2.id, gate_in_tarihi=now_utc(), yerlestirme_kullanici="t")
    db.add_all([a1, a2]); db.flush()

    # Kat 1'i tahliye et — reddedilmeli
    r = client.post(f"/api/yard/assignments/{a1.id}/release", json={})
    assert r.status_code == 400
    assert "stacking" in r.json()["detail"].lower() or "havada" in r.json()["detail"].lower()


def test_release_top_first_then_lower_allowed(client, login, db, container_factory):
    """Once ust tahliye, sonra alt → OK."""
    from app.models import YardBlock, YardSlot, ContainerSlotAssignment
    b = YardBlock(kod="STK-OK2", ad="OK Release", max_sira=1, max_kolon=1, max_yukseklik=2, aktif=True)
    db.add(b); db.flush()
    s1 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="STK-OK2-01-01-01", aktif=True)
    s2 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=2, kod="STK-OK2-01-01-02", aktif=True)
    db.add_all([s1, s2]); db.flush()

    c1 = container_factory()
    c2 = container_factory()
    a1 = ContainerSlotAssignment(slot_id=s1.id, container_id=c1.id, gate_in_tarihi=now_utc(), yerlestirme_kullanici="t")
    a2 = ContainerSlotAssignment(slot_id=s2.id, container_id=c2.id, gate_in_tarihi=now_utc(), yerlestirme_kullanici="t")
    db.add_all([a1, a2]); db.flush()

    # Ust tahliye
    r1 = client.post(f"/api/yard/assignments/{a2.id}/release", json={})
    assert r1.status_code == 200

    # Alt tahliye - simdi OK
    r2 = client.post(f"/api/yard/assignments/{a1.id}/release", json={})
    assert r2.status_code == 200


# ============================================================
# Renumber kat senkronizasyonu
# ============================================================


def test_renumber_row_syncs_all_kats(client, login, db):
    """
    Renumber kat verilmediğinde sıradaki TÜM katlar senkron renumber.
    Stacking korunur.

    Setup:
      Kat 1: kolonlar [1, 3, 5]
      Kat 2: kolonlar [1, 5]
    Renumber sonrasi:
      Kat 1: [1, 2, 3]
      Kat 2: [1, 3]    (3 -> 1, eskiden 5 olan kolon yeni 3)
    """
    from app.models import YardBlock, YardSlot
    b = YardBlock(kod="STK-RN", ad="Renumber Sync", max_sira=1, max_kolon=10, max_yukseklik=2, aktif=True)
    db.add(b); db.flush()
    # Kat 1: [1, 3, 5]
    s1k1 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="X-1-1", aktif=True)
    s3k1 = YardSlot(block_id=b.id, sira=1, kolon=3, kat=1, kod="X-3-1", aktif=True)
    s5k1 = YardSlot(block_id=b.id, sira=1, kolon=5, kat=1, kod="X-5-1", aktif=True)
    # Kat 2: [1, 5]
    s1k2 = YardSlot(block_id=b.id, sira=1, kolon=1, kat=2, kod="X-1-2", aktif=True)
    s5k2 = YardSlot(block_id=b.id, sira=1, kolon=5, kat=2, kod="X-5-2", aktif=True)
    db.add_all([s1k1, s3k1, s5k1, s1k2, s5k2]); db.flush()

    # Renumber tüm sıra (kat verilmedi)
    r = client.post(f"/api/yard/blocks/{b.id}/renumber-row?sira=1")
    assert r.status_code == 200
    d = r.json()
    assert d["tum_katlar"] is True

    # Kat 1: [1, 3, 5] -> [1, 2, 3]
    k1 = db.query(YardSlot).filter(YardSlot.block_id == b.id, YardSlot.kat == 1).order_by(YardSlot.kolon).all()
    assert [s.kolon for s in k1] == [1, 2, 3]

    # Kat 2: [1, 5] -> [1, 3] (orjinal kolon 5, yeni harita ile 3 oldu)
    k2 = db.query(YardSlot).filter(YardSlot.block_id == b.id, YardSlot.kat == 2).order_by(YardSlot.kolon).all()
    assert [s.kolon for s in k2] == [1, 3]
