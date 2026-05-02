"""
Faz 14a — e-Fatura entegrasyonu testleri.

Coverage:
  - services/efatura/mock.py
  - services/efatura/ubl_xml.py
  - services/efatura/factory.py
  - routes/efatura.py
"""

import pytest
import os
from datetime import datetime

from app.services.efatura.mock import MockProvider
from app.services.efatura.base import EFaturaTip, EFaturaStatus
from app.services.efatura.ubl_xml import generate_ubl_xml


# ===== MockProvider =====

def test_mock_send_success():
    p = MockProvider(mode="success")
    result = p.send(
        ubl_xml="<Invoice>" + "x" * 200 + "</Invoice>",
        fatura_tip=EFaturaTip.EFATURA,
        fatura_no="FTR-2026-0001",
        alici_vkn_tckn="1234567890",
        alici_unvan="Test AS",
        toplam_tl=1000.0,
    )
    assert result.success is True
    assert result.gib_uuid is not None
    assert len(result.gib_uuid) >= 32  # UUID format
    assert result.status == EFaturaStatus.KABUL
    assert result.provider == "mock"
    assert result.sent_at is not None


def test_mock_send_fail_mode():
    p = MockProvider(mode="fail")
    result = p.send(
        ubl_xml="<Invoice>" + "x" * 200 + "</Invoice>",
        fatura_tip=EFaturaTip.EFATURA,
        fatura_no="FTR-FAIL",
        alici_vkn_tckn="1234567890",
        alici_unvan="Test",
        toplam_tl=100.0,
    )
    assert result.success is False
    assert result.status == EFaturaStatus.RED
    assert result.error_code == "MOCK_FAIL"


def test_mock_send_pending():
    p = MockProvider(mode="pending")
    result = p.send(
        ubl_xml="<Invoice>" + "x" * 200 + "</Invoice>",
        fatura_tip=EFaturaTip.EFATURA,
        fatura_no="FTR-P",
        alici_vkn_tckn="1234567890",
        alici_unvan="Test",
        toplam_tl=100.0,
    )
    assert result.success is True
    assert result.status == EFaturaStatus.GONDERILDI


def test_mock_send_invalid_xml():
    p = MockProvider()
    result = p.send(
        ubl_xml="",  # bos
        fatura_tip=EFaturaTip.EFATURA,
        fatura_no="FTR-X",
        alici_vkn_tckn="1234567890",
        alici_unvan="Test",
        toplam_tl=100.0,
    )
    assert result.success is False
    assert result.error_code == "INVALID_XML"


def test_mock_send_invalid_vkn():
    p = MockProvider()
    result = p.send(
        ubl_xml="<Invoice>" + "x" * 200 + "</Invoice>",
        fatura_tip=EFaturaTip.EFATURA,
        fatura_no="FTR-X",
        alici_vkn_tckn="123",  # 10/11 hane degil
        alici_unvan="Test",
        toplam_tl=100.0,
    )
    assert result.success is False
    assert result.error_code == "INVALID_TCKN_VKN"


def test_mock_check_status():
    p = MockProvider()
    r = p.check_status("ABC-DEF-123")
    assert r.success is True
    assert r.gib_uuid == "ABC-DEF-123"


def test_mock_check_status_no_uuid():
    p = MockProvider()
    r = p.check_status("")
    assert r.success is False
    assert r.error_code == "NO_UUID"


def test_mock_cancel():
    p = MockProvider()
    r = p.cancel("UUID-123", "Hata")
    assert r.success is True
    assert r.status == EFaturaStatus.IPTAL


def test_mock_cancel_no_uuid():
    p = MockProvider()
    r = p.cancel("", "sebep")
    assert r.success is False


def test_mock_is_alici_e_fatura_mukellefi_vkn():
    p = MockProvider()
    # 10 hane VKN -> True
    assert p.is_alici_e_fatura_mukellefi("1234567890") is True
    # 11 hane TCKN -> False
    assert p.is_alici_e_fatura_mukellefi("12345678901") is False
    # Bos -> False
    assert p.is_alici_e_fatura_mukellefi("") is False


# ===== UBL-TR XML =====

class _FakeInvoice:
    """Test fake — UBL XML generator yalitimli test."""
    fatura_no = "FTR-2026-0001"
    tarih = datetime(2026, 5, 1, 14, 30)
    musteri_unvan = "Acente Test AS"
    musteri_vergi_no = "1234567890"
    musteri_vergi_dairesi = "Tekirdag VD"
    musteri_adres = "Liman Caddesi No:1"
    ara_toplam_usd = 100.0
    kdv_pct = 20.0
    kur_usd_tl = 38.5
    genel_toplam_tl = 4620.0


class _FakeItem:
    def __init__(self, hizmet_kodu, hizmet_adi, miktar, birim_fiyat, aciklama=None):
        self.hizmet_kodu = hizmet_kodu
        self.hizmet_adi = hizmet_adi
        self.miktar = miktar
        self.birim_fiyat = birim_fiyat
        self.miktar_birim = "C62"
        self.aciklama = aciklama


def test_ubl_xml_generates_valid_structure():
    """XML iceriginde UBL elementleri var."""
    inv = _FakeInvoice()
    items = [_FakeItem("STRIPPING-40", "Stripping 40", 1.0, 100.0)]
    xml = generate_ubl_xml(inv, items, customer=None)

    # XML declaration
    assert xml.startswith('<?xml version="1.0"')
    # UBL Invoice root
    assert '<Invoice xmlns=' in xml
    # Fatura no
    assert "FTR-2026-0001" in xml
    # Profile
    assert "TICARIFATURA" in xml or "TEMELFATURA" in xml
    # KDV
    assert "KDV" in xml
    # Alici
    assert "Acente Test AS" in xml
    # VKN
    assert "1234567890" in xml


def test_ubl_xml_e_arsiv_profile():
    """e-Arsiv profili TEMELFATURA olmali."""
    inv = _FakeInvoice()
    items = [_FakeItem("S", "Service", 1.0, 50.0)]
    xml = generate_ubl_xml(inv, items, customer=None, profile="TEMELFATURA")
    assert "TEMELFATURA" in xml


def test_ubl_xml_multiple_items():
    inv = _FakeInvoice()
    items = [
        _FakeItem("STR-40", "Strip 40", 2.0, 100.0),
        _FakeItem("STF-40", "Stuff 40", 1.0, 120.0),
    ]
    xml = generate_ubl_xml(inv, items, customer=None)
    # 2 InvoiceLine
    assert xml.count("<cac:InvoiceLine>") == 2
    # LineCountNumeric
    assert "<cbc:LineCountNumeric>2</cbc:LineCountNumeric>" in xml


def test_ubl_xml_xml_escape():
    """XML special chars escape edilmeli."""
    inv = _FakeInvoice()
    inv.musteri_unvan = "Test & Co <Ltd>"
    items = [_FakeItem("S", "S", 1.0, 10.0)]
    xml = generate_ubl_xml(inv, items, customer=None)
    # Escape edilmis
    assert "&amp;" in xml
    assert "&lt;Ltd&gt;" in xml
    # Raw karakter olmamali
    assert "Test & Co <Ltd>" not in xml


def test_ubl_xml_kdv_calculation():
    """KDV %20 dogru hesaplanmali."""
    inv = _FakeInvoice()
    inv.ara_toplam_usd = 100.0  # 100 USD * 38.5 = 3850 TL ara
    inv.kdv_pct = 20.0
    items = [_FakeItem("S", "S", 1.0, 100.0)]
    xml = generate_ubl_xml(inv, items, customer=None)

    # Ara toplam TL: 3850.00
    assert "3850.00" in xml or "3850.0" in xml
    # KDV TL: 770.00
    assert "770.00" in xml
    # Genel TL: 4620.00
    assert "4620.00" in xml


# ===== Factory =====

def test_factory_default_mock():
    """E_FATURA_PROVIDER yoksa mock doner."""
    from app.services.efatura.factory import _get_provider_uncached
    os.environ.pop("E_FATURA_PROVIDER", None)
    p = _get_provider_uncached()
    assert p.name == "mock"


def test_factory_unknown_provider_falls_to_mock():
    from app.services.efatura.factory import _get_provider_uncached
    os.environ["E_FATURA_PROVIDER"] = "nonexistent_xyz"
    try:
        p = _get_provider_uncached()
        assert p.name == "mock"
    finally:
        os.environ.pop("E_FATURA_PROVIDER", None)


def test_factory_mock_mode_env():
    from app.services.efatura.factory import _get_provider_uncached
    os.environ["E_FATURA_PROVIDER"] = "mock"
    os.environ["E_FATURA_MOCK_MODE"] = "fail"
    try:
        p = _get_provider_uncached()
        assert p.name == "mock"
        # Mode set
        assert p.mode == "fail"
    finally:
        os.environ.pop("E_FATURA_PROVIDER", None)
        os.environ.pop("E_FATURA_MOCK_MODE", None)


# ===== Routes =====

def _make_invoice_with_items(db, make_customer):
    """Helper — Invoice + InvoiceItem ile birlikte."""
    from app.models import Invoice, InvoiceItem, Calculation

    cust = make_customer(
        unvan="Test Acente AS",
        tip="acente",
        vergi_no="1234567890",
        vergi_dairesi="Tekirdag VD",
    )

    # Calculation (kesinlesmis)
    calc = Calculation(
        tenant_id=1,
        ref_no="REF-2026-0001",
        customer_id=cust.id,
        durum="kesinlesmis",
        kdv_pct=20.0, kur_usd_tl=38.5, kur_eur_usd=1.08,
        toplam_usd=100.0, kdv_usd=20.0,
        genel_toplam_usd=120.0, genel_toplam_tl=4620.0,
    )
    db.add(calc); db.flush()

    inv = Invoice(
        tenant_id=1,
        fatura_no="FTR-2026-0001",
        calculation_id=calc.id,
        tarih=datetime.utcnow(),
        musteri_id=cust.id,
        musteri_unvan="Test Acente AS",
        musteri_vergi_no="1234567890",
        musteri_vergi_dairesi="Tekirdag VD",
        musteri_adres="Liman 1",
        kdv_pct=20.0, kur_usd_tl=38.5, kur_eur_usd=1.08,
        ara_toplam_usd=100.0, kdv_usd=20.0,
        genel_toplam_usd=120.0, genel_toplam_tl=4620.0,
        durum="kesinlesmis",
    )
    db.add(inv); db.flush()

    item = InvoiceItem(
        invoice_id=inv.id,
        sira=1,
        hizmet_kodu="STR-40",
        hizmet_adi="Stripping 40",
        miktar=1.0, miktar_birim="adet",
        birim_fiyat=100.0,
        tutar_usd=100.0, tutar_tl=3850.0,
    )
    db.add(item); db.flush()
    return inv


def test_efatura_xml_endpoint(auth_client, db, make_customer):
    inv = _make_invoice_with_items(db, make_customer)
    r = auth_client.get(f"/api/invoices/{inv.id}/efatura/xml")
    assert r.status_code == 200
    body = r.text
    assert body.startswith('<?xml')
    assert "FTR-2026-0001" in body
    assert "1234567890" in body  # VKN


def test_efatura_xml_404(auth_client):
    r = auth_client.get("/api/invoices/99999/efatura/xml")
    assert r.status_code == 404


def test_efatura_gonder_basarili(auth_client, db, make_customer):
    """Mock provider ile basarili gonderim."""
    os.environ["E_FATURA_PROVIDER"] = "mock"
    os.environ["E_FATURA_MOCK_MODE"] = "success"
    from app.services.efatura.factory import reset_provider_cache
    reset_provider_cache()

    try:
        inv = _make_invoice_with_items(db, make_customer)
        r = auth_client.post(
            f"/api/invoices/{inv.id}/efatura/gonder",
            json={"fatura_tip": "auto"},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["success"] is True
        assert data["gib_uuid"] is not None
        assert data["status"] == "kabul"
        assert data["provider"] == "mock"

        # DB guncellendi
        db.refresh(inv)
        assert inv.erp_durum == "fatura_kesildi"
        assert inv.erp_fatura_no == data["gib_uuid"]
    finally:
        os.environ.pop("E_FATURA_PROVIDER", None)
        os.environ.pop("E_FATURA_MOCK_MODE", None)
        reset_provider_cache()


def test_efatura_gonder_taslak_fatura_400(auth_client, db, make_customer):
    """Taslak fatura gonderilemez."""
    inv = _make_invoice_with_items(db, make_customer)
    inv.durum = "taslak"
    db.flush()

    r = auth_client.post(
        f"/api/invoices/{inv.id}/efatura/gonder",
        json={"fatura_tip": "auto"},
    )
    assert r.status_code == 400


def test_efatura_gonder_zaten_kesilmis_400(auth_client, db, make_customer):
    inv = _make_invoice_with_items(db, make_customer)
    inv.erp_durum = "fatura_kesildi"
    inv.erp_fatura_no = "EXISTING-UUID"
    db.flush()

    r = auth_client.post(
        f"/api/invoices/{inv.id}/efatura/gonder",
        json={"fatura_tip": "auto"},
    )
    assert r.status_code == 400


def test_efatura_durum_sorgula(auth_client, db, make_customer):
    inv = _make_invoice_with_items(db, make_customer)
    inv.erp_fatura_no = "TEST-UUID"
    inv.erp_durum = "gonderildi"
    db.flush()

    r = auth_client.get(f"/api/invoices/{inv.id}/efatura/durum")
    assert r.status_code == 200
    data = r.json()
    assert data["gib_uuid"] == "TEST-UUID"


def test_efatura_iptal(auth_client, db, make_customer):
    inv = _make_invoice_with_items(db, make_customer)
    inv.erp_fatura_no = "TEST-UUID"
    inv.erp_durum = "fatura_kesildi"
    db.flush()

    r = auth_client.post(
        f"/api/invoices/{inv.id}/efatura/iptal",
        json={"sebep": "Test iptal"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["success"] is True

    db.refresh(inv)
    assert inv.durum == "iptal"


def test_efatura_webhook_status_update(client, db, make_customer):
    """Webhook public — auth gerekmez. Status update etmeli."""
    inv = _make_invoice_with_items(db, make_customer)
    inv.erp_fatura_no = "WEBHOOK-UUID"
    inv.erp_durum = "gonderildi"
    db.flush()

    r = client.post("/api/efatura/webhook", json={
        "gib_uuid": "WEBHOOK-UUID",
        "fatura_no": inv.fatura_no,
        "status": "kabul",
        "provider": "test",
    })
    assert r.status_code == 200
    data = r.json()
    assert data["matched"] is True

    db.refresh(inv)
    assert inv.erp_durum == "fatura_kesildi"


def test_efatura_webhook_unknown_uuid(client):
    """Bilinmeyen UUID -> 200 + matched=False."""
    r = client.post("/api/efatura/webhook", json={
        "gib_uuid": "UNKNOWN-UUID",
        "status": "kabul",
    })
    assert r.status_code == 200
    assert r.json()["matched"] is False
