"""
Faz 2A modulu testleri (cashier, manuel hizmet, fatura/tahakkuk).

Hepsi happy-path + temel validasyon. Detayli is mantigi (KDV/kur dahil
hesaplamalar) test_hesap_motoru.py'da; bu dosya yeni endpoint'lerin
regresyon korumasi icin.

Akıs:
    1) Manuel hizmet: ad-hoc kalem + Service kataloga otomatik kayit
    2) Cashier: lookup, finalize, collect, refund (durum geri donusu)
    3) Cashier: cash-report (kirilim, tahsilat/iade ayrimi)
    4) Tahakkuk (fatura): create, list, pdf, excel, mark-sent
"""

from datetime import datetime
import pytest

from app.auth import hash_password


# ============================================================
# Yardimci fixture'lar
# ============================================================


@pytest.fixture
def make_user(db):
    from app.models import User

    def _make(kullanici_adi="testuser", parola="test1234", rol="admin", **extra):
        u = User(
            tenant_id=1,
            kullanici_adi=kullanici_adi,
            parola_hash=hash_password(parola),
            rol=rol,
            aktif=True,
            **extra,
        )
        db.add(u)
        db.flush()
        return u

    return _make


@pytest.fixture
def login(client, make_user):
    """Cookie'li login yap, client'i giris yapilmis halde dondur."""
    def _login(rol="admin", kullanici_adi="testadmin", parola="test1234"):
        make_user(kullanici_adi=kullanici_adi, parola=parola, rol=rol)
        r = client.post("/api/auth/login", json={
            "kullanici_adi": kullanici_adi,
            "parola": parola,
        })
        assert r.status_code == 200
        return r
    return _login


@pytest.fixture
def make_calc(db, make_customer):
    """Bos bir Calculation yarat (taslak, customer ile)."""
    from app.models import Calculation

    def _make(durum="taslak", customer=None, kdv_pct=20.0, kur_usd_tl=38.5, **extra):
        if customer is None:
            customer = make_customer(unvan="Test Acente AS")
        c = Calculation(
            ref_no=extra.pop("ref_no", f"TST-2026-{int(datetime.utcnow().timestamp() * 1000) % 10000:04d}"),
            customer_id=customer.id,
            durum=durum,
            kdv_pct=kdv_pct,
            kur_usd_tl=kur_usd_tl,
            kur_eur_usd=1.08,
            **extra,
        )
        db.add(c)
        db.flush()
        return c

    return _make


@pytest.fixture
def make_calc_with_items(db, make_calc):
    """Kesinlesmis hesap + 2 kalem ($100 + $50 = $150 ara, %20 KDV = $180 genel)."""
    from app.models import CalculationItem

    def _make(durum="kesinlesmis"):
        c = make_calc(durum="taslak")
        items = [
            CalculationItem(
                calculation_id=c.id, sira=1, kategori="manuel",
                hizmet_kodu="X1", hizmet_adi="Test 1",
                kapsam_tipi="manuel",
                miktar=1, miktar_birim="adet",
                birim_fiyat=100, tutar_usd=100, tutar_tl=3850,
            ),
            CalculationItem(
                calculation_id=c.id, sira=2, kategori="manuel",
                hizmet_kodu="X2", hizmet_adi="Test 2",
                kapsam_tipi="manuel",
                miktar=1, miktar_birim="adet",
                birim_fiyat=50, tutar_usd=50, tutar_tl=1925,
            ),
        ]
        for i in items:
            db.add(i)
        db.flush()
        # Recalc totaller (gercek hayatta endpoint yapar)
        c.toplam_usd = 150.0
        c.kdv_usd = 30.0
        c.genel_toplam_usd = 180.0
        c.genel_toplam_tl = 6930.0
        c.durum = durum
        db.flush()
        return c

    return _make


# ============================================================
# 1) Manuel Hizmet
# ============================================================


def test_manual_item_creates_service_in_catalog(client, login, make_calc):
    """Manuel hizmet eklenince Service + ServiceRate kataloga otomatik girmeli."""
    from app.models import Service, ServiceRate, ServiceCategory

    login()
    calc = make_calc(durum="taslak")

    r = client.post(f"/api/calculations/{calc.id}/items/manual", json={
        "hizmet_adi": "Acente komisyonu",
        "birim_fiyat": 250,
        "para_birimi": "USD",
        "miktar": 1,
        "miktar_birim": "hizmet",
    })
    assert r.status_code == 201
    item = r.json()
    assert item["hizmet_kodu"] == "MAN-001"
    assert item["tutar_usd"] == 250.0

    # Catalog dogrula
    db = client.app.dependency_overrides[next(iter(client.app.dependency_overrides))]
    # Above cumbersome; use simpler approach via API
    svcs = client.get("/api/services/?limit=300").json()
    man_svcs = [s for s in svcs if s.get("hizmet_kodu", "").startswith("MAN-")]
    assert len(man_svcs) == 1
    assert man_svcs[0]["hizmet_adi"] == "Acente komisyonu"
    assert man_svcs[0]["ax_kodu"] == "600.99.001"


def test_manual_item_idempotent_on_same_name(client, login, make_calc):
    """Ayni hizmet adi tekrar girilirse yeni Service yaratma, mevcudu kullan."""
    login()
    calc = make_calc(durum="taslak")

    for fiyat in [100, 200, 300]:
        r = client.post(f"/api/calculations/{calc.id}/items/manual", json={
            "hizmet_adi": "Surveyor ucreti",
            "birim_fiyat": fiyat,
            "para_birimi": "USD",
            "miktar": 1,
        })
        assert r.status_code == 201
        assert r.json()["hizmet_kodu"] == "MAN-001"

    svcs = client.get("/api/services/?limit=300").json()
    man_svcs = [s for s in svcs if s.get("hizmet_kodu", "").startswith("MAN-")]
    assert len(man_svcs) == 1


def test_manual_item_tl_converted_to_usd(client, login, make_calc):
    """TL girilen birim fiyat hesabin kur'una gore USD'ye donusturulmeli."""
    login()
    calc = make_calc(durum="taslak", kur_usd_tl=40.0)

    r = client.post(f"/api/calculations/{calc.id}/items/manual", json={
        "hizmet_adi": "Ozel paketleme",
        "birim_fiyat": 4000,
        "para_birimi": "TL",
        "miktar": 2,
        "miktar_birim": "paket",
    })
    assert r.status_code == 201
    item = r.json()
    # 4000 TL / 40 = 100 USD birim, x2 = 200 USD
    assert item["birim_fiyat"] == 100.0
    assert item["tutar_usd"] == 200.0
    assert item["tutar_tl"] == 8000.0


def test_manual_item_rejects_kesinlesmis(client, login, make_calc):
    """Kesinleşmiş hesaba manuel kalem eklenemez."""
    login()
    calc = make_calc(durum="kesinlesmis")
    r = client.post(f"/api/calculations/{calc.id}/items/manual", json={
        "hizmet_adi": "Test",
        "birim_fiyat": 10,
    })
    assert r.status_code == 400
    assert "kesinlesmis" in r.json()["detail"].lower()


# ============================================================
# 2) Cashier — collect & refund
# ============================================================


def test_cashier_lookup_only_for_finalized(client, login, make_calc):
    """Taslak hesap lookup'ta 400 doner."""
    login()
    calc = make_calc(durum="taslak", ref_no="LKP-001")
    r = client.get("/api/cashier/lookup", params={"ref": "LKP-001"})
    assert r.status_code == 400


def test_cashier_collect_partial_then_full(client, login, make_calc_with_items):
    """Kismi tahsilat -> kesinlesmis kalir; tam tahsilat -> tahsil_edildi."""
    login()
    calc = make_calc_with_items(durum="kesinlesmis")  # genel $180

    r1 = client.post("/api/cashier/collect", json={
        "calculation_id": calc.id,
        "odeme_birimi": "USD",
        "odeme_tipi": "nakit",
        "odenen_tutar": 100,
    })
    assert r1.status_code == 201
    assert r1.json()["hesap_durum"] == "kesinlesmis"
    assert r1.json()["yeni_bakiye_usd"] == 80.0

    r2 = client.post("/api/cashier/collect", json={
        "calculation_id": calc.id,
        "odeme_birimi": "USD",
        "odeme_tipi": "havale",
        "odenen_tutar": 80,
        "havale_referans": "REF1",
    })
    assert r2.status_code == 201
    assert r2.json()["hesap_durum"] == "tahsil_edildi"
    assert r2.json()["yeni_bakiye_usd"] == 0.0


def test_cashier_refund_returns_calc_to_kesinlesmis(client, login, make_calc_with_items):
    """Tam iade kapali hesabi 'kesinlesmis'e geri donusturmeli."""
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    r1 = client.post("/api/cashier/collect", json={
        "calculation_id": calc.id,
        "odeme_birimi": "USD",
        "odeme_tipi": "nakit",
        "odenen_tutar": 180,
    })
    payment_id = r1.json()["payment_id"]

    # Refund
    r2 = client.post(f"/api/cashier/payments/{payment_id}/refund", json={
        "iade_sebebi": "Test - iade akisi",
    })
    assert r2.status_code == 200
    assert r2.json()["durum"] == "iade_edildi"
    assert r2.json()["hesap_durum"] == "kesinlesmis"

    # Lookup confirms balance restored
    look = client.get("/api/cashier/lookup", params={"ref": calc.ref_no}).json()
    assert look["bakiye_usd"] == 180.0
    assert look["odenen_tutar_usd"] == 0.0


def test_cashier_refund_rejects_double(client, login, make_calc_with_items):
    """Ayni payment iki kere iade edilemez."""
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    r1 = client.post("/api/cashier/collect", json={
        "calculation_id": calc.id,
        "odeme_birimi": "USD", "odeme_tipi": "nakit", "odenen_tutar": 100,
    })
    pid = r1.json()["payment_id"]

    client.post(f"/api/cashier/payments/{pid}/refund", json={"iade_sebebi": "ilk iade"})
    r3 = client.post(f"/api/cashier/payments/{pid}/refund", json={"iade_sebebi": "ikinci iade"})
    assert r3.status_code == 400
    assert "zaten iade" in r3.json()["detail"].lower()


def test_cashier_refund_requires_admin(client, make_user, make_calc_with_items):
    """Veznedar rolu iade yapamaz, sadece admin."""
    # Login olarak veznedar
    make_user(kullanici_adi="kasiyer", parola="vez1234", rol="veznedar")
    r = client.post("/api/auth/login", json={"kullanici_adi": "kasiyer", "parola": "vez1234"})
    assert r.status_code == 200

    calc = make_calc_with_items(durum="kesinlesmis")
    coll = client.post("/api/cashier/collect", json={
        "calculation_id": calc.id, "odeme_birimi": "USD",
        "odeme_tipi": "nakit", "odenen_tutar": 50,
    })
    pid = coll.json()["payment_id"]

    r = client.post(f"/api/cashier/payments/{pid}/refund", json={"iade_sebebi": "test"})
    assert r.status_code == 403


def test_cashier_cash_report_separates_active_and_refunded(client, login, make_calc_with_items):
    """Kasa raporu aktif tahsilat ve iadeleri ayri sayar."""
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    # 1 tahsilat
    r1 = client.post("/api/cashier/collect", json={
        "calculation_id": calc.id, "odeme_birimi": "USD",
        "odeme_tipi": "nakit", "odenen_tutar": 100,
    })
    # 1 iade edilen tahsilat
    r2 = client.post("/api/cashier/collect", json={
        "calculation_id": calc.id, "odeme_birimi": "USD",
        "odeme_tipi": "havale", "odenen_tutar": 80, "havale_referans": "X",
    })
    client.post(f"/api/cashier/payments/{r2.json()['payment_id']}/refund", json={
        "iade_sebebi": "yanlis odeme",
    })

    today = datetime.utcnow().date().isoformat()
    rep = client.get("/api/cashier/cash-report", params={"tarih": today}).json()
    assert rep["tahsilat_adet"] == 1
    assert rep["iade_adet"] == 1
    assert rep["toplam_usd"] == 100.0
    assert rep["iade_toplam_usd"] == 80.0


# ============================================================
# 3) Tahakkuk (Invoice)
# ============================================================


def test_invoice_create_full(client, login, make_calc_with_items):
    """Tum kalemler tek tahakkuk olarak olusur."""
    login()
    calc = make_calc_with_items(durum="kesinlesmis")  # 2 kalem $150 + KDV
    r = client.post(f"/api/calculations/{calc.id}/invoices", json={})
    assert r.status_code == 201
    inv = r.json()
    assert inv["fatura_no"] == "FTR-2026-0001"
    assert len(inv["items"]) == 2
    assert inv["ara_toplam_usd"] == 150.0
    assert inv["genel_toplam_usd"] == 180.0
    assert inv["durum"] == "kesinlesmis"
    assert inv["erp_durum"] == "beklemede"


def test_invoice_create_partial(client, login, make_calc_with_items):
    """Sadece secili kalemler tahakkuka alinir."""
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    first_item_id = calc.items[0].id

    r = client.post(f"/api/calculations/{calc.id}/invoices", json={
        "item_ids": [first_item_id],
        "aciklama": "kismi",
    })
    assert r.status_code == 201
    inv = r.json()
    assert len(inv["items"]) == 1
    assert inv["ara_toplam_usd"] == 100.0  # ilk kalem $100
    assert inv["genel_toplam_usd"] == 120.0  # +%20 KDV


def test_invoice_rejects_taslak(client, login, make_calc_with_items):
    login()
    calc = make_calc_with_items(durum="taslak")
    r = client.post(f"/api/calculations/{calc.id}/invoices", json={})
    assert r.status_code == 400


def test_invoice_pdf_returns_valid_pdf(client, login, make_calc_with_items):
    """PDF magic bytes + pypdf ile metin icerigi 'TAHAKKUK' icermeli.

    pypdf opsiyonel — yoksa sadece magic bytes kontrolu yapilir.
    """
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    inv = client.post(f"/api/calculations/{calc.id}/invoices", json={}).json()

    r = client.get(f"/api/invoices/{inv['id']}/pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:5] == b"%PDF-"

    # Decompressed text icerigi dogrula — pypdf yoksa skip
    try:
        from io import BytesIO
        from pypdf import PdfReader
    except ImportError:
        import pytest
        pytest.skip("pypdf yuklenmemis — magic bytes dogrulamasi yeterli")
    reader = PdfReader(BytesIO(r.content))
    text = reader.pages[0].extract_text()
    assert "TAHAKKUK" in text
    assert "Tahakkuk No" in text
    assert inv["fatura_no"] in text


def test_invoice_excel_returns_valid_xlsx(client, login, make_calc_with_items):
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    inv = client.post(f"/api/calculations/{calc.id}/invoices", json={}).json()

    r = client.get(f"/api/invoices/{inv['id']}/excel")
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    assert r.content[:2] == b"PK"


def test_invoice_mark_sent_transitions_to_gonderildi(client, login, make_calc_with_items):
    """mark-sent: erp_durum=beklemede -> gonderildi."""
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    inv = client.post(f"/api/calculations/{calc.id}/invoices", json={}).json()
    assert inv["erp_durum"] == "beklemede"

    r = client.post(f"/api/invoices/{inv['id']}/mark-sent", json={
        "erp_fatura_no": "GIB-TEST-001",
        "erp_referans": "BATCH-1",
        "not": "test",
    })
    assert r.status_code == 200
    out = r.json()
    assert out["erp_durum"] == "gonderildi"
    assert out["erp_fatura_no"] == "GIB-TEST-001"
    assert out["erp_gonderim_tarihi"] is not None


def test_invoice_mark_sent_rejects_double(client, login, make_calc_with_items):
    login()
    calc = make_calc_with_items(durum="kesinlesmis")
    inv = client.post(f"/api/calculations/{calc.id}/invoices", json={}).json()
    client.post(f"/api/invoices/{inv['id']}/mark-sent", json={})
    r2 = client.post(f"/api/invoices/{inv['id']}/mark-sent", json={})
    assert r2.status_code == 400
