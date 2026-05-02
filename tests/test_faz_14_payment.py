"""
Faz 14b — Online Odeme (Sanal POS) testleri.

Coverage:
  - services/payment/mock.py
  - services/payment/factory.py
  - routes/online_payment.py
"""

import pytest
import os
from datetime import datetime

from app.services.payment.mock import MockProvider
from app.services.payment.base import PaymentStatus


# ===== MockProvider unit =====

def test_initiate_success():
    p = MockProvider(mode="success", base_url="http://test")
    r = p.initiate(amount=120.0, reference="TLP-001", callback_url="http://test/cb")
    assert r.success is True
    assert r.provider_session_id is not None
    assert r.provider_session_id.startswith("MOCK-")
    assert r.redirect_url and "session=" in r.redirect_url
    assert r.expires_at is not None


def test_initiate_invalid_amount():
    p = MockProvider()
    r = p.initiate(amount=0, reference="X")
    assert r.success is False
    assert r.error_code == "INVALID_AMOUNT"

    r2 = p.initiate(amount=-10, reference="X")
    assert r2.success is False


def test_callback_success():
    p = MockProvider(mode="success")
    payload = {
        "session": "MOCK-XYZ",
        "amount": 100.0,
        "reference": "TLP-001",
        "masked_card": "411111****1234",
    }
    r = p.handle_callback(payload)
    assert r.success is True
    assert r.status == PaymentStatus.SUCCESS
    assert r.provider_session_id == "MOCK-XYZ"
    assert r.transaction_id is not None
    assert r.amount == 100.0
    assert r.masked_card == "411111****1234"


def test_callback_fail_mode():
    p = MockProvider(mode="fail")
    r = p.handle_callback({"session": "X", "amount": 50.0})
    assert r.success is False
    assert r.status == PaymentStatus.FAILED


def test_callback_cancelled():
    p = MockProvider(mode="cancelled")
    r = p.handle_callback({"session": "X", "amount": 50.0})
    assert r.success is False
    assert r.status == PaymentStatus.CANCELLED


def test_callback_no_session():
    p = MockProvider()
    r = p.handle_callback({})
    assert r.success is False
    assert r.error_code == "NO_SESSION"


def test_callback_payload_mock_outcome_overrides_mode():
    """Payload'da mock_outcome varsa mode'u override eder."""
    p = MockProvider(mode="success")
    r = p.handle_callback({
        "session": "X",
        "mock_outcome": "fail",
        "amount": 100,
    })
    assert r.success is False
    assert r.status == PaymentStatus.FAILED


def test_check_status():
    p = MockProvider()
    r = p.check_status("MOCK-ABC")
    assert r.success is True


def test_refund():
    p = MockProvider()
    r = p.refund("TXN-123", 50.0, "iade test")
    assert r.success is True
    assert r.status == PaymentStatus.REFUNDED
    assert r.amount == 50.0


# ===== Factory =====

def test_factory_default_mock():
    from app.services.payment.factory import _get_provider_uncached
    os.environ.pop("QUAYT_PAYMENT_PROVIDER", None)
    p = _get_provider_uncached()
    assert p.name == "mock"


def test_factory_unknown_falls_to_mock():
    from app.services.payment.factory import _get_provider_uncached
    os.environ["QUAYT_PAYMENT_PROVIDER"] = "nonexistent"
    try:
        p = _get_provider_uncached()
        assert p.name == "mock"
    finally:
        os.environ.pop("QUAYT_PAYMENT_PROVIDER", None)


# ===== Endpoints =====

def _make_3sahis_request(db, make_customer, make_user, client):
    """3.sahis musteri + ServiceRequest hazirla, login yap."""
    from app.models import ServiceRequest

    sahis = make_customer(unvan="3sahis odeme test", tip="3_sahis")
    user = make_user(
        kullanici_adi="cust_pay", parola="cust1234",
        rol="musteri", customer_id=sahis.id,
    )

    sr = ServiceRequest(
        tenant_id=1,
        talep_no="TLP-PAY-001",
        kategori="ic_bosaltma",
        baslik="Test odeme talebi",
        durum="yeni",
        odeme_durumu="beklemede",
        customer_id=sahis.id,
    )
    db.add(sr); db.flush()

    # Login
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "cust_pay", "parola": "cust1234",
    })
    assert r.status_code == 200, r.text
    return sahis, sr


def test_initiate_3sahis_success(client, db, make_customer, make_user):
    sahis, sr = _make_3sahis_request(db, make_customer, make_user, client)

    r = client.post("/api/payments/initiate", json={"service_request_id": sr.id})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["success"] is True
    assert data["session_id"] is not None
    assert data["redirect_url"] is not None

    db.refresh(sr)
    assert sr.payment_provider == "mock"
    assert sr.payment_session_id == data["session_id"]
    assert sr.payment_status == "pending"


def test_initiate_404_unknown_request(client, make_user):
    user = make_user(kullanici_adi="cu1", parola="p", rol="musteri")
    client.post("/api/auth/login", json={"kullanici_adi": "cu1", "parola": "p"})
    r = client.post("/api/payments/initiate", json={"service_request_id": 99999})
    assert r.status_code == 404


def test_initiate_403_other_customer(client, db, make_customer, make_user):
    """Baska musterinin talebi -> 403."""
    from app.models import ServiceRequest

    cust1 = make_customer(unvan="cust1", tip="3_sahis")
    cust2 = make_customer(unvan="cust2", tip="3_sahis")

    sr = ServiceRequest(
        tenant_id=1, talep_no="TLP-OTHER",
        kategori="ic_bosaltma", baslik="other", durum="yeni",
        odeme_durumu="beklemede", customer_id=cust1.id,
    )
    db.add(sr); db.flush()

    # cust2 user logini
    user = make_user(kullanici_adi="u2", parola="p", rol="musteri", customer_id=cust2.id)
    client.post("/api/auth/login", json={"kullanici_adi": "u2", "parola": "p"})

    r = client.post("/api/payments/initiate", json={"service_request_id": sr.id})
    assert r.status_code == 403


def test_initiate_already_paid_400(client, db, make_customer, make_user):
    sahis, sr = _make_3sahis_request(db, make_customer, make_user, client)
    sr.odeme_durumu = "onaylandi"
    db.flush()

    r = client.post("/api/payments/initiate", json={"service_request_id": sr.id})
    assert r.status_code == 400


# ===== Callback (no auth — public) =====

def test_callback_success_creates_cfs(client, db, make_customer, make_user, make_service, make_rate):
    """Basarili callback -> odeme_durumu=onaylandi + CFS otomatik."""
    from app.models import ServiceRequest, CfsRequest

    sahis, sr = _make_3sahis_request(db, make_customer, make_user, client)
    # CFS olusumu icin Service katalog (mapping: ic_bosaltma -> IC_BOSALTMA -> stripping)
    svc = make_service(hizmet_kodu="IC_BOSALTMA", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=80.0)

    # Initiate
    r = client.post("/api/payments/initiate", json={"service_request_id": sr.id})
    assert r.status_code == 200
    session_id = r.json()["session_id"]

    # Callback (provider success simulasyonu)
    cb = client.post("/api/payments/callback", json={
        "session": session_id,
        "mock_outcome": "success",
        "amount": 100.0,
        "reference": sr.talep_no,
        "masked_card": "411111****9999",
    })
    assert cb.status_code == 200, cb.text
    cb_data = cb.json()
    assert cb_data["matched"] is True
    assert cb_data["payment_status"] == "success"
    assert cb_data["odeme_durumu"] == "onaylandi"

    # CFS otomatik olustu mu
    db.refresh(sr)
    assert sr.payment_status == "success"
    assert sr.payment_card_masked == "411111****9999"

    # CFS kaydi
    cfs = db.query(CfsRequest).filter(CfsRequest.service_request_id == sr.id).first()
    assert cfs is not None
    assert cfs.tip == "stripping"  # ic_bosaltma -> stripping


def test_callback_fail_no_cfs(client, db, make_customer, make_user):
    """Basarisiz callback -> odeme_durumu degismez, CFS yok."""
    from app.models import CfsRequest

    sahis, sr = _make_3sahis_request(db, make_customer, make_user, client)
    r = client.post("/api/payments/initiate", json={"service_request_id": sr.id})
    session_id = r.json()["session_id"]

    cb = client.post("/api/payments/callback", json={
        "session": session_id,
        "mock_outcome": "fail",
        "amount": 100,
    })
    assert cb.status_code == 200
    assert cb.json()["payment_status"] == "failed"

    db.refresh(sr)
    assert sr.odeme_durumu == "beklemede"  # degismez

    cfs = db.query(CfsRequest).filter(CfsRequest.service_request_id == sr.id).first()
    assert cfs is None


def test_callback_unknown_session(client):
    r = client.post("/api/payments/callback", json={
        "session": "UNKNOWN-XYZ",
        "amount": 100,
    })
    assert r.status_code == 200
    assert r.json()["matched"] is False


def test_callback_empty_payload(client):
    r = client.post("/api/payments/callback", json={})
    assert r.status_code == 400


# ===== Status sorgu =====

def test_status_endpoint(client, db, make_customer, make_user):
    sahis, sr = _make_3sahis_request(db, make_customer, make_user, client)
    sr.payment_session_id = "SESS-STATUS-1"
    sr.payment_status = "pending"
    db.flush()

    r = client.get("/api/payments/SESS-STATUS-1/status")
    assert r.status_code == 200
    data = r.json()
    assert data["session_id"] == "SESS-STATUS-1"
    assert data["payment_status"] == "pending"


def test_status_404(client, make_user, make_customer):
    cust = make_customer(unvan="x", tip="3_sahis")
    make_user(kullanici_adi="cust_x", parola="p", rol="musteri", customer_id=cust.id)
    client.post("/api/auth/login", json={"kullanici_adi": "cust_x", "parola": "p"})
    r = client.get("/api/payments/UNKNOWN-SESS/status")
    assert r.status_code == 404


# ===== Mock 3D Secure sayfasi =====

def test_mock_3d_secure_html(client):
    r = client.get("/payment-3d-mock?session=ABC&amount=100&ref=TLP-001&callback=/cb")
    assert r.status_code == 200
    body = r.text
    assert "Mock 3D Secure" in body
    assert "ABC" in body
    assert "100" in body
    assert "TLP-001" in body
