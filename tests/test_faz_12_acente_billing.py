"""
Faz 12c — Acente sefer kalkisi toplu faturalama testleri.

Coverage: routes/acente_billing.py
"""

import pytest
from datetime import datetime


def _setup_acente_with_taslak_calcs(
    db, make_customer, make_vessel_call, make_service, make_rate, count: int = 2,
):
    """Acente + sefer + N taslak Calculation hazirlar."""
    from app.models import Calculation, CalculationItem

    acente = make_customer(unvan="Test Acente", tip="acente")
    call = make_vessel_call(vessel_ad="M/V TEST", durum="alongside")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=100.0)

    for i in range(count):
        c = Calculation(
            tenant_id=1,
            ref_no=f"TEST-{i+1:04d}",
            customer_id=acente.id,
            vessel_call_id=call.id,
            durum="taslak",
            kdv_pct=20.0,
            kur_usd_tl=38.5,
            kur_eur_usd=1.08,
            toplam_usd=100.0,
            kdv_usd=20.0,
            genel_toplam_usd=120.0,
            genel_toplam_tl=4620.0,
        )
        db.add(c)
        db.flush()
        item = CalculationItem(
            calculation_id=c.id,
            sira=1,
            kategori="konteyner",
            hizmet_kodu="STRIPPING-40",
            hizmet_adi="Stripping 40' Konteyner",
            miktar=1.0,
            miktar_birim="adet",
            birim_fiyat=100.0,
            tutar_usd=100.0,
            tutar_tl=3850.0,
            kapsam_aciklamasi=f"Konteyner: TCLU{i:07d}",
            ek_bilgi={"konteyner_no": f"TCLU{i:07d}"},
        )
        db.add(item)
    db.flush()
    return acente, call


# ===== List endpoint =====

def test_list_acente_tahakkuklar_empty(auth_client, make_vessel_call):
    """Sefer altinda taslak yoksa liste bos."""
    call = make_vessel_call()
    r = auth_client.get(f"/api/vessel-calls/{call.id}/acente-tahakkuklar")
    assert r.status_code == 200
    data = r.json()
    assert data["acenteler"] == []
    assert data["genel_toplam_usd"] == 0


def test_list_acente_tahakkuklar_acente_only(
    auth_client, db, make_customer, make_vessel_call, make_service, make_rate,
):
    """Listelemede sadece acente/1.sahis var, 3.sahis cikmaz."""
    acente, call = _setup_acente_with_taslak_calcs(
        db, make_customer, make_vessel_call, make_service, make_rate, count=2,
    )

    # Bir de 3.sahis taslagi ekleyelim — gelmemeli
    from app.models import Calculation
    sahis = make_customer(unvan="3sahis", tip="3_sahis")
    db.add(Calculation(
        tenant_id=1,
        ref_no="SHS-0001",
        customer_id=sahis.id,
        vessel_call_id=call.id,
        durum="taslak",
        kdv_pct=20.0, kur_usd_tl=38.5, kur_eur_usd=1.08,
        toplam_usd=50.0, kdv_usd=10.0, genel_toplam_usd=60.0, genel_toplam_tl=2310.0,
    ))
    db.flush()

    r = auth_client.get(f"/api/vessel-calls/{call.id}/acente-tahakkuklar")
    assert r.status_code == 200
    data = r.json()
    # Sadece acente — 3.sahis filtreli
    assert data["toplam_acente"] == 1
    assert data["acenteler"][0]["unvan"] == "Test Acente"
    assert data["acenteler"][0]["tahakkuk_sayisi"] == 2
    assert data["acenteler"][0]["genel_toplam_usd"] == 240.0  # 2 x 120


def test_list_acente_tahakkuklar_kalkti_flag(
    auth_client, db, make_customer, make_vessel_call, make_service, make_rate,
):
    """vessel_call.atd set ise 'kalkti' True donmeli."""
    from app.models import VesselCall

    acente, call = _setup_acente_with_taslak_calcs(
        db, make_customer, make_vessel_call, make_service, make_rate,
    )
    call.atd = datetime.utcnow()
    db.flush()

    r = auth_client.get(f"/api/vessel-calls/{call.id}/acente-tahakkuklar")
    data = r.json()
    assert data["kalktimi"] is True


def test_list_acente_tahakkuklar_404(auth_client):
    """Olmayan sefer 404."""
    r = auth_client.get("/api/vessel-calls/99999/acente-tahakkuklar")
    assert r.status_code == 404


# ===== Toplu fatura endpoint =====

def test_toplu_fatura_onay_zorunlu(
    auth_client, db, make_customer, make_vessel_call, make_service, make_rate,
):
    """onay=False ise reddedilmeli."""
    acente, call = _setup_acente_with_taslak_calcs(
        db, make_customer, make_vessel_call, make_service, make_rate,
    )
    r = auth_client.post(
        f"/api/vessel-calls/{call.id}/acente-toplu-fatura",
        json={"customer_id": acente.id, "onay": False},
    )
    assert r.status_code == 400
    assert "onay" in r.json()["detail"].lower()


def test_toplu_fatura_basarili(
    auth_client, db, make_customer, make_vessel_call, make_service, make_rate,
):
    """Onayli toplu fatura — Invoice olusur, tum Calc'lar kesinlesir."""
    from app.models import Invoice, Calculation

    acente, call = _setup_acente_with_taslak_calcs(
        db, make_customer, make_vessel_call, make_service, make_rate, count=3,
    )

    r = auth_client.post(
        f"/api/vessel-calls/{call.id}/acente-toplu-fatura",
        json={"customer_id": acente.id, "onay": True, "cift_odeme_filtrele": False},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["fatura_no"].startswith("FTR-")
    assert data["kalem_sayisi"] == 3  # 3 Calc x 1 item
    assert data["genel_toplam_usd"] > 0

    # DB tarafinda kontrol
    inv = db.query(Invoice).filter(Invoice.id == data["invoice_id"]).first()
    assert inv is not None
    assert inv.durum == "kesinlesmis"

    # Tum Calc'lar kesinlesti mi
    finalized = (
        db.query(Calculation)
        .filter(Calculation.vessel_call_id == call.id)
        .filter(Calculation.customer_id == acente.id)
        .filter(Calculation.durum == "kesinlesmis")
        .count()
    )
    assert finalized == 3


def test_toplu_fatura_taslak_yoksa_400(
    auth_client, make_customer, make_vessel_call,
):
    """Taslak Calc yoksa 400."""
    cust = make_customer(unvan="Acente", tip="acente")
    call = make_vessel_call()
    r = auth_client.post(
        f"/api/vessel-calls/{call.id}/acente-toplu-fatura",
        json={"customer_id": cust.id, "onay": True},
    )
    assert r.status_code == 400


def test_toplu_fatura_cift_odeme_filtre(
    auth_client, db, make_customer, make_vessel_call, make_service, make_rate,
):
    """Daha once odenmis kalemler filtrelenmeli."""
    from app.models import Calculation, CalculationItem

    # 3.sahis stripping odedi (kesinlesmis)
    sahis = make_customer(unvan="3sahis", tip="3_sahis")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=100.0)

    paid_calc = Calculation(
        tenant_id=1, ref_no="PAID-001", customer_id=sahis.id,
        durum="kesinlesmis", kdv_pct=20.0, kur_usd_tl=38.5, kur_eur_usd=1.08,
        toplam_usd=100.0, kdv_usd=20.0, genel_toplam_usd=120.0, genel_toplam_tl=4620.0,
    )
    db.add(paid_calc); db.flush()
    paid_item = CalculationItem(
        calculation_id=paid_calc.id, sira=1, kategori="konteyner",
        hizmet_kodu="STRIPPING-40", hizmet_adi="Stripping 40",
        miktar=1.0, miktar_birim="adet", birim_fiyat=100.0,
        tutar_usd=100.0, tutar_tl=3850.0,
        kapsam_aciklamasi="Konteyner: TCLU5555555",
    )
    db.add(paid_item); db.flush()

    # Acente ayni konteyner+hizmet icin taslak calc
    acente = make_customer(unvan="Acente", tip="acente")
    call = make_vessel_call()
    acente_calc = Calculation(
        tenant_id=1, ref_no="ACT-001", customer_id=acente.id,
        vessel_call_id=call.id, durum="taslak",
        kdv_pct=20.0, kur_usd_tl=38.5, kur_eur_usd=1.08,
        toplam_usd=100.0, kdv_usd=20.0, genel_toplam_usd=120.0, genel_toplam_tl=4620.0,
    )
    db.add(acente_calc); db.flush()
    db.add(CalculationItem(
        calculation_id=acente_calc.id, sira=1, kategori="konteyner",
        hizmet_kodu="STRIPPING-40", hizmet_adi="Stripping 40",
        miktar=1.0, miktar_birim="adet", birim_fiyat=100.0,
        tutar_usd=100.0, tutar_tl=3850.0,
        kapsam_aciklamasi="Konteyner: TCLU5555555",
        ek_bilgi={"konteyner_no": "TCLU5555555"},
    ))
    db.flush()

    # Toplu fatura cift_odeme_filtrele=True
    r = auth_client.post(
        f"/api/vessel-calls/{call.id}/acente-toplu-fatura",
        json={"customer_id": acente.id, "onay": True, "cift_odeme_filtrele": True},
    )
    # Bu durumda tum kalemler filtrelendigi icin 400
    assert r.status_code == 400
    detail = r.json().get("detail", "").lower()
    assert "cift" in detail or "filtreleme" in detail or "filtrelendi" in detail
