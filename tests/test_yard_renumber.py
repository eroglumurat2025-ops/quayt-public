"""Yard renumber + tek tikla ekleme testleri."""

import pytest
from app.auth import hash_password


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="rnumuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "rnumuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


@pytest.fixture
def block_with_gaps(client, login, db):
    """Kolonları [1, 3, 5] olan bir sıra hazırla (boşluklarla)."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(
        kod="RNUM-A", ad="Renumber Test",
        max_sira=2, max_kolon=10, max_yukseklik=1, aktif=True,
    )
    db.add(b); db.flush()
    for kolon in [1, 3, 5]:
        db.add(YardSlot(
            block_id=b.id, sira=1, kolon=kolon, kat=1,
            kod=f"RNUM-A-01-{kolon:02d}-01",
            slot_tipi="genel", aktif=True,
        ))
    db.flush()
    return b


# ============================================================
# Renumber-row
# ============================================================


def test_renumber_row_compacts_columns(client, login, block_with_gaps, db):
    """[1, 3, 5] -> [1, 2, 3]."""
    from app.models import YardSlot
    b = block_with_gaps

    r = client.post(f"/api/yard/blocks/{b.id}/renumber-row?sira=1&kat=1")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["renumbered"] == 2  # kolon 3->2 ve 5->3 (kolon 1 ayni kaldı)
    assert d["toplam_slot"] == 3

    # DB'de kontrol
    slots = db.query(YardSlot).filter(YardSlot.block_id == b.id).order_by(YardSlot.kolon).all()
    assert [s.kolon for s in slots] == [1, 2, 3]
    # Kodlar da güncellendi mi
    for s in slots:
        assert s.kod == f"RNUM-A-01-{s.kolon:02d}-01"


def test_renumber_row_no_gaps_zero_changes(client, login, db):
    """Zaten kompakt sıra renumber'da degisiklik yapmaz."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(kod="RNUM-NG", ad="No Gap", max_sira=1, max_kolon=3, max_yukseklik=1, aktif=True)
    db.add(b); db.flush()
    for k in [1, 2, 3]:
        db.add(YardSlot(block_id=b.id, sira=1, kolon=k, kat=1,
                        kod=f"RNUM-NG-01-{k:02d}-01", aktif=True))
    db.flush()

    r = client.post(f"/api/yard/blocks/{b.id}/renumber-row?sira=1&kat=1")
    assert r.status_code == 200
    assert r.json()["renumbered"] == 0


def test_renumber_row_empty_returns_zero(client, login, db):
    """Slot olmayan sıra için 0 dönsün."""
    from app.models import YardBlock
    b = YardBlock(kod="RNUM-E", ad="Empty", max_sira=1, max_kolon=1, max_yukseklik=1, aktif=True)
    db.add(b); db.flush()

    r = client.post(f"/api/yard/blocks/{b.id}/renumber-row?sira=1&kat=1")
    assert r.status_code == 200
    assert r.json()["renumbered"] == 0
    assert r.json()["toplam_slot"] == 0


def test_renumber_row_block_not_found(client, login):
    r = client.post("/api/yard/blocks/999999/renumber-row?sira=1&kat=1")
    assert r.status_code == 404


# ============================================================
# Renumber-all
# ============================================================


def test_renumber_all_block(client, login, db):
    """Bir blokta birden fazla sıra+kat'i renumber et."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(kod="RNUM-ALL", ad="All Test", max_sira=2, max_kolon=10, max_yukseklik=2, aktif=True)
    db.add(b); db.flush()
    # Sıra 1 kat 1: kolonlar [2, 4]
    for k in [2, 4]:
        db.add(YardSlot(block_id=b.id, sira=1, kolon=k, kat=1, kod=f"X1-{k}", aktif=True))
    # Sıra 2 kat 1: kolonlar [1, 3, 7]
    for k in [1, 3, 7]:
        db.add(YardSlot(block_id=b.id, sira=2, kolon=k, kat=1, kod=f"X2-{k}", aktif=True))
    db.flush()

    r = client.post(f"/api/yard/blocks/{b.id}/renumber-all")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["kombinasyon"] >= 2
    # 2 + 3 = 5 slot, 2'si zaten yerinde değil → en az 4 değişti
    assert d["renumbered"] >= 3

    # Sıra 1: [2,4] → [1,2]
    s1 = db.query(YardSlot).filter(YardSlot.block_id == b.id, YardSlot.sira == 1).order_by(YardSlot.kolon).all()
    assert [s.kolon for s in s1] == [1, 2]
    # Sıra 2: [1,3,7] → [1,2,3]
    s2 = db.query(YardSlot).filter(YardSlot.block_id == b.id, YardSlot.sira == 2).order_by(YardSlot.kolon).all()
    assert [s.kolon for s in s2] == [1, 2, 3]


def test_renumber_preserves_slot_id_and_assignment(client, login, db):
    """Renumber sonrasında slot.id sabit kalmalı; assignment FK bozulmamalı."""
    from app.models import (
        YardBlock, YardSlot, ContainerSlotAssignment,
        Container, Manifesto, BL,
    )
    from app.utils.dt import now_utc

    b = YardBlock(kod="RNUM-ASG", ad="Assignment Test", max_sira=1, max_kolon=10, max_yukseklik=1, aktif=True)
    db.add(b); db.flush()
    s_first = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="AS-1", aktif=True)
    s_second = YardSlot(block_id=b.id, sira=1, kolon=5, kat=1, kod="AS-5", aktif=True)
    db.add_all([s_first, s_second]); db.flush()

    # Konteyner + atama
    m = Manifesto(manifesto_no="ASG-MAN", gemi_adi="X", sefer_no="V", acente="-",
                  dosya_adi="x.xml", dosya_format="xml", dosya_hash="h",
                  parse_status="success", toplam_bl=0, toplam_konteyner=0)
    db.add(m); db.flush()
    bl = BL(manifesto_id=m.id, bl_no="ASG-BL", shipper="-", consignee="-",
            pol="-", pod="-", acente="-")
    db.add(bl); db.flush()
    c = Container(manifesto_id=m.id, bl_id=bl.id, konteyner_no="ASGU1234567",
                  iso_kod="22G1", tip="20", sinif="gp", durum="dolu", rejim="ithal")
    db.add(c); db.flush()
    asg = ContainerSlotAssignment(
        slot_id=s_second.id, container_id=c.id,
        gate_in_tarihi=now_utc(),
        yerlestirme_kullanici="test",
    )
    db.add(asg); db.flush()
    asg_id = asg.id
    s_second_id = s_second.id

    # Renumber
    r = client.post(f"/api/yard/blocks/{b.id}/renumber-row?sira=1&kat=1")
    assert r.status_code == 200

    # Slot ID değişmedi, kolon 5 → 2
    s2_refresh = db.query(YardSlot).filter(YardSlot.id == s_second_id).first()
    assert s2_refresh.kolon == 2

    # Assignment hala bu slota bağlı
    asg_refresh = db.query(ContainerSlotAssignment).filter(ContainerSlotAssignment.id == asg_id).first()
    assert asg_refresh.slot_id == s_second_id


# ============================================================
# UI / template
# ============================================================


def test_yard_page_has_quick_add(client, login):
    """Boş hücrede yeşil + butonu (quickAddSlot) var."""
    r = client.get("/yard")
    assert "quickAddSlot" in r.text
    assert "quick-add" in r.text  # CSS class


def test_yard_page_has_renumber_button(client, login):
    """Sıra etiketi yanında renumber (📐) butonu + JS fn var."""
    r = client.get("/yard")
    assert "renumberRow" in r.text
    assert "renumberAllRows" in r.text
    assert "row-renumber" in r.text  # CSS class
