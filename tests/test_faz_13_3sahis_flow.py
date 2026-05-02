"""
Faz 13 — 3.sahis pesin odeme tam akisi e2e testleri.

Akis: ServiceRequest -> odeme onay -> CFS otomatik -> CFS tamamla ->
      Calculation kesinlesir + Invoice (peşin makbuz)
"""

import pytest


# ===== Fiyat tahmin endpoint =====

def test_fiyat_tahmin_kategori_yok(auth_client, make_user, client):
    """Tahmin yapamayan kategori -> tahmin_yapilamadi=True."""
    # Musteri kullanicisi
    cust_user = make_user(
        kullanici_adi="cust1", parola="cust1234", rol="musteri",
        customer_id=None,  # 1.sahis musteri varsayalim, customer ekleyelim
    )
    from app.models import Customer
    from app.database import SessionLocal
    # Customer + bagla


def test_fiyat_tahmin_endpoint_calls_ok(client, make_user, make_customer):
    """Bilinmeyen kategori icin tahmin_yapilamadi True."""
    cust = make_customer(unvan="Test 3sahis", tip="3_sahis")
    cust_user = make_user(
        kullanici_adi="cust1", parola="cust1234",
        rol="musteri", customer_id=cust.id,
    )
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "cust1", "parola": "cust1234",
    })
    assert r.status_code == 200

    r = client.post("/api/portal/talep-fiyat-tahmin", json={
        "baslik": "Test",
        "kategori": "rapor",  # Mapping'de yok
        "oncelik": "normal",
    })
    assert r.status_code == 200
    data = r.json()
    assert data["tahmin_yapilamadi"] is True
    assert data["musteri_tip"] == "3_sahis"


# ===== Vezne dashboard pending 3.sahis =====

def test_vezne_pending_3sahis_listesi(client, make_user, db, make_customer):
    """Vezne 3.sahis bekleyen talepleri gormeli, acente'yi gormemeli."""
    from app.models import ServiceRequest

    # Veznedar user
    veznedar = make_user(kullanici_adi="vezne", parola="vez1234", rol="veznedar")

    # Bir 3.sahis talebi (beklemede)
    sahis = make_customer(unvan="3sahis", tip="3_sahis")
    sr1 = ServiceRequest(
        tenant_id=1,
        talep_no="TLP-2026-001",
        kategori="ic_bosaltma",
        baslik="3sahis test",
        durum="yeni",
        odeme_durumu="beklemede",
        customer_id=sahis.id,
    )
    db.add(sr1)

    # Bir acente talebi (beklemede degil — acente onayli baslar)
    acente = make_customer(unvan="acente", tip="acente")
    sr2 = ServiceRequest(
        tenant_id=1,
        talep_no="TLP-2026-002",
        kategori="stuffing",
        baslik="acente test",
        durum="yeni",
        odeme_durumu="onaylandi",
        customer_id=acente.id,
    )
    db.add(sr2)
    db.flush()

    # Veznedar login
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "vezne", "parola": "vez1234",
    })
    assert r.status_code == 200

    r = client.get("/api/cashier/pending-3sahis")
    assert r.status_code == 200
    data = r.json()

    # Sadece 3.sahis var, acente yok
    talep_nolari = [item["talep_no"] for item in data["items"]]
    assert "TLP-2026-001" in talep_nolari
    assert "TLP-2026-002" not in talep_nolari


# ===== Otomatik Invoice (3.sahis) =====

def test_3sahis_cfs_complete_creates_invoice(
    auth_client, db, make_customer, make_cfs_request, make_service, make_rate,
):
    """3.sahis CFS tamamlandiginda Calculation+Invoice otomatik olusur."""
    from app.models import Calculation, Invoice

    cust = make_customer(unvan="3sahis test", tip="3_sahis")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=150.0)

    cfs = make_cfs_request(
        tip="stripping", durum="operasyonda",
        customer_id=cust.id, paket_sayisi=1,
    )

    # Endpoint complete
    r = auth_client.post(f"/api/cfs/requests/{cfs.id}/complete")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["durum"] == "tamamlandi"

    # Tahakkuk + Fatura otomatik olustu mu
    assert "tahakkuk" in data
    assert data["tahakkuk"]["durum"] == "kesinlesmis"
    assert "fatura" in data
    assert data["fatura"]["fatura_no"].startswith("FTR-")


def test_acente_cfs_complete_no_invoice(
    auth_client, db, make_customer, make_cfs_request, make_service, make_rate,
):
    """Acente CFS tamamlandiginda Calculation taslakta + Invoice YOK."""
    cust = make_customer(unvan="Acente test", tip="acente")
    svc = make_service(hizmet_kodu="STUFFING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=100.0)

    cfs = make_cfs_request(
        tip="stuffing", durum="operasyonda",
        customer_id=cust.id,
    )

    r = auth_client.post(f"/api/cfs/requests/{cfs.id}/complete")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["durum"] == "tamamlandi"

    # Tahakkuk taslakta
    assert "tahakkuk" in data
    assert data["tahakkuk"]["durum"] == "taslak"
    # Fatura YOK
    assert data.get("fatura") is None
