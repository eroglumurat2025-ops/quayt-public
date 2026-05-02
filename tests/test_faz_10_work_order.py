"""
Faz 10 — Work Order (Rihtim Operasyon Is Emri) state machine testleri.

Coverage: routes/work_orders.py, models/work_order.py
"""

import pytest


# ===== CRUD =====

def test_create_wo_basic(auth_client, make_vessel_call):
    call = make_vessel_call()
    r = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "pilot",
        "baslik": "Test pilot",
        "vessel_call_id": call.id,
        "oncelik": "normal",
    })
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["is_emri_no"].startswith("IE-")
    assert data["durum"] == "acildi"
    assert data["hizmet_tipi"] == "pilot"
    assert data["vessel_call_id"] == call.id


def test_list_wo_filter_by_durum(auth_client, make_vessel_call):
    call = make_vessel_call()
    # 2 WO yarat
    auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "tug", "baslik": "T1", "vessel_call_id": call.id,
    })
    auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "bunker", "baslik": "T2", "vessel_call_id": call.id,
    })
    r = auth_client.get("/api/work-orders?durum=acik")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] >= 2


def test_list_wo_by_call(auth_client, make_vessel_call):
    call = make_vessel_call()
    auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "lashing", "baslik": "lash test", "vessel_call_id": call.id,
    })
    r = auth_client.get(f"/api/vessel-calls/{call.id}/work-orders")
    assert r.status_code == 200
    arr = r.json()
    assert len(arr) >= 1


# ===== State machine =====

def test_wo_state_acildi_to_atandi(auth_client, make_vessel_call):
    """assign sonrasi durum atandi olmali."""
    call = make_vessel_call()
    r = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "tug", "baslik": "test", "vessel_call_id": call.id,
    })
    wo_id = r.json()["id"]

    r = auth_client.post(f"/api/work-orders/{wo_id}/assign", json={
        "tahmini_sure_dk": 60,
    })
    assert r.status_code == 200
    data = r.json()
    assert data["durum"] == "atandi"
    assert data["atandi_at"] is not None


def test_wo_start_from_atandi(auth_client, make_vessel_call):
    call = make_vessel_call()
    wo = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "tug", "baslik": "test", "vessel_call_id": call.id,
    }).json()
    auth_client.post(f"/api/work-orders/{wo['id']}/assign", json={"tahmini_sure_dk": 30})

    r = auth_client.post(f"/api/work-orders/{wo['id']}/start")
    assert r.status_code == 200
    data = r.json()
    assert data["durum"] == "basladi"
    assert data["basladi_at"] is not None


def test_wo_pause_resume(auth_client, make_vessel_call):
    call = make_vessel_call()
    wo = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "tug", "baslik": "test", "vessel_call_id": call.id,
    }).json()
    auth_client.post(f"/api/work-orders/{wo['id']}/assign", json={})
    auth_client.post(f"/api/work-orders/{wo['id']}/start")

    # Pause
    r = auth_client.post(f"/api/work-orders/{wo['id']}/pause", json={"sebep": "yagmur"})
    assert r.status_code == 200
    assert r.json()["durum"] == "duraklatildi"

    # Resume
    r = auth_client.post(f"/api/work-orders/{wo['id']}/resume")
    assert r.status_code == 200
    assert r.json()["durum"] == "basladi"


def test_wo_complete(auth_client, make_vessel_call):
    call = make_vessel_call()
    wo = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "tug", "baslik": "test", "vessel_call_id": call.id,
    }).json()
    auth_client.post(f"/api/work-orders/{wo['id']}/assign", json={})
    auth_client.post(f"/api/work-orders/{wo['id']}/start")

    r = auth_client.post(f"/api/work-orders/{wo['id']}/complete", json={
        "miktar": 2.0,
        "birim": "saat",
        "birim_fiyat": 500.0,
        "tutar": 1000.0,
        "saha_notlari": "Tamamlandı",
    })
    assert r.status_code == 200
    data = r.json()
    assert data["durum"] == "tamamlandi"
    assert data["miktar"] == 2.0
    assert data["tutar"] == 1000.0


def test_wo_approve_creates_vessel_service(auth_client, make_vessel_call, db):
    """Onay sonrasi VesselService kaydi otomatik olusur (Faz 10c)."""
    from app.models import VesselService

    call = make_vessel_call()
    wo = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "pilot", "baslik": "test", "vessel_call_id": call.id,
    }).json()
    auth_client.post(f"/api/work-orders/{wo['id']}/assign", json={})
    auth_client.post(f"/api/work-orders/{wo['id']}/start")
    auth_client.post(f"/api/work-orders/{wo['id']}/complete", json={
        "miktar": 1.0, "tutar": 500.0, "para_birimi": "USD",
    })

    r = auth_client.post(f"/api/work-orders/{wo['id']}/approve")
    assert r.status_code == 200
    data = r.json()
    assert data["durum"] == "onaylandi"
    assert data["vessel_service_id"] is not None

    # VesselService gercekten olustu mu
    vs = db.query(VesselService).filter(VesselService.id == data["vessel_service_id"]).first()
    assert vs is not None
    assert vs.vessel_call_id == call.id
    assert vs.hizmet_tipi == "pilot"


def test_wo_invalid_state_transition_fails(auth_client, make_vessel_call):
    """Yeni acilan WO start edilemez (atandi olmali)."""
    call = make_vessel_call()
    wo = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "tug", "baslik": "test", "vessel_call_id": call.id,
    }).json()
    # acildi durumda direkt start denersek 400
    r = auth_client.post(f"/api/work-orders/{wo['id']}/start")
    assert r.status_code == 400


def test_wo_cancel(auth_client, make_vessel_call):
    """DELETE durumu iptal yapar (silmez)."""
    call = make_vessel_call()
    wo = auth_client.post("/api/work-orders", json={
        "hizmet_tipi": "tug", "baslik": "test", "vessel_call_id": call.id,
    }).json()
    r = auth_client.delete(f"/api/work-orders/{wo['id']}?sebep=yanlis acildi")
    assert r.status_code == 200

    # Kayit hala duruyor ama durum iptal
    r = auth_client.get(f"/api/work-orders/{wo['id']}")
    assert r.status_code == 200
    assert r.json()["durum"] == "iptal"


def test_wo_get_404(auth_client):
    r = auth_client.get("/api/work-orders/99999")
    assert r.status_code == 404
