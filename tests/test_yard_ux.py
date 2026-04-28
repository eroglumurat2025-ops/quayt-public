"""Yard UX — slot silme + irregular sira ortalama testleri."""

import pytest
from app.auth import hash_password


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="yarduxuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "yarduxuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


def test_yard_page_has_row_flex_layout(client, login):
    """Yard sayfasinda row-based flex layout (irregular sira ortalama)."""
    r = client.get("/yard")
    assert r.status_code == 200
    # CSS: slot-row class + justify-content: center
    assert "slot-row" in r.text
    assert "justify-content: center" in r.text


def test_yard_page_has_quick_delete(client, login):
    """Edit mode'da quick-delete butonu icin CSS + JS var."""
    r = client.get("/yard")
    assert "quick-delete" in r.text
    assert "quickDeleteSlot" in r.text


def test_yard_help_explains_centering(client, login):
    """Edit mode help mesaji ortalama davranisini aciklar."""
    r = client.get("/yard")
    assert "ortalan" in r.text.lower()  # "ortalanır" / "ortalama"


def test_slot_delete_endpoint_works(client, login, db):
    """DELETE /api/yard/slots/{id} hala calisiyor."""
    from app.models import YardBlock, YardSlot
    b = YardBlock(
        kod="QDEL-X", ad="Quick Delete Test",
        max_sira=2, max_kolon=2, max_yukseklik=1, aktif=True,
    )
    db.add(b); db.flush()
    s = YardSlot(
        block_id=b.id, sira=1, kolon=1, kat=1,
        kod="QDEL-X-01-01-01", aktif=True,
    )
    db.add(s); db.flush()

    r = client.delete(f"/api/yard/slots/{s.id}")
    assert r.status_code == 204


def test_slot_delete_with_history_rejected(client, login, db):
    """Atama gecmisi olan slot silinemez (mevcut davranis)."""
    from app.models import YardBlock, YardSlot, ContainerSlotAssignment, Container, Manifesto, BL
    from datetime import datetime
    from app.utils.dt import now_utc

    # Slot olustur
    b = YardBlock(kod="HIST-X", ad="History Test", max_sira=1, max_kolon=1, max_yukseklik=1, aktif=True)
    db.add(b); db.flush()
    s = YardSlot(block_id=b.id, sira=1, kolon=1, kat=1, kod="HIST-X-01-01-01", aktif=True)
    db.add(s); db.flush()

    # Konteyner + atama (gate_out var = gecmis)
    m = Manifesto(manifesto_no="HIST-MAN", gemi_adi="X", sefer_no="V1", acente="-",
                  dosya_adi="x.xml", dosya_format="xml", dosya_hash="h", parse_status="success",
                  toplam_bl=0, toplam_konteyner=0)
    db.add(m); db.flush()
    bl = BL(manifesto_id=m.id, bl_no="HIST-BL", shipper="-", consignee="-", pol="-", pod="-", acente="-")
    db.add(bl); db.flush()
    c = Container(manifesto_id=m.id, bl_id=bl.id, konteyner_no="HIST1234567", iso_kod="22G1",
                  tip="20", sinif="gp", durum="bos", rejim="ithal")
    db.add(c); db.flush()
    asg = ContainerSlotAssignment(
        slot_id=s.id, container_id=c.id,
        gate_in_tarihi=now_utc(),
        gate_out_tarihi=now_utc(),  # cikmis = gecmis kayit
        yerlestirme_kullanici="test",
    )
    db.add(asg); db.flush()

    # Silme reddedilmeli
    r = client.delete(f"/api/yard/slots/{s.id}")
    assert r.status_code == 400
