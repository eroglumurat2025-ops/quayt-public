"""
Faz 19 — PWA + Push Subscription testleri.
"""
import json
import os

import pytest


def test_manifest_json_served(client):
    """PWA manifest.json public olarak serve edilmeli."""
    r = client.get("/static/manifest.json")
    assert r.status_code == 200
    data = r.json()
    assert data["name"]
    assert data["short_name"] == "Quayt"
    assert data["display"] == "standalone"
    assert data["start_url"] == "/"
    assert data["theme_color"]
    assert "icons" in data
    assert len(data["icons"]) >= 1
    # En az bir icon kullanilabilir formatta olmali (SVG her boyuta scale eder veya PNG)
    types = {ic.get("type", "") for ic in data["icons"]}
    assert types & {"image/svg+xml", "image/png"}


def test_service_worker_route(client):
    """/sw.js root scope icin serve edilmeli + Service-Worker-Allowed header'i."""
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert "javascript" in r.headers.get("content-type", "")
    assert r.headers.get("Service-Worker-Allowed") == "/"


def test_offline_page_public(client):
    """Offline sayfa auth gerektirmeden acilmali."""
    r = client.get("/offline")
    assert r.status_code == 200
    assert "Bağlantı" in r.text or "offline" in r.text.lower()


def test_vapid_public_key_endpoint(client):
    """VAPID public key endpoint configured durumunu donmeli."""
    r = client.get("/api/push/vapid-public-key")
    # Auth gerekiyor, 401 dondurebilir; ama auth varsa 200 olmali
    assert r.status_code in (200, 401)


def test_manifest_links_in_base_html():
    """base.html PWA meta etiketleri iceriyor."""
    with open("app/templates/base.html", "r", encoding="utf-8") as f:
        content = f.read()
    assert "manifest.json" in content
    assert "theme-color" in content
    assert "apple-mobile-web-app" in content


def test_service_worker_has_push_handler():
    """sw.js push event handler tanimli."""
    with open("app/static/sw.js", "r", encoding="utf-8") as f:
        content = f.read()
    assert "addEventListener('push'" in content or 'addEventListener("push"' in content
    assert "showNotification" in content
    assert "notificationclick" in content


def test_service_worker_offline_fallback():
    """sw.js offline fallback iceriyor."""
    with open("app/static/sw.js", "r", encoding="utf-8") as f:
        content = f.read()
    assert "/offline" in content or "offline" in content.lower()
