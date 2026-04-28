"""Faz 2E — Reports kompakt smoke testler.

Kapsam:
  - GET /api/reports list — tüm raporlar görünür
  - Her rapor /run endpoint çalışır (boş veriyle bile)
  - Excel + CSV export çalışır
  - UI sayfaları yüklenir
"""

import pytest
from app.auth import hash_password


@pytest.fixture
def login(client, db):
    from app.models import User
    u = User(
        tenant_id=1, kullanici_adi="repuser",
        parola_hash=hash_password("test1234"), rol="admin", aktif=True,
    )
    db.add(u); db.flush()
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "repuser", "parola": "test1234",
    })
    assert r.status_code == 200
    return u


def test_list_reports(client, login):
    r = client.get("/api/reports")
    assert r.status_code == 200
    rs = r.json()
    assert len(rs) >= 14  # En az 14 rapor olmali
    keys = [x["key"] for x in rs]
    # Kritik raporlar
    for k in ["kasa-gunluk", "tahsilat", "tahakkuk", "yard-doluluk",
              "gate-hareket", "konteyner-listesi", "berth-kullanim",
              "gyt-istatistik", "cfs-istatistik", "sivi-operasyon",
              "talep-listesi", "puantor", "kullanici-aktivite", "sistem-olay"]:
        assert k in keys, f"Eksik rapor: {k}"


def test_kasa_gunluk_run(client, login):
    r = client.get("/api/reports/kasa-gunluk/run")
    assert r.status_code == 200
    d = r.json()
    assert d["key"] == "kasa-gunluk"
    assert "columns" in d and "rows" in d
    assert isinstance(d["columns"], list)
    assert "summary" in d


def test_tahsilat_with_date_range(client, login):
    r = client.get("/api/reports/tahsilat/run?tarih_basla=2026-01-01&tarih_bitti=2026-12-31")
    assert r.status_code == 200
    d = r.json()
    assert d["row_count"] >= 0


def test_yard_doluluk(client, login):
    r = client.get("/api/reports/yard-doluluk/run")
    assert r.status_code == 200
    d = r.json()
    assert d["title"].startswith("Yard Doluluk")


def test_gate_hareket(client, login):
    r = client.get("/api/reports/gate-hareket/run")
    assert r.status_code == 200
    assert "columns" in r.json()


def test_gyt_istatistik(client, login):
    r = client.get("/api/reports/gyt-istatistik/run")
    assert r.status_code == 200


def test_kullanici_aktivite(client, login):
    # Once bir ziyaret kaydet
    client.post("/api/usage/visit", json={"path": "/yard"})
    r = client.get("/api/reports/kullanici-aktivite/run")
    assert r.status_code == 200
    d = r.json()
    # En az 1 kullanici (login + visit)
    assert d["row_count"] >= 1


def test_invalid_report_404(client, login):
    r = client.get("/api/reports/nonexistent/run")
    assert r.status_code == 404


def test_excel_export(client, login):
    r = client.get("/api/reports/yard-doluluk/excel")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "yard-doluluk" in r.headers["content-disposition"]
    # XLSX magic bytes (PK ZIP)
    assert r.content[:2] == b"PK"


def test_csv_export(client, login):
    r = client.get("/api/reports/yard-doluluk/csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    # UTF-8 BOM
    assert r.content[:3] == b"\xef\xbb\xbf"


def test_reports_hub_page(client, login):
    r = client.get("/reports")
    assert r.status_code == 200
    assert "reportsList" in r.text


def test_report_view_page(client, login):
    r = client.get("/reports/yard-doluluk")
    assert r.status_code == 200
    assert "REPORT_KEY" in r.text and "yard-doluluk" in r.text


def test_old_yard_reports_redirect(client, login):
    r = client.get("/yard/raporlar", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/reports/yard-doluluk"
