"""
Faz 20 — AI Predictions testleri.
"""
import pytest
from datetime import datetime, timedelta, timezone

from app.services.ai_predictions import (
    _haversine_nm, predict_eta, suggest_yard_slot,
    suggest_crane, detect_operation_anomalies, detect_inactive_customers,
)


def test_haversine_zero_distance():
    """Ayni nokta -> 0 mesafe."""
    assert _haversine_nm(40.0, 29.0, 40.0, 29.0) == 0


def test_haversine_known_distance():
    """Istanbul -> Izmit arasi yaklasik 50 NM."""
    # Istanbul: 41.0082, 28.9784  | Izmit: 40.7654, 29.9408
    nm = _haversine_nm(41.0082, 28.9784, 40.7654, 29.9408)
    # Yaklasik 45 NM bekleniyor
    assert 40 < nm < 55


def test_predict_eta_no_position(db):
    """Hic AIS pozisyonu yoksa error."""
    result = predict_eta(db, vessel_id=999999, target_lat=40.0, target_lon=29.0)
    assert "error" in result


def test_yard_suggest_basic(db):
    """Yard onerisi calisiyor (bos olabilir, ama hata vermesin)."""
    result = suggest_yard_slot(
        db,
        konteyner_no="TEST1234567",
        pod="HKHKG",
        iso_tip="22G1",
        agirlik_kg=15000,
        tenant_id=1,
    )
    # konteyner_no echo, suggestions list (bos olabilir)
    assert result["konteyner_no"] == "TEST1234567"
    assert "suggestions" in result
    assert isinstance(result["suggestions"], list)


def test_crane_suggest_no_cranes(db):
    """Hic vinc yoksa note dondurmeli."""
    result = suggest_crane(db, vessel_call_id=1, tenant_id=999)
    assert "suggestions" in result


def test_anomaly_no_data(db):
    """Az veri varsa anomaly tespit yapmamali."""
    result = detect_operation_anomalies(db, vessel_call_id=999999)
    assert "anomalies" in result
    assert result["anomalies"] == []


def test_inactive_customers_empty_tenant(db):
    """Bos tenant icin liste donmeli."""
    result = detect_inactive_customers(db, days=90, tenant_id=999)
    assert "inactive_customers" in result
    assert isinstance(result["inactive_customers"], list)
    assert "count" in result


def test_inactive_customers_threshold():
    """threshold_days response'ta var."""
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        result = detect_inactive_customers(db, days=60, tenant_id=1)
        assert result["threshold_days"] == 60
    finally:
        db.close()
