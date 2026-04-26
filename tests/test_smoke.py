"""
Smoke testler — temel sanity check.
Bu testler geçmiyorsa derin sorun var demektir.
"""


def test_health_endpoint(client):
    """Health endpoint çalışıyor mu?"""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app"] == "Quayt"


def test_login_page_public(client):
    """Login sayfası login olmadan açılabilmeli."""
    response = client.get("/login")
    assert response.status_code == 200
    assert "Quayt" in response.text


def test_protected_page_redirects_to_login(client):
    """Login değilken korunan sayfa /login'e yönlendirmeli."""
    response = client.get("/customers", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/login"


def test_protected_api_returns_401(client):
    """Login değilken API 401 dönmeli."""
    response = client.get("/api/auth/me")
    assert response.status_code == 401


def test_database_connection(db):
    """DB bağlantısı çalışıyor mu?"""
    from sqlalchemy import text
    result = db.execute(text("SELECT 1")).scalar()
    assert result == 1
