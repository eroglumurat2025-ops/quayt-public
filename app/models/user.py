"""
Quayt - User Model
Authentication: kullanıcılar, roller, çoklu kiracı (multi-tenant) hazır altyapı.

Roller:
    admin     -> her şeyi yapar (tarife yönetimi, kullanıcı yönetimi, sistem ayarları)
    operator  -> hesap oluşturur, manifest yükler, müşteri yönetir
    muhasebe  -> sadece okur ve hesap onaylar, başka değişiklik yapamaz
    veznedar  -> vezne işlemleri (hesap sorgulama, tahsilat, kasa raporu)
    musteri   -> müşteri portalı (sadece kendi hesaplarını/konteynerlerini görür)

Multi-tenant:
    tenant_id alanı şu an default=1 (tek liman, tek kurulum).
    Multi-tenant açılmak istendiğinde bu alan üzerinden filtreleme yapılır,
    ek tablo eklemeye gerek yok.
"""

from datetime import datetime
from app.utils.dt import now_utc
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Index, UniqueConstraint,
    ForeignKey, JSON,
)

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    # Multi-tenant: tek liman = 1, gelecekte farklı tenantlar için artar
    tenant_id = Column(Integer, nullable=False, default=1, index=True)

    # Giriş bilgileri
    kullanici_adi = Column(String(50), nullable=False, index=True)
    eposta = Column(String(200), nullable=True)
    parola_hash = Column(String(200), nullable=False)

    # Profil
    ad_soyad = Column(String(200), nullable=True)

    # Yetki — admin / operator / muhasebe / veznedar / musteri
    rol = Column(String(20), nullable=False, default="operator", index=True)

    # Musteri rolu icin: hangi customer ile bagli (portalda kendi verilerini gorur)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True, index=True)

    # Durum
    aktif = Column(Boolean, nullable=False, default=True)
    son_giris = Column(DateTime, nullable=True)

    # JWT token revocation:
    # Her logout / parola degisikligi / acil cikis'ta arttirilir.
    # Token'in icindeki tv (token version) bu degerden farkliysa reddedilir.
    # Sifirdan basla — yeni kullanicilar 1, sonra her revoke +1.
    token_version = Column(Integer, nullable=False, default=1)

    # Per-user menu yetkileri:
    # Admin kullanici yaratirken/duzenlerken hangi sidebar/nav menulerini
    # gorebilecegini secer. Liste null/bos -> sadece varsayilanlar (rol+admin).
    # Format: ["/yard", "/gate", "/dashboard", ...] — sidebar data-key'leri.
    # Backend route guard `require_menu()` da bu listeyi okur.
    menu_yetkileri = Column(JSON, nullable=True, default=None)

    # ============ Faz 15a — Puantor Tipi ============
    # Saha personelinin uzmanlik alani — el terminalinde hangi isler gozukur?
    #   'gemi'      : Rihtim WO'lari (yukleme, tahliye, shifting, lashing, pilot, tug, bunker)
    #   'saha'      : CFS hizmetleri (ic dolum, ic bosaltma, stuffing, stripping)
    #   'her_ikisi' : Her ikisi (sekmeli el terminali)
    #   None        : Puantor degil (vardiya amiri, operatör, admin vs.)
    puantor_tipi = Column(String(20), nullable=True, index=True)

    # ============ 2FA (TOTP) — Faz 9a ============
    # Base32 string, pyotp generated. Ham olarak saklanir, sadece kullanicinin
    # otp app'i ile dogrulamaya gerek yoktur (hash etmiyoruz cunku TOTP zaten
    # zaman + secret = 6 hane mantigiyla calisir).
    totp_secret = Column(String(64), nullable=True)
    totp_enabled = Column(Boolean, nullable=False, default=False)
    # Replay prevention: ayni kod 30sn icinde tekrar kabul edilmesin
    totp_last_code = Column(String(8), nullable=True)
    totp_last_used_at = Column(DateTime, nullable=True)

    # ============ Lockout — Faz 9c ============
    failed_login_count = Column(Integer, nullable=False, default=0)
    last_failed_login_at = Column(DateTime, nullable=True)
    # Hesap kilitliyse dolu — bu zamana kadar login reddedilir
    locked_until = Column(DateTime, nullable=True)

    # Timestamp
    created_at = Column(DateTime, nullable=False, default=now_utc)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=now_utc,
        onupdate=now_utc,
    )

    __table_args__ = (
        # Aynı tenant içinde aynı kullanıcı adı bir kere olabilir
        UniqueConstraint("tenant_id", "kullanici_adi", name="uq_user_tenant_username"),
        # Email opsiyonel ama eğer varsa tenant içinde benzersiz
        UniqueConstraint("tenant_id", "eposta", name="uq_user_tenant_email"),
        Index("ix_user_tenant_aktif", "tenant_id", "aktif"),
    )

    def __repr__(self):
        return f"<User id={self.id} kullanici_adi='{self.kullanici_adi}' rol='{self.rol}'>"

    @property
    def is_admin(self) -> bool:
        return self.rol == "admin"

    @property
    def is_operator(self) -> bool:
        return self.rol in ("admin", "operator")  # admin operator+ yetkilerine de sahip

    @property
    def is_muhasebe(self) -> bool:
        return self.rol in ("admin", "muhasebe")  # admin muhasebe yetkilerine de sahip

    @property
    def is_veznedar(self) -> bool:
        return self.rol in ("admin", "veznedar")  # admin veznedar yetkilerine de sahip

    @property
    def is_musteri(self) -> bool:
        return self.rol == "musteri"
