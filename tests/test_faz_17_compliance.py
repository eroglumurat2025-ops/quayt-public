"""
Faz 17 — Compliance (KVKK + ISO 27001 + ISPS) testleri.
"""
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.services.compliance import (
    cleanup_expired_records, export_user_data, anonymize_user,
    secret_rotation_status, isps_log_visitor, RETENTION_POLICY,
)


def test_retention_policy_defined():
    """Tum kritik tablolar icin retention policy tanimli."""
    required = ["page_visits", "email_logs", "event_logs",
                "gate_events", "container_events"]
    for table in required:
        assert table in RETENTION_POLICY
        assert RETENTION_POLICY[table] > 0


def test_retention_policy_kvkk_compliant():
    """KVKK ve VUK gereklilikleri:
       - Operasyonel: 6 ay (180 gun)
       - Audit: 1-5 yil
       - Mali: 10 yil
    """
    assert RETENTION_POLICY["page_visits"] >= 180  # KVKK Md.7 minimum
    assert RETENTION_POLICY["gate_events"] >= 1825  # 5 yil mali
    assert RETENTION_POLICY["container_events"] >= 1825


def test_cleanup_dry_run(db):
    """Dry run — kayit silmemeli, sadece sayim."""
    report = cleanup_expired_records(db, dry_run=True)
    # Tum tablolar raporda olmali
    for table in RETENTION_POLICY.keys():
        assert table in report
        assert "would_delete" in report[table] or "error" in report[table]
        # dry_run -> "deleted" yok
        assert "deleted" not in report[table]


def test_secret_rotation_unknown_when_not_set():
    """SECRET_ROTATION_LAST set edilmemisse status=unknown."""
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("SECRET_ROTATION_LAST", None)
        result = secret_rotation_status()
        assert result["status"] == "unknown"
        assert "target_days" in result


def test_secret_rotation_ok_when_recent():
    """Yakin zamanda donduruldu ise status=ok."""
    recent = datetime.now(timezone.utc).isoformat()
    with patch.dict(os.environ, {"SECRET_ROTATION_LAST": recent, "SECRET_ROTATION_DAYS": "90"}):
        result = secret_rotation_status()
        assert result["status"] == "ok"
        assert result["age_days"] == 0


def test_secret_rotation_needed_when_old():
    """Eski rotation -> status=rotation_needed."""
    old = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
    with patch.dict(os.environ, {"SECRET_ROTATION_LAST": old, "SECRET_ROTATION_DAYS": "90"}):
        result = secret_rotation_status()
        assert result["status"] == "rotation_needed"
        assert result["age_days"] >= 119
        assert result["days_until_rotation"] == 0


def test_export_user_data_unknown(db):
    """Olmayan user_id -> error."""
    result = export_user_data(db, 999999)
    assert "error" in result


def test_isps_log_visitor(db):
    """ISPS ziyaretci kayit log'a yazmali."""
    from app.models import EventLog
    result = isps_log_visitor(
        db,
        visitor_name="Test Ziyaretci",
        visitor_id_no="12345678901",
        purpose="Sorun cozme",
        company="Test A.S.",
        triggered_by="admin",
        tenant_id=1,
    )
    assert result["logged"] is True
    assert result["visitor_name"] == "Test Ziyaretci"

    # EventLog'a yazildi mi?
    log = (
        db.query(EventLog)
        .filter(EventLog.tip == "isps.visitor_check_in")
        .order_by(EventLog.id.desc())
        .first()
    )
    assert log is not None
    # ID maskelenmis mi?
    assert "123***" in log.mesaj
