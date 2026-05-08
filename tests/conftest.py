"""
Quayt - Test Configuration (pytest fixtures)

Bu dosya pytest'in otomatik bulduğu özel bir dosya.
İçindeki @pytest.fixture'lar tüm testlere otomatik ulaşır.

Strateji:
    - Test DB ayrı: postgresql://quayt_user:quayt2026@localhost:5432/quayt_test
    - Her test öncesi tablolar oluşturulur (ilk run'da)
    - Her test ayrı bir transaction içinde çalışır, sonunda rollback edilir
      → testler birbirine sızmaz, DB her test arası temiz kalır
    - FastAPI TestClient gerçek HTTP istekleri yapar (mock değil)

Kullanım:
    @pytest.fixture'ları parametre olarak alın:
        def test_login(client, db):
            response = client.post("/api/auth/login", ...)
            assert response.status_code == 200
"""

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from fastapi.testclient import TestClient


# Test DB URL — environment'tan alabiliriz, default test DB
TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql://quayt_user:quayt2026@localhost:5432/quayt_test",
)

# Proje kökünü Python path'ine ekle ki app.* import edilebilsin
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# ÖNEMLİ: app modüllerini import etmeden önce DATABASE_URL'i değiştir.
# Bu sayede app.config import edildiğinde test DB'ye bağlanır.
os.environ["DATABASE_URL"] = TEST_DB_URL

# Test ortaminda rate limit devre disi (testler hizli sira ile request yapiyor)
os.environ["RATE_LIMIT_ENABLED"] = "false"

# Test ortaminda 2FA zorunlulugu kapali — fixture user'lar totp_enabled=False
# kuruyor; production middleware kontrol icin true (default), test icin false.
os.environ["TOTP_REQUIRED"] = "false"

# Test ortaminda auth hardening (user.aktif + token_version DB kontrolu) kapali.
# Test fixture'i TestSessionLocal kullanir, middleware ise SessionLocal — iki
# ayri session, transaction rollback nedeniyle middleware user'i goremez.
# Bu kontroller production'da aktif (default true).
os.environ["AUTH_HARDENING"] = "false"

# Şimdi app modülleri test DB ile gelir
from app.database import Base, get_db
from app.main import app


# Test engine — modül seviyesinde tek instance
test_engine = create_engine(TEST_DB_URL)
TestSessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)


@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """
    Test session başında tüm tabloları oluştur (yoksa).
    Session sonunda tabloları siler (temiz çıkış).
    """
    # Tüm modelleri import et ki Base.metadata onları görsün
    from app.models import (  # noqa: F401
        vessel, customer, calculation, container, service, tariff_rate, user,
        payment, invoice, yard, gate, berth, equipment, event_log,
        arrival_request, cfs, liquid, service_request, page_visit, tenant,
        email_log,
        # Faz 1+ — sefer
        vessel_call,
        # Faz 2 — stowage / BAPLIE
        stowage,
        # Faz 6f — yardimci hizmetler
        vessel_service,
        # Faz 9 — kantar
        weighing,
        # Faz 10 — saha is emri
        work_order,
        # Container interchange
        container_interchange,
        # Anchor zone
        anchor_zone,
        # Sprint 16 — Master data
        master_data,
    )
    Base.metadata.create_all(bind=test_engine)

    # Default tenant (id=1) seed — tenant_id=1 FK'leri icin gerekli.
    # Multi-tenant izolasyon testleri farkli tenant_id'ler kullaniyor (100, 200, vs);
    # ama core entity'lerin default tenant_id=1 oldugu icin bu kayit zorunlu.
    from app.models import Tenant
    from sqlalchemy import text as _sql_text
    seed_session = TestSessionLocal()
    try:
        if not seed_session.query(Tenant).filter(Tenant.id == 1).first():
            seed_session.add(Tenant(
                id=1, slug="default", ad="Default Tenant",
                plan="enterprise", aktif=True,
            ))
            seed_session.commit()
            # Auto-increment sequence'i ileri al — sign-up testi id=2'den baslasin
            try:
                seed_session.execute(_sql_text(
                    "SELECT setval(pg_get_serial_sequence('tenants', 'id'), "
                    "(SELECT COALESCE(MAX(id), 1) FROM tenants))"
                ))
                seed_session.commit()
            except Exception:
                pass  # SQLite vs gerekmez
    finally:
        seed_session.close()

    yield
    # Test session sonunda tabloları temizle
    Base.metadata.drop_all(bind=test_engine)


# Test ortaminda RLS bypass: tenant context yoksa otomatik on (mevcut listener
# zaten bunu yapiyor; ek bir bypass gerekmez). Migration'larin RLS policy
# olusturmasi test'i etkilemez cunku our listener default 'bypass_rls=on' set ediyor.


@pytest.fixture(scope="function")
def db():
    """
    Her test için ayrı bir transaction.
    Test bitince rollback → DB temizlenir.

    Kullanım:
        def test_create_user(db):
            user = User(...)
            db.add(user)
            db.commit()  # bu commit aslında savepoint, dış transaction rollback edilecek
    """
    connection = test_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)

    yield session

    session.close()
    transaction.rollback()  # her şeyi geri al
    connection.close()


@pytest.fixture(scope="function")
def client(db):
    """
    FastAPI TestClient. db fixture'ından gelen session ile
    get_db dependency'sini override eder. Yani app içindeki
    her get_db çağrısı test DB'ye gider.
    """
    def override_get_db():
        try:
            yield db
        finally:
            pass  # cleanup db fixture'ında zaten yapılıyor

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    # Cleanup
    app.dependency_overrides.clear()


# ===========================================================
# Hesap motoru için yardımcı fixture'lar
# ===========================================================
# Bu fixture'lar, test sırasında gerekli iş kuralı verilerini
# (Service, ServiceRate, Customer, CustomerTariff) yaratır.
# Fonksiyon scope: her test kendi temiz verisini alır,
# rollback ile silinir.

from datetime import date


@pytest.fixture
def make_service(db):
    """Service objesi yaratan factory fixture."""
    from app.models import Service, ServiceCategory

    def _make(
        hizmet_kodu: str = "TEST_SVC",
        hizmet_adi: str = "Test Hizmet",
        olcum_birimi: str = "konteyner",  # 'gun' = ardiye, 'konteyner' = KYB vs.
        aktif: bool = True,
        category_kod: str = "TEST",
        **extra,
    ):
        # Önce category yaratılır (varsa)
        cat = db.query(ServiceCategory).filter(ServiceCategory.kod == category_kod).first()
        if not cat:
            cat = ServiceCategory(kod=category_kod, ad="Test Kategori", sira=99, aktif=True)
            db.add(cat)
            db.flush()

        svc = Service(
            hizmet_kodu=hizmet_kodu,
            hizmet_adi=hizmet_adi,
            category_id=cat.id,
            olcum_birimi=olcum_birimi,
            kapsam="ship",
            formul_tipi="duz",
            kdv_orani=0.0,
            aktif=aktif,
            **extra,
        )
        db.add(svc)
        db.flush()
        return svc

    return _make


@pytest.fixture
def make_rate(db):
    """ServiceRate objesi yaratan factory fixture."""
    from app.models import ServiceRate

    def _make(
        service,
        birim_fiyat_usd: float = 10.0,
        kont_tip: str = None,
        kont_sinif: str = None,
        durum: str = None,
        islem: str = None,
        gecerlilik_basla: date = None,
        gecerlilik_bitti: date = None,
        minimum_ucret_usd: float = None,
        maksimum_ucret_usd: float = None,
        kademeli_json: list = None,
        hacim_indirimi_json: list = None,
        aktif: bool = True,
    ):
        if gecerlilik_basla is None:
            gecerlilik_basla = date(2024, 1, 1)
        rate = ServiceRate(
            service_id=service.id,
            yil=gecerlilik_basla.year,
            birim_fiyat_usd=birim_fiyat_usd,
            kont_tip=kont_tip,
            kont_sinif=kont_sinif,
            durum=durum,
            islem=islem,
            gecerlilik_basla=gecerlilik_basla,
            gecerlilik_bitti=gecerlilik_bitti,
            minimum_ucret_usd=minimum_ucret_usd,
            maksimum_ucret_usd=maksimum_ucret_usd,
            kademeli_json=kademeli_json,
            hacim_indirimi_json=hacim_indirimi_json,
            aktif=aktif,
        )
        db.add(rate)
        db.flush()
        return rate

    return _make


@pytest.fixture
def make_customer(db):
    """Customer objesi yaratan factory fixture."""
    from app.models import Customer

    def _make(unvan: str = "Test Musteri AS", aktif: bool = True, **extra):
        c = Customer(unvan=unvan, aktif=aktif, **extra)
        db.add(c)
        db.flush()
        return c

    return _make


@pytest.fixture
def make_customer_tariff(db):
    """CustomerTariff objesi yaratan factory fixture."""
    from app.models import CustomerTariff

    def _make(
        customer,
        hizmet_kodu: str,
        indirim_turu: str = "yuzde",  # 'yuzde' veya 'sabit'
        deger: float = 20.0,
        aciklama: str = None,
    ):
        ct = CustomerTariff(
            customer_id=customer.id,
            hizmet_kodu=hizmet_kodu,
            indirim_turu=indirim_turu,
            deger=deger,
            aciklama=aciklama,
        )
        db.add(ct)
        db.flush()
        return ct

    return _make


@pytest.fixture
def make_user(db):
    """User factory fixture (conftest'te paylasilan)."""
    from app.models import User
    from app.auth import hash_password

    def _make(
        kullanici_adi: str = "testuser",
        parola: str = "test1234",
        rol: str = "admin",
        aktif: bool = True,
        ad_soyad: str = None,
        eposta: str = None,
        tenant_id: int = 1,
        customer_id: int = None,
    ):
        u = User(
            tenant_id=tenant_id,
            kullanici_adi=kullanici_adi,
            parola_hash=hash_password(parola),
            rol=rol,
            aktif=aktif,
            ad_soyad=ad_soyad,
            eposta=eposta,
            customer_id=customer_id,
        )
        db.add(u)
        db.flush()
        return u

    return _make


@pytest.fixture
def auth_client(client, make_user):
    """Login yapilmis TestClient — admin kullanici ile."""
    user = make_user(kullanici_adi="testadmin", parola="admin1234", rol="admin")
    r = client.post("/api/auth/login", json={
        "kullanici_adi": "testadmin",
        "parola": "admin1234",
    })
    assert r.status_code == 200, f"Login failed: {r.status_code} {r.text}"
    return client


@pytest.fixture
def make_vessel_call(db):
    """VesselCall factory — her cagri farkli IMO ile."""
    from app.models import VesselCall, Vessel
    import random

    def _make(
        vessel_ad: str = "M/V TEST",
        sefer_no: str = None,
        durum: str = "alongside",
        tenant_id: int = 1,
        imo: int = None,
        **extra,
    ):
        # Vessel — her seferinde rastgele IMO ile (unique constraint)
        v = Vessel(
            tenant_id=tenant_id,
            name=vessel_ad,  # Vessel modelinde 'name', 'ad' degil
            imo=imo or random.randint(1000000, 9999999),
        )
        db.add(v)
        db.flush()

        if not sefer_no:
            sefer_no = f"TEST-{random.randint(1000, 9999)}"

        call = VesselCall(
            tenant_id=tenant_id,
            vessel_id=v.id,
            sefer_no=sefer_no,
            durum=durum,
            tip="container",
            **extra,
        )
        db.add(call)
        db.flush()
        return call

    return _make


@pytest.fixture
def make_cfs_request(db):
    """CfsRequest factory."""
    from app.models import CfsRequest

    def _make(
        talep_no: str = None,
        tip: str = "stripping",
        durum: str = "operasyonda",
        customer_id: int = None,
        konteyner_no: str = "TCLU1234567",
        paket_sayisi: int = 1,
        toplam_agirlik_kg: float = 1000.0,
        tenant_id: int = 1,
        **extra,
    ):
        from datetime import datetime
        if not talep_no:
            talep_no = f"CFS-TEST-{datetime.utcnow().strftime('%H%M%S%f')[:8]}"
        cfs = CfsRequest(
            tenant_id=tenant_id,
            talep_no=talep_no,
            tip=tip,
            durum=durum,
            customer_id=customer_id,
            konteyner_no=konteyner_no,
            paket_sayisi=paket_sayisi,
            toplam_agirlik_kg=toplam_agirlik_kg,
            olusturan_kullanici="test",
            **extra,
        )
        db.add(cfs)
        db.flush()
        return cfs

    return _make
