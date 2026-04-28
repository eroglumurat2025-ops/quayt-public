"""Faz 3 — AI kompakt smoke testler.

Kapsam:
  - AI status endpoint
  - Co-Pilot mock chat (anahtar kelimeler)
  - AIS pozisyon (mock)
  - Predictive ETA / Yard / Gate
  - OCR konteyner / plaka / mühür (mock)
  - UI sayfaları
"""

import io
import pytest
from app.auth import hash_password


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="aiuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "aiuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


# ============================================================
# Status
# ============================================================


def test_ai_status(client, login):
    r = client.get("/api/ai/status")
    assert r.status_code == 200
    s = r.json()
    assert "llm" in s and "ais" in s and "ocr" in s
    # Mock mode (env'de key yok)
    assert s["llm"]["provider"] == "mock"
    assert s["ais"]["provider"] == "mock"


# ============================================================
# Co-Pilot
# ============================================================


def test_copilot_mock_yard(client, login):
    """Mock co-pilot 'yard' kelimesini tanır."""
    r = client.post("/api/ai/copilot/chat", json={"mesaj": "Yard durumu nedir?"})
    assert r.status_code == 200
    d = r.json()
    assert d["mock"] is True
    assert "Yard" in d["yanit"] or "yard" in d["yanit"]
    # Tool çağrısı yapıldı
    assert any(t["tool"] == "get_yard_summary" for t in d["tool_calls"])


def test_copilot_mock_gate(client, login):
    r = client.post("/api/ai/copilot/chat", json={"mesaj": "Bugün gate'den kaç giriş oldu?"})
    assert r.status_code == 200
    d = r.json()
    assert d["mock"] is True
    assert any(t["tool"] == "get_gate_summary" for t in d["tool_calls"])


def test_copilot_mock_finance(client, login):
    r = client.post("/api/ai/copilot/chat", json={"mesaj": "Tahsilat özeti"})
    assert r.status_code == 200
    d = r.json()
    assert any(t["tool"] == "get_finance_summary" for t in d["tool_calls"])


def test_copilot_container_pattern(client, login):
    r = client.post("/api/ai/copilot/chat", json={
        "mesaj": "MAEU1234567 nerede?",
    })
    assert r.status_code == 200
    d = r.json()
    # Konteyner pattern eşleşti, tool çağrıldı
    assert any(t["tool"] == "get_container_status" for t in d["tool_calls"])


def test_copilot_unknown_query(client, login):
    """Tanınmayan mesaj — fallback yardım."""
    r = client.post("/api/ai/copilot/chat", json={"mesaj": "merhaba dünya"})
    assert r.status_code == 200
    d = r.json()
    assert d["mock"] is True
    assert len(d["yanit"]) > 0


# ============================================================
# AIS
# ============================================================


def test_ais_position_mock(client, login):
    r = client.get("/api/ai/ais/9999999")
    assert r.status_code == 200
    p = r.json()
    assert p["imo"] == 9999999
    assert -90 <= p["lat"] <= 90
    assert -180 <= p["lon"] <= 180
    assert p["sog"] >= 0


def test_ais_all_active(client, login):
    """BerthAllocation boş -> empty list."""
    r = client.get("/api/ai/ais")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ============================================================
# Predictive
# ============================================================


def test_predictive_eta(client, login):
    r = client.get("/api/ai/predictive/eta/9999999?port=ALSANCAK")
    assert r.status_code == 200
    d = r.json()
    assert d["imo"] == 9999999
    assert d["mesafe_km"] >= 0
    assert "tahmini_varis" in d


def test_predictive_eta_invalid_port(client, login):
    r = client.get("/api/ai/predictive/eta/9999999?port=BILINMEYEN")
    assert r.status_code == 200
    assert "hata" in r.json()


def test_predictive_yard(client, login):
    r = client.get("/api/ai/predictive/yard?hours=24")
    assert r.status_code == 200
    d = r.json()
    assert "guncel_dolu" in d and "tahmini_dolu" in d


def test_predictive_gate(client, login):
    r = client.get("/api/ai/predictive/gate?hours=4")
    assert r.status_code == 200
    d = r.json()
    assert "beklenen_hareket" in d


# ============================================================
# OCR
# ============================================================


def _fake_image_bytes(seed: int = 1) -> bytes:
    """Test için sahte image bytes (deterministic)."""
    return bytes([seed % 256] * 1024)


def test_ocr_container_mock(client, login):
    img = _fake_image_bytes(42)
    r = client.post(
        "/api/ai/ocr/container",
        files={"file": ("test.jpg", io.BytesIO(img), "image/jpeg")},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["mock"] is True
    assert d["konteyner_no"] is not None
    # ISO 6346 format
    assert len(d["konteyner_no"]) == 11
    assert d["konteyner_no"][:4].isalpha()


def test_ocr_container_deterministic(client, login):
    """Aynı image -> aynı sonuç."""
    img = _fake_image_bytes(99)
    r1 = client.post("/api/ai/ocr/container", files={"file": ("a.jpg", io.BytesIO(img), "image/jpeg")})
    r2 = client.post("/api/ai/ocr/container", files={"file": ("b.jpg", io.BytesIO(img), "image/jpeg")})
    assert r1.json()["konteyner_no"] == r2.json()["konteyner_no"]


def test_ocr_plate_mock(client, login):
    img = _fake_image_bytes(50)
    r = client.post(
        "/api/ai/ocr/plate",
        files={"file": ("plate.jpg", io.BytesIO(img), "image/jpeg")},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["mock"] is True
    assert d["plaka"] is not None


def test_ocr_seal_mock(client, login):
    img = _fake_image_bytes(75)
    r = client.post(
        "/api/ai/ocr/seal",
        files={"file": ("seal.jpg", io.BytesIO(img), "image/jpeg")},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["mock"] is True
    assert d["muhur_no"] is not None


# ============================================================
# UI
# ============================================================


def test_ai_hub_page(client, login):
    r = client.get("/ai")
    assert r.status_code == 200
    assert "aiStatus" in r.text
    assert "Co-Pilot" in r.text


def test_ai_copilot_page(client, login):
    r = client.get("/ai/copilot")
    assert r.status_code == 200
    assert "cpMsgs" in r.text
    assert "/api/ai/copilot/chat" in r.text
