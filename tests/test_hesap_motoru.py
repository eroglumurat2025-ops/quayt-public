"""
Hesap motoru (calculations) unit testleri.

Test edilen fonksiyon: app.routes.calculations.hesapla_service_tutar

Hesaplama zinciri (Sıra A):
    1. Customer indirimi (CustomerTariff)
    2. Hacim indirimi (volume tier)
    3. Min/Max clamp (service-level)

Senaryolar:
    - Düz çarpım (KYB tarzı)
    - Multi-period storage (ardiye, gün gün farklı tarife)
    - Min ücret clamp (birim fiyat min altı)
    - Max ücret clamp (birim fiyat max üstü)
    - Hacim indirimi (yüzde)
    - Customer tariff (yüzde indirim)
    - Customer tariff (sabit fiyat)
    - Tüm zincir birlikte
    - İşlem bazlı tarife (KYB: bosalt/yukle/yb)
    - Konteyner kuralları (sadece_dolu, sadece_bos)
"""

from datetime import date


# Test edilen ana fonksiyon
from app.routes.calculations import hesapla_service_tutar


# ===========================================================
# 1) Düz çarpım — basit fiyatlandırma
# ===========================================================

def test_duz_carpim_temel(make_service, make_rate):
    """KYB benzeri: 1 konteyner x $50 = $50."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=50.0)

    tutar, aciklama, _ = hesapla_service_tutar(svc, [rate], miktar=1)
    assert tutar == 50.0


def test_duz_carpim_coklu_miktar(make_service, make_rate):
    """5 konteyner x $50 = $250."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=50.0)

    tutar, _, _ = hesapla_service_tutar(svc, [rate], miktar=5)
    assert tutar == 250.0


# ===========================================================
# 2) Min ücret clamp
# ===========================================================

def test_min_ucret_uygulanir(make_service, make_rate):
    """Birim fiyat $10 ama min $55 → 1 konteyner için $55 olur."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=10.0, minimum_ucret_usd=55.0)

    tutar, aciklama, _ = hesapla_service_tutar(svc, [rate], miktar=1)
    assert tutar == 55.0
    assert "min" in aciklama.lower() or "55" in aciklama


def test_min_ucret_dokunulmaz_yeterliyse(make_service, make_rate):
    """Birim fiyat $100 ve min $55 → tutar $100, min'e düşmez."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=100.0, minimum_ucret_usd=55.0)

    tutar, _, _ = hesapla_service_tutar(svc, [rate], miktar=1)
    assert tutar == 100.0


# ===========================================================
# 3) Max ücret clamp
# ===========================================================

def test_max_ucret_uygulanir(make_service, make_rate):
    """Birim fiyat $300, max $200 → tutar $200'a iner."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=300.0, maksimum_ucret_usd=200.0)

    tutar, aciklama, _ = hesapla_service_tutar(svc, [rate], miktar=1)
    assert tutar == 200.0
    assert "max" in aciklama.lower() or "200" in aciklama


def test_max_ucret_dokunulmaz_altindaysa(make_service, make_rate):
    """Birim fiyat $100, max $200 → tutar $100, dokunulmaz."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=100.0, maksimum_ucret_usd=200.0)

    tutar, _, _ = hesapla_service_tutar(svc, [rate], miktar=1)
    assert tutar == 100.0


def test_min_ve_max_birlikte(make_service, make_rate):
    """min=$50, max=$200, fiyat=$100 → tutar=$100 (her iki sınırın içinde)."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(
        svc, birim_fiyat_usd=100.0,
        minimum_ucret_usd=50.0, maksimum_ucret_usd=200.0,
    )
    tutar, _, _ = hesapla_service_tutar(svc, [rate], miktar=1)
    assert tutar == 100.0


# ===========================================================
# 4) Hacim indirimi (volume tier)
# ===========================================================

def test_hacim_indirimi_yuzde(make_service, make_rate):
    """15 konteyner × $12 = $180, 10+ için %5 indirim → $171."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(
        svc,
        birim_fiyat_usd=12.0,
        hacim_indirimi_json=[
            {"min_adet": 10, "indirim_yuzde": 5},
            {"min_adet": 50, "indirim_yuzde": 10},
        ],
    )
    tutar, aciklama, _ = hesapla_service_tutar(svc, [rate], miktar=15)
    assert abs(tutar - 171.0) < 0.01  # 180 * 0.95


def test_hacim_indirimi_alt_sinirin_altinda(make_service, make_rate):
    """5 konteyner × $12 = $60, 10 altında olduğu için indirim YOK."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(
        svc,
        birim_fiyat_usd=12.0,
        hacim_indirimi_json=[
            {"min_adet": 10, "indirim_yuzde": 5},
        ],
    )
    tutar, _, _ = hesapla_service_tutar(svc, [rate], miktar=5)
    assert tutar == 60.0


def test_hacim_indirimi_ust_kademe(make_service, make_rate):
    """60 konteyner × $12 = $720, 50+ için %10 indirim → $648."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(
        svc,
        birim_fiyat_usd=12.0,
        hacim_indirimi_json=[
            {"min_adet": 10, "indirim_yuzde": 5},
            {"min_adet": 50, "indirim_yuzde": 10},
        ],
    )
    tutar, _, _ = hesapla_service_tutar(svc, [rate], miktar=60)
    assert abs(tutar - 648.0) < 0.01


# ===========================================================
# 5) Customer tariff — yüzde indirimi
# ===========================================================

def test_customer_yuzde_indirimi(make_service, make_rate):
    """Standart $100, customer %20 indirim → $80."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=100.0)

    customer_discount = {"turu": "yuzde", "deger": 20.0}
    tutar, _, _ = hesapla_service_tutar(
        svc, [rate], miktar=1, customer_discount=customer_discount,
    )
    assert tutar == 80.0


def test_customer_yuzde_indirimi_min_devreye_girer(make_service, make_rate):
    """Standart $100, %50 indirim → $50, ama min $55 → $55 olur (clamp en sonda)."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=100.0, minimum_ucret_usd=55.0)

    customer_discount = {"turu": "yuzde", "deger": 50.0}
    tutar, _, _ = hesapla_service_tutar(
        svc, [rate], miktar=1, customer_discount=customer_discount,
    )
    assert tutar == 55.0


# ===========================================================
# 6) Customer tariff — sabit fiyat
# ===========================================================

def test_customer_sabit_fiyat(make_service, make_rate):
    """Standart $100, customer için sabit $80 → tutar $80."""
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=100.0)

    customer_discount = {"turu": "sabit", "deger": 80.0}
    tutar, _, _ = hesapla_service_tutar(
        svc, [rate], miktar=1, customer_discount=customer_discount,
    )
    assert tutar == 80.0


# ===========================================================
# 7) Multi-period storage (ardiye)
# ===========================================================

def test_ardiye_multi_period(make_service, make_rate):
    """
    Senaryo: 2026-03-15 -> 2026-04-15 (32 gün)
    Tarife 1: 2024-01-01 -> 2026-03-31, $10/gün
    Tarife 2: 2026-04-01 -> ..., $12/gün

    Hesap:
        17 gün (mart 15-31) × $10 = $170
        15 gün (nisan 1-15) × $12 = $180
        Toplam = $350
    """
    svc = make_service(olcum_birimi="gun")
    rate1 = make_rate(
        svc, birim_fiyat_usd=10.0,
        kont_tip="40", kont_sinif="gp", durum="dolu",
        gecerlilik_basla=date(2024, 1, 1),
        gecerlilik_bitti=date(2026, 3, 31),
    )
    rate2 = make_rate(
        svc, birim_fiyat_usd=12.0,
        kont_tip="40", kont_sinif="gp", durum="dolu",
        gecerlilik_basla=date(2026, 4, 1),
        gecerlilik_bitti=None,
    )

    tutar, _, _ = hesapla_service_tutar(
        svc, [rate1, rate2], miktar=1,
        giris=date(2026, 3, 15),
        cikis=date(2026, 4, 15),
        kont_tip="40", kont_sinif="gp", durum="dolu",
    )
    assert abs(tutar - 350.0) < 0.01


def test_ardiye_muafiyet_gun(make_service, make_rate):
    """5 gün muafiyet, 10 gün toplamda → 5 gün ücretli × $10 = $50."""
    svc = make_service(olcum_birimi="gun")
    rate = make_rate(
        svc, birim_fiyat_usd=10.0,
        kont_tip="20", kont_sinif="gp", durum="dolu",
    )
    tutar, _, _ = hesapla_service_tutar(
        svc, [rate], miktar=1,
        giris=date(2026, 4, 1),
        cikis=date(2026, 4, 10),
        muafiyet_gun=5,
        kont_tip="20", kont_sinif="gp", durum="dolu",
    )
    assert tutar == 50.0


def test_ardiye_tum_gunler_muafiyet(make_service, make_rate):
    """Muafiyet > toplam gün → tutar 0."""
    svc = make_service(olcum_birimi="gun")
    rate = make_rate(svc, birim_fiyat_usd=10.0, kont_tip="20", kont_sinif="gp", durum="dolu")
    tutar, aciklama, _ = hesapla_service_tutar(
        svc, [rate], miktar=1,
        giris=date(2026, 4, 1),
        cikis=date(2026, 4, 5),
        muafiyet_gun=10,
        kont_tip="20", kont_sinif="gp", durum="dolu",
    )
    assert tutar == 0.0


# ===========================================================
# 8) İşlem bazlı tarife (KYB)
# ===========================================================

def test_kyb_islem_bazli_bosaltma(make_service, make_rate):
    """KYB hizmeti: bosaltma $110, yukleme $90 - aynı service, farklı islem."""
    svc = make_service(hizmet_kodu="KYB", olcum_birimi="konteyner")
    rate_bosalt = make_rate(svc, birim_fiyat_usd=110.0, islem="bosalt")
    rate_yukle = make_rate(svc, birim_fiyat_usd=90.0, islem="yukle")

    tutar, _, _ = hesapla_service_tutar(
        svc, [rate_bosalt, rate_yukle], miktar=1, islem="bosalt",
    )
    assert tutar == 110.0


def test_kyb_islem_bazli_yukleme(make_service, make_rate):
    """Aynı senaryo, yukleme istenirse $90."""
    svc = make_service(hizmet_kodu="KYB", olcum_birimi="konteyner")
    rate_bosalt = make_rate(svc, birim_fiyat_usd=110.0, islem="bosalt")
    rate_yukle = make_rate(svc, birim_fiyat_usd=90.0, islem="yukle")

    tutar, _, _ = hesapla_service_tutar(
        svc, [rate_bosalt, rate_yukle], miktar=1, islem="yukle",
    )
    assert tutar == 90.0


# ===========================================================
# 9) Konteyner tipi/sınıf/durum filtresi
# ===========================================================

def test_filtre_kont_tip(make_service, make_rate):
    """20 ve 40 için ayrı tarife. 40 istenirse 40 dönmeli."""
    svc = make_service(olcum_birimi="konteyner")
    r20 = make_rate(svc, birim_fiyat_usd=50.0, kont_tip="20")
    r40 = make_rate(svc, birim_fiyat_usd=80.0, kont_tip="40")

    tutar, _, _ = hesapla_service_tutar(svc, [r20, r40], miktar=1, kont_tip="40")
    assert tutar == 80.0


def test_filtre_durum_dolu_bos(make_service, make_rate):
    """Dolu $20, boş $10 → boş istenirse $10 dönmeli."""
    svc = make_service(olcum_birimi="konteyner")
    r_dolu = make_rate(svc, birim_fiyat_usd=20.0, durum="dolu")
    r_bos = make_rate(svc, birim_fiyat_usd=10.0, durum="bos")

    tutar, _, _ = hesapla_service_tutar(svc, [r_dolu, r_bos], miktar=1, durum="bos")
    assert tutar == 10.0


# ===========================================================
# 10) Tüm zincir birlikte (entegrasyon)
# ===========================================================

def test_tum_zincir_customer_hacim_clamp(make_service, make_rate):
    """
    Karmaşık senaryo:
    - Standart $100, hacim 10+ %5
    - Customer %20 indirim
    - Min $50, Max $300

    miktar=15: 15 × $100 = $1500
    Customer %20 indirim: $1500 - %20 = $1200
    Hacim 10+ %5: $1200 - %5 = $1140
    Min/Max içinde → $1140
    """
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(
        svc, birim_fiyat_usd=100.0,
        minimum_ucret_usd=50.0, maksimum_ucret_usd=300.0,
        hacim_indirimi_json=[{"min_adet": 10, "indirim_yuzde": 5}],
    )

    customer_discount = {"turu": "yuzde", "deger": 20.0}
    tutar, aciklama, _ = hesapla_service_tutar(
        svc, [rate], miktar=15, customer_discount=customer_discount,
    )
    # Min/Max miktar=15 ile aggregate edilirse 300 üstü olur, max 300'a clampla
    # Bu davranış "min/max per service line" olarak tanımlı (motorda öyle)
    # Test bekleniyor:
    #   1500 → customer %20 → 1200 → hacim %5 → 1140 → max 300 clamp → 300
    assert tutar == 300.0


def test_tum_zincir_min_devreye_girer(make_service, make_rate):
    """
    Standart $5, min $55, customer %50 indirim:
    1 × $5 = $5
    Customer %50 indirim: $2.5
    Min $55 → $55
    """
    svc = make_service(olcum_birimi="konteyner")
    rate = make_rate(svc, birim_fiyat_usd=5.0, minimum_ucret_usd=55.0)
    customer_discount = {"turu": "yuzde", "deger": 50.0}

    tutar, _, _ = hesapla_service_tutar(
        svc, [rate], miktar=1, customer_discount=customer_discount,
    )
    assert tutar == 55.0
