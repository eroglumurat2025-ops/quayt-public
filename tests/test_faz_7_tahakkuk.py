"""
Faz 7 — Operasyon raporundan otomatik tahakkuk testleri.

Coverage: services/tahakkuk_suggestion.py, routes/tahakkuk.py
"""

import pytest
from datetime import datetime


# ===== Suggestion service =====

def test_suggest_no_call_returns_error(db):
    """Olmayan vessel_call -> error doner."""
    from app.services.tahakkuk_suggestion import suggest_for_vessel_call
    result = suggest_for_vessel_call(db, 99999)
    assert "uyarilar" in result
    assert any("bulunamadi" in u.lower() for u in result["uyarilar"])


def test_suggest_empty_call_no_kalem(db, make_vessel_call):
    """Move yoksa kalemler bos."""
    from app.services.tahakkuk_suggestion import suggest_for_vessel_call
    call = make_vessel_call()
    result = suggest_for_vessel_call(db, call.id)
    assert result["kalemler"] == []
    assert result["ozet"]["toplam_move"] == 0


def test_suggest_with_moves(
    db, make_vessel_call, make_service, make_rate,
):
    """ContainerMove varsa kalem turetilir."""
    from app.services.tahakkuk_suggestion import suggest_for_vessel_call
    from app.models import ContainerMove, Container

    call = make_vessel_call()

    # Container kaydi
    cont = Container(
        tenant_id=1,
        konteyner_no="TCLU1234567",
        tip="40",
        sinif="gp",
        durum="dolu",
    )
    db.add(cont); db.flush()

    # Service + rate
    svc = make_service(hizmet_kodu="KYB-40-DOLU-BOSALT", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=80.0, kont_tip="40", durum="dolu", islem="bosalt")

    # 2 discharge move
    for i in range(2):
        m = ContainerMove(
            tenant_id=1,
            vessel_call_id=call.id,
            konteyner_no="TCLU1234567",
            container_id=cont.id,
            hareket="discharge",
            timestamp=datetime.utcnow(),
        )
        db.add(m)
    db.flush()

    result = suggest_for_vessel_call(db, call.id)
    assert result["ozet"]["toplam_move"] == 2
    assert len(result["kalemler"]) >= 1
    # Discharge kalemi
    discharge_items = [k for k in result["kalemler"] if k.get("kaynak_tip") == "move"]
    assert len(discharge_items) >= 1


# ===== POST /api/vessel-calls/{id}/tahakkuk endpoint =====

def test_create_tahakkuk_404(auth_client):
    """Olmayan call icin 404."""
    r = auth_client.post(
        "/api/vessel-calls/99999/tahakkuk",
        json={"kalemler": [{
            "hizmet_kodu": "TEST",
            "hizmet_adi": "Test",
            "miktar": 1.0,
            "birim_fiyat": 100.0,
            "tutar_usd": 100.0,
        }]},
    )
    assert r.status_code == 404


def test_create_tahakkuk_empty_kalemler_400(auth_client, make_vessel_call):
    """Bos kalemler 400."""
    call = make_vessel_call()
    r = auth_client.post(
        f"/api/vessel-calls/{call.id}/tahakkuk",
        json={"kalemler": []},
    )
    assert r.status_code == 400


def test_create_tahakkuk_basarili(auth_client, make_vessel_call, make_customer):
    """Basarili tahakkuk olusumu."""
    call = make_vessel_call()
    cust = make_customer(unvan="Test Acente", tip="acente")
    r = auth_client.post(
        f"/api/vessel-calls/{call.id}/tahakkuk",
        json={
            "customer_id": cust.id,
            "aciklama": "Test tahakkuk",
            "kalemler": [{
                "hizmet_kodu": "STRIPPING-40",
                "hizmet_adi": "Stripping 40' Konteyner",
                "miktar": 2.0,
                "miktar_birim": "adet",
                "birim_fiyat": 100.0,
                "tutar_usd": 200.0,
                "kategori": "konteyner",
                "kapsam_tipi": "tum_konteynerler",
            }],
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["ref_no"]
    assert data["customer_id"] == cust.id
    assert data["durum"] == "taslak"
    assert len(data["items"]) == 1


def test_list_tahakkuklar_filter(auth_client, make_vessel_call, db):
    """List endpoint sefer altindaki Calculation'lari donmeli."""
    from app.models import Calculation

    call = make_vessel_call()
    # Manuel Calc ekle
    calc = Calculation(
        tenant_id=1,
        ref_no="MAN-0001",
        vessel_call_id=call.id,
        durum="taslak",
        kdv_pct=20.0, kur_usd_tl=38.5, kur_eur_usd=1.08,
        toplam_usd=100.0, kdv_usd=20.0,
        genel_toplam_usd=120.0, genel_toplam_tl=4620.0,
    )
    db.add(calc); db.flush()

    r = auth_client.get(f"/api/vessel-calls/{call.id}/tahakkuklar")
    assert r.status_code == 200
    arr = r.json()
    assert len(arr) >= 1
    assert any(c["ref_no"] == "MAN-0001" for c in arr)


def test_get_tahakkuk_onerisi_endpoint(auth_client, make_vessel_call):
    """GET /tahakkuk-onerisi endpoint calismali."""
    call = make_vessel_call()
    r = auth_client.get(f"/api/vessel-calls/{call.id}/tahakkuk-onerisi")
    assert r.status_code == 200
    data = r.json()
    assert "kalemler" in data
    assert "ozet" in data
    assert "uyarilar" in data
