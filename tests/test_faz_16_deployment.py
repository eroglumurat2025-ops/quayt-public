"""
Faz 16 — Kontrollu Deploy testleri.

Maintenance mode + pending update + apply akisinin testi.
"""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from app.services.maintenance import (
    is_maintenance_active, enable_maintenance, disable_maintenance,
    get_maintenance_info, is_path_excluded,
)


@pytest.fixture
def tmp_maintenance_file(monkeypatch):
    """Her test bagimsiz maintenance dosyasi kullansin."""
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "MAINTENANCE")
    monkeypatch.setattr("app.services.maintenance.MAINTENANCE_FILE", path)
    yield path
    # Cleanup
    if os.path.exists(path):
        os.remove(path)


# ============ Maintenance mode altyapisi ============


def test_maintenance_inactive_by_default(tmp_maintenance_file):
    assert is_maintenance_active() is False
    assert get_maintenance_info() is None


def test_enable_maintenance(tmp_maintenance_file):
    info = enable_maintenance(reason="Test", eta_seconds=30, triggered_by="alice")
    assert is_maintenance_active() is True
    assert info["reason"] == "Test"
    assert info["eta_seconds"] == 30
    assert info["triggered_by"] == "alice"


def test_get_maintenance_info_includes_remaining(tmp_maintenance_file):
    enable_maintenance(reason="Test", eta_seconds=60)
    info = get_maintenance_info()
    assert info is not None
    assert info["reason"] == "Test"
    assert "remaining_seconds" in info
    assert "elapsed_seconds" in info
    # Az once acildi, kalan ~60 olmali
    assert info["remaining_seconds"] <= 60
    assert info["remaining_seconds"] >= 55


def test_disable_maintenance(tmp_maintenance_file):
    enable_maintenance(reason="Test", eta_seconds=30)
    assert disable_maintenance() is True
    assert is_maintenance_active() is False
    # Ikinci sefer False (zaten yok)
    assert disable_maintenance() is False


def test_path_excluded_health():
    assert is_path_excluded("/health") is True
    assert is_path_excluded("/health/ready") is True
    assert is_path_excluded("/health/cache") is True


def test_path_excluded_static():
    assert is_path_excluded("/static/css/style.css") is True
    assert is_path_excluded("/static/js/app.js") is True


def test_path_excluded_admin_system_update():
    assert is_path_excluded("/api/admin/system-update") is True
    assert is_path_excluded("/api/admin/system-update/status") is True
    assert is_path_excluded("/admin/system-update") is True


def test_path_excluded_maintenance_page():
    assert is_path_excluded("/maintenance") is True


def test_path_not_excluded_normal():
    assert is_path_excluded("/dashboard") is False
    assert is_path_excluded("/api/customers") is False
    assert is_path_excluded("/cfs") is False


# ============ Maintenance middleware integration ============


def test_health_works_during_maintenance(client, tmp_maintenance_file):
    """Bakim modunda /health gene 200 dondurmeli."""
    enable_maintenance(reason="Test", eta_seconds=30)
    try:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
    finally:
        disable_maintenance()


def test_api_returns_503_during_maintenance(client, tmp_maintenance_file):
    """Bakim modunda API endpoint'leri 503 dondurmeli."""
    enable_maintenance(reason="Test guncelleme", eta_seconds=30)
    try:
        # /api/auth/me normalde 401 doner ama bakimda 503
        r = client.get("/api/customers")
        assert r.status_code == 503
        body = r.json()
        assert "maintenance" in body
        assert body["maintenance"]["reason"] == "Test guncelleme"
        assert "Retry-After" in r.headers
    finally:
        disable_maintenance()


def test_maintenance_status_endpoint_public(client, tmp_maintenance_file):
    """Maintenance-status endpoint auth gerektirmeden bakim durumunu donmeli."""
    # Once bakim kapali
    r = client.get("/api/admin/system-update/maintenance-status")
    assert r.status_code == 200
    assert r.json()["active"] is False

    # Bakim ac
    enable_maintenance(reason="Polling test", eta_seconds=30)
    try:
        r = client.get("/api/admin/system-update/maintenance-status")
        assert r.status_code == 200
        body = r.json()
        assert body["active"] is True
        assert body["info"]["reason"] == "Polling test"
    finally:
        disable_maintenance()


def test_page_redirects_to_maintenance(client, tmp_maintenance_file):
    """Bakim modunda HTML sayfa istekleri /maintenance'a redirect olmali."""
    enable_maintenance(reason="Test", eta_seconds=30)
    try:
        r = client.get("/dashboard", follow_redirects=False)
        assert r.status_code == 302
        assert r.headers["location"] == "/maintenance"
    finally:
        disable_maintenance()


def test_maintenance_page_renders(client, tmp_maintenance_file):
    """/maintenance sayfasi acilabilmeli (auth gerekmesin)."""
    enable_maintenance(reason="Yeni surum", eta_seconds=45)
    try:
        r = client.get("/maintenance")
        assert r.status_code == 200
        assert "Yeni surum" in r.text or "Sistem Güncellemesi" in r.text
    finally:
        disable_maintenance()
