"""Faz 2B.5 Customer Portal testleri."""

from datetime import datetime
import pytest

from app.auth import hash_password


@pytest.fixture
def make_customer(db):
    from app.models import Customer
    def _make(unvan="ARKAS DENIZCILIK", **extra):
        c = Customer(unvan=unvan, aktif=True, **extra)
        db.add(c); db.flush()
        return c
    return _make


@pytest.fixture
def make_user(db):
    from app.models import User
    def _make(kullanici_adi="testuser", parola="test1234",
              rol="musteri", customer_id=None):
        u = User(
            tenant_id=1, kullanici_adi=kullanici_adi,
            parola_hash=hash_password(parola), rol=rol,
            customer_id=customer_id, aktif=True,
        )
        db.add(u); db.flush()
        return u
    return _make


def _login(client, kullanici_adi, parola):
    r = client.post("/api/auth/login", json={
        "kullanici_adi": kullanici_adi, "parola": parola,
    })
    assert r.status_code == 200, r.json()


# ============================================================
# Auth
# ============================================================


def test_portal_requires_musteri_role(client, make_user):
    """Operator rolü portal'a erişemez (require_musteri 403)."""
    make_user(kullanici_adi="op", parola="op1", rol="operator")
    _login(client, "op", "op1")
    r = client.get("/api/portal/my-account")
    assert r.status_code == 403


def test_portal_requires_customer_id_set(client, make_user):
    """Musteri rolündeki user'ın customer_id atanmamışsa 400."""
    make_user(kullanici_adi="m", parola="m1", rol="musteri", customer_id=None)
    _login(client, "m", "m1")
    r = client.get("/api/portal/my-account")
    assert r.status_code == 400
    assert "eslestirilmemis" in r.json()["detail"].lower()


def test_portal_my_account(client, make_customer, make_user):
    cust = make_customer(unvan="TEST CUST", vergi_no="1234567890")
    make_user(kullanici_adi="ms", parola="ms1", rol="musteri", customer_id=cust.id)
    _login(client, "ms", "ms1")

    r = client.get("/api/portal/my-account")
    assert r.status_code == 200
    d = r.json()
    assert d["musteri"]["unvan"] == "TEST CUST"
    assert d["musteri"]["vergi_no"] == "1234567890"
    assert d["ozet"]["toplam_hesap"] == 0


# ============================================================
# My calculations / invoices
# ============================================================


def test_my_calculations_filtered(client, make_customer, make_user, db):
    """Musteri sadece kendi customer_id'sine ait hesapları görür."""
    from app.models import Calculation

    c1 = make_customer(unvan="CUST 1")
    c2 = make_customer(unvan="CUST 2")
    db.add(Calculation(ref_no="C1-001", customer_id=c1.id, durum="kesinlesmis", genel_toplam_usd=100))
    db.add(Calculation(ref_no="C2-001", customer_id=c2.id, durum="kesinlesmis", genel_toplam_usd=200))
    db.add(Calculation(ref_no="C1-002", customer_id=c1.id, durum="taslak"))
    db.flush()

    make_user(kullanici_adi="cust1", parola="c1", rol="musteri", customer_id=c1.id)
    _login(client, "cust1", "c1")

    r = client.get("/api/portal/my-calculations")
    assert r.status_code == 200
    rows = r.json()
    refs = [x["ref_no"] for x in rows]
    assert "C1-001" in refs
    assert "C1-002" in refs
    assert "C2-001" not in refs


def test_my_calculations_durum_filter(client, make_customer, make_user, db):
    from app.models import Calculation
    c = make_customer()
    db.add(Calculation(ref_no="A", customer_id=c.id, durum="taslak"))
    db.add(Calculation(ref_no="B", customer_id=c.id, durum="kesinlesmis", genel_toplam_usd=500))
    db.flush()

    make_user(kullanici_adi="cu", parola="cu", rol="musteri", customer_id=c.id)
    _login(client, "cu", "cu")

    r = client.get("/api/portal/my-calculations?durum=kesinlesmis")
    assert len(r.json()) == 1
    assert r.json()[0]["ref_no"] == "B"


def test_my_invoices_filtered(client, make_customer, make_user, db):
    """Sadece kendi musteri_id'sindeki invoice'lar."""
    from app.models import Calculation, Invoice

    c1 = make_customer(unvan="C1")
    c2 = make_customer(unvan="C2")
    calc1 = Calculation(ref_no="X1", customer_id=c1.id, durum="kesinlesmis")
    calc2 = Calculation(ref_no="X2", customer_id=c2.id, durum="kesinlesmis")
    db.add_all([calc1, calc2]); db.flush()

    db.add(Invoice(
        fatura_no="FTR-1", calculation_id=calc1.id, musteri_id=c1.id,
        musteri_unvan="C1", ara_toplam_usd=100, kdv_usd=20,
        genel_toplam_usd=120, genel_toplam_tl=4620, kur_usd_tl=38.5, kur_eur_usd=1.08, kdv_pct=20,
    ))
    db.add(Invoice(
        fatura_no="FTR-2", calculation_id=calc2.id, musteri_id=c2.id,
        musteri_unvan="C2", ara_toplam_usd=200, kdv_usd=40,
        genel_toplam_usd=240, genel_toplam_tl=9240, kur_usd_tl=38.5, kur_eur_usd=1.08, kdv_pct=20,
    ))
    db.flush()

    make_user(kullanici_adi="cust1", parola="x", rol="musteri", customer_id=c1.id)
    _login(client, "cust1", "x")

    r = client.get("/api/portal/my-invoices")
    rows = r.json()
    nos = [x["fatura_no"] for x in rows]
    assert "FTR-1" in nos
    assert "FTR-2" not in nos


def test_my_payments_only_self(client, make_customer, make_user, db):
    """Tahsilat sadece kendi hesaplarindan."""
    from app.models import Calculation, Payment

    c1 = make_customer(unvan="C1")
    c2 = make_customer(unvan="C2")
    calc1 = Calculation(ref_no="K1", customer_id=c1.id, durum="kesinlesmis", genel_toplam_usd=100)
    calc2 = Calculation(ref_no="K2", customer_id=c2.id, durum="kesinlesmis", genel_toplam_usd=100)
    db.add_all([calc1, calc2]); db.flush()

    db.add(Payment(
        calculation_id=calc1.id, tutar_usd=50, tutar_tl=1925, tutar_eur=46,
        odeme_birimi="USD", odeme_tipi="nakit", odenen_tutar=50,
        veznedar_kullanici="VEZNE1",
    ))
    db.add(Payment(
        calculation_id=calc2.id, tutar_usd=80, tutar_tl=3080, tutar_eur=74,
        odeme_birimi="USD", odeme_tipi="nakit", odenen_tutar=80,
        veznedar_kullanici="VEZNE1",
    ))
    db.flush()

    make_user(kullanici_adi="cu", parola="cu", rol="musteri", customer_id=c1.id)
    _login(client, "cu", "cu")

    r = client.get("/api/portal/my-payments")
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["ref_no"] == "K1"
    assert rows[0]["tutar_usd"] == 50
