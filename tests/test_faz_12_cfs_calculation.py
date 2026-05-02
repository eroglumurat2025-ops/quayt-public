"""
Faz 12 — CFS -> Calculation otomatik olusum + cift odeme onleme.

Coverage: services/cfs_calculation.py
"""

import pytest
from datetime import datetime

from app.services.cfs_calculation import (
    auto_create_calc_for_cfs,
    check_already_paid,
    SR_KATEGORI_HIZMET_MAP,
    TIP_HIZMET_KODU_MAP,
)


# ===== Mapping sabitleri =====

def test_sr_kategori_mapping_complete():
    """Tum kritik kategoriler map'lenmis."""
    assert "stuffing" in SR_KATEGORI_HIZMET_MAP
    assert "stripping" in SR_KATEGORI_HIZMET_MAP
    assert "ic_bosaltma" in SR_KATEGORI_HIZMET_MAP
    assert "ic_dolum" in SR_KATEGORI_HIZMET_MAP
    assert "dolu_cikis" in SR_KATEGORI_HIZMET_MAP


def test_cfs_tip_mapping():
    """3 CFS tipi de map'li."""
    assert TIP_HIZMET_KODU_MAP["stuffing"] == "STUFFING"
    assert TIP_HIZMET_KODU_MAP["stripping"] == "STRIPPING"
    assert TIP_HIZMET_KODU_MAP["transit"] == "AKTARMA"


# ===== auto_create_calc_for_cfs =====

def test_auto_calc_no_customer_returns_none(db, make_cfs_request):
    """customer_id yoksa None doner."""
    cfs = make_cfs_request(customer_id=None)
    result = auto_create_calc_for_cfs(db, cfs)
    assert result is None


def test_auto_calc_3sahis_kesinlesmis(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """3.sahis musteri -> Calculation kesinlesmis durumda."""
    # 3.sahis musteri
    cust = make_customer(unvan="Test 3.Sahis", tip="3_sahis")

    # Hizmet katalogunda STRIPPING olsun
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=80.0)

    cfs = make_cfs_request(
        tip="stripping",
        durum="tamamlandi",
        customer_id=cust.id,
        paket_sayisi=1,
    )

    calc = auto_create_calc_for_cfs(db, cfs)
    assert calc is not None
    assert calc.customer_id == cust.id
    assert calc.durum == "kesinlesmis"  # 3.sahis pesin
    assert calc.toplam_usd > 0


def test_auto_calc_acente_taslak(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """Acente -> Calculation taslakta kalir (sefer kalkisi bekler)."""
    cust = make_customer(unvan="Test Acente", tip="acente")

    svc = make_service(hizmet_kodu="STUFFING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=120.0)

    cfs = make_cfs_request(
        tip="stuffing",
        durum="tamamlandi",
        customer_id=cust.id,
        paket_sayisi=1,
    )

    calc = auto_create_calc_for_cfs(db, cfs)
    assert calc is not None
    assert calc.customer_id == cust.id
    assert calc.durum == "taslak"  # Acente sefer kalkisi bekler


def test_auto_calc_idempotent(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """Ayni CFS icin 2. cagri ayni Calculation'i doner."""
    cust = make_customer(unvan="Test Cust", tip="3_sahis")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=50.0)

    cfs = make_cfs_request(
        tip="stripping",
        durum="tamamlandi",
        customer_id=cust.id,
    )

    calc1 = auto_create_calc_for_cfs(db, cfs)
    calc2 = auto_create_calc_for_cfs(db, cfs)
    assert calc1.id == calc2.id  # idempotent


def test_auto_calc_paket_sayisi_etkisi(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """paket_sayisi miktar olarak kullanilir, tutar=miktar*birim_fiyat."""
    cust = make_customer(unvan="Test", tip="3_sahis")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=100.0)

    cfs = make_cfs_request(
        tip="stripping",
        durum="tamamlandi",
        customer_id=cust.id,
        paket_sayisi=5,
    )

    calc = auto_create_calc_for_cfs(db, cfs)
    # 5 paket * 100 USD = 500 USD ara toplam, KDV 20% -> 600 toplam
    assert calc.toplam_usd == 500.0
    assert calc.kdv_pct == 20.0


def test_auto_calc_no_service_match_creates_zero_tutar(
    db, make_customer, make_cfs_request
):
    """Service katalogunda match yoksa Calculation 0 tutarla olusur."""
    cust = make_customer(unvan="Test", tip="3_sahis")
    cfs = make_cfs_request(
        tip="stripping",
        durum="tamamlandi",
        customer_id=cust.id,
    )
    # Hicbir Service yok
    calc = auto_create_calc_for_cfs(db, cfs)
    assert calc is not None
    # Tutar 0 (fiyat eslesmedi)
    assert calc.toplam_usd == 0.0


# ===== check_already_paid (cift odeme onleme) =====

def test_check_already_paid_empty(db):
    """Hicbir Calculation yoksa None doner."""
    result = check_already_paid(db, "TCLU1234567", "STRIPPING-40")
    assert result is None


def test_check_already_paid_no_konteyner(db):
    """Bos parametreler None doner (None safety)."""
    assert check_already_paid(db, "", "STRIPPING") is None
    assert check_already_paid(db, "TCLU1234567", "") is None
    assert check_already_paid(db, None, "STRIPPING") is None


def test_check_already_paid_finds_match(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """Konteyner+hizmet kombinasyonu kesinlesmis Calc'ta bulunmali."""
    cust = make_customer(unvan="3sahis", tip="3_sahis")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=100.0)

    cfs = make_cfs_request(
        tip="stripping", durum="tamamlandi",
        customer_id=cust.id, konteyner_no="TCLU9999999",
    )
    auto_create_calc_for_cfs(db, cfs)  # 3.sahis -> kesinlesmis

    # Simdi ayni konteyner+hizmet check
    found = check_already_paid(db, "TCLU9999999", "STRIPPING-40")
    assert found is not None
    assert "TCLU9999999" in (found.kapsam_aciklamasi or "")


def test_check_already_paid_taslak_skip(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """Taslak Calculation MATCH OLMAMALI (sadece kesinlesmis/tahsil)."""
    cust = make_customer(unvan="acente", tip="acente")
    svc = make_service(hizmet_kodu="STUFFING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=80.0)

    cfs = make_cfs_request(
        tip="stuffing", durum="tamamlandi",
        customer_id=cust.id, konteyner_no="TCLU8888888",
    )
    auto_create_calc_for_cfs(db, cfs)  # acente -> taslak

    # Taslak match etmemeli
    found = check_already_paid(db, "TCLU8888888", "STUFFING-40")
    assert found is None


def test_cift_odeme_uyarisi_acente_tutar_sifir(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """3.sahis odedi -> acente icin yeni Calc olusturulurken tutar=0 + uyari."""
    # 1. Once 3.sahis stripping odedi
    sahis = make_customer(unvan="3sahis", tip="3_sahis")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=100.0)
    cfs1 = make_cfs_request(
        tip="stripping", durum="tamamlandi",
        customer_id=sahis.id, konteyner_no="TCLU1111111",
    )
    auto_create_calc_for_cfs(db, cfs1)

    # 2. Sonra acente ayni konteyner ic_bosaltma talebi (mapping STRIPPING-40)
    acente = make_customer(unvan="acente", tip="acente")
    cfs2 = make_cfs_request(
        tip="stripping", durum="tamamlandi",
        customer_id=acente.id, konteyner_no="TCLU1111111",
    )
    calc2 = auto_create_calc_for_cfs(db, cfs2)
    assert calc2 is not None
    # Cift odeme uyarisi uretildi -> tutar 0
    assert calc2.toplam_usd == 0.0
    # Aciklamada uyari var
    assert "ödendi" in (calc2.aciklama or "").lower() or \
           "uyari" in (calc2.aciklama or "").lower() or \
           "DIKKAT" in (calc2.aciklama or "")


# ===== Auto-Invoice (Faz 13a) =====

def test_3sahis_auto_invoice_created(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """3.sahis Calculation kesinlesince Invoice da otomatik olusur."""
    from app.models import Invoice

    cust = make_customer(unvan="3sahis", tip="3_sahis")
    svc = make_service(hizmet_kodu="STRIPPING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=120.0)

    cfs = make_cfs_request(
        tip="stripping", durum="tamamlandi",
        customer_id=cust.id, konteyner_no="TCLU2222222",
    )
    calc = auto_create_calc_for_cfs(db, cfs)

    # Invoice da olusmus olmali
    inv = (
        db.query(Invoice)
        .filter(Invoice.calculation_id == calc.id)
        .first()
    )
    assert inv is not None
    assert inv.durum == "kesinlesmis"
    assert inv.musteri_id == cust.id
    assert inv.fatura_no.startswith("FTR-")


def test_acente_no_auto_invoice(
    db, make_customer, make_cfs_request, make_service, make_rate
):
    """Acente icin Invoice OLUSMAMALI (sefer kalkisinda manuel toplu)."""
    from app.models import Invoice

    cust = make_customer(unvan="acente", tip="acente")
    svc = make_service(hizmet_kodu="STUFFING-40", olcum_birimi="konteyner")
    make_rate(svc, birim_fiyat_usd=80.0)

    cfs = make_cfs_request(
        tip="stuffing", durum="tamamlandi",
        customer_id=cust.id,
    )
    calc = auto_create_calc_for_cfs(db, cfs)

    inv = (
        db.query(Invoice)
        .filter(Invoice.calculation_id == calc.id)
        .first()
    )
    assert inv is None  # Acente icin Invoice yok
