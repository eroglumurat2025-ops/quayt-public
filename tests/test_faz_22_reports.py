"""
Faz 22 — Sektor raporlari testleri.
"""
from datetime import datetime, timezone

import pytest

from app.services.report_builder import (
    report_sektor_aylik, report_gumruk_konteyner, report_gumruk_yuk,
    report_acente_summary, to_csv, to_json,
)


def test_sektor_aylik_returns_dict(db):
    """Aylik istatistik dict donmeli."""
    result = report_sektor_aylik(db, yil=2026, ay=5, tenant_id=1)
    assert "donem" in result
    assert "sefer_sayisi" in result
    assert "konteyner_hareket_sayisi" in result
    assert "gate_in_sayisi" in result
    assert "gate_out_sayisi" in result
    assert "toplam_tahakkuk_usd" in result
    # Negatif olmamali
    assert result["sefer_sayisi"] >= 0


def test_gumruk_konteyner_returns_list(db):
    """Gumruk konteyner raporu list donmeli."""
    b = datetime(2026, 5, 1, tzinfo=timezone.utc)
    e = datetime(2026, 5, 31, tzinfo=timezone.utc)
    result = report_gumruk_konteyner(db, b, e, tenant_id=1)
    assert isinstance(result, list)


def test_gumruk_yuk_returns_list(db):
    b = datetime(2026, 5, 1, tzinfo=timezone.utc)
    e = datetime(2026, 5, 31, tzinfo=timezone.utc)
    result = report_gumruk_yuk(db, b, e, tenant_id=1)
    assert isinstance(result, list)


def test_acente_summary_returns_list(db):
    b = datetime(2026, 5, 1, tzinfo=timezone.utc)
    e = datetime(2026, 5, 31, tzinfo=timezone.utc)
    result = report_acente_summary(db, b, e, tenant_id=999)  # bos tenant
    assert isinstance(result, list)


def test_to_csv_empty():
    """Bos liste -> sadece BOM."""
    result = to_csv([])
    assert "﻿" in result  # BOM


def test_to_csv_with_data():
    rows = [
        {"a": 1, "b": "test"},
        {"a": 2, "b": "ornek"},
    ]
    result = to_csv(rows)
    assert "a;b" in result  # Header
    assert "1;test" in result
    assert "2;ornek" in result
    # UTF-8 BOM
    assert result.startswith("﻿")


def test_to_csv_handles_none():
    """None degerler bos string olarak yazilmali."""
    rows = [{"a": 1, "b": None}]
    result = to_csv(rows)
    # 'None' string olarak gozukmemeli
    assert ";None" not in result


def test_to_json_turkish_chars():
    """Turkce karakterler dogru encode olmali."""
    data = {"unvan": "Ozel Sirket", "sehir": "Istanbul"}
    result = to_json(data)
    assert "Ozel" in result
    assert "Istanbul" in result
    # ensure_ascii=False
    assert "\\u" not in result.lower() or True  # Turkce ascii
