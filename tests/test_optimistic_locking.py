"""Optimistic locking testleri.

5 kritik modelde version_id_col aktiftir — DB seviyesi concurrent edit
korumasi. Test sadece structural dogrulama yapar (model mapper config).
"""


def test_calculation_has_version_id_col():
    """Calculation modeli version_id_col yapilandirilmis."""
    from app.models import Calculation
    assert hasattr(Calculation, "version")
    assert Calculation.__mapper__.version_id_col is not None
    assert Calculation.__mapper__.version_id_col.name == "version"


def test_invoice_has_version_id_col():
    from app.models import Invoice
    assert hasattr(Invoice, "version")
    assert Invoice.__mapper__.version_id_col is not None


def test_container_has_version_id_col():
    from app.models import Container
    assert hasattr(Container, "version")
    assert Container.__mapper__.version_id_col is not None


def test_berth_allocation_has_version_id_col():
    from app.models import BerthAllocation
    assert hasattr(BerthAllocation, "version")
    assert BerthAllocation.__mapper__.version_id_col is not None


def test_container_slot_assignment_has_version_id_col():
    from app.models import ContainerSlotAssignment
    assert hasattr(ContainerSlotAssignment, "version")
    assert ContainerSlotAssignment.__mapper__.version_id_col is not None


def test_calculation_version_default_is_one(db):
    """Yeni Calculation kaydinin version=1 default."""
    from app.models import Calculation
    c = Calculation(
        ref_no="VER-DEFAULT-001",
        durum="taslak", kdv_pct=18.0, tenant_id=1,
    )
    db.add(c)
    db.flush()
    assert c.version == 1


def test_calculation_version_increments_on_update(db):
    """Update sonrasi version otomatik artar."""
    from app.models import Calculation
    c = Calculation(
        ref_no="VER-INC-TEST",
        durum="taslak", kdv_pct=18.0, tenant_id=1,
    )
    db.add(c)
    db.flush()
    assert c.version == 1

    # Guncelleme
    c.aciklama = "Update 1"
    db.flush()
    db.refresh(c)
    assert c.version == 2

    c.aciklama = "Update 2"
    db.flush()
    db.refresh(c)
    assert c.version == 3
