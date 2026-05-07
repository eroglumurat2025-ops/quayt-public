"""
Service catalog models for Quayt.
Dynamic, configurable services with automatic AX code generation.

Hierarchy:
  ServiceCategory (Konteyner Y/B, Ardiye, Terminal, etc.)
    └─ Service (specific service like "Dolu 40' bosaltma")
         └─ ServiceRate (year-based pricing)
"""

from datetime import datetime
from app.utils.dt import now_utc
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, Date,
    ForeignKey, Text, JSON, UniqueConstraint, Index,
)
from sqlalchemy.orm import relationship

from app.database import Base


class ServiceCategory(Base):
    """
    Service category (grouping of services).
    Examples: Konteyner Y/B, Ardiye, Terminal Hizmetleri, Guvenlik, etc.
    """
    __tablename__ = "service_categories"

    id = Column(Integer, primary_key=True)
    # Multi-tenant izolasyon
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )
    kod = Column(String(20), unique=True, nullable=False)  # KYB, ARD, TER, GUV
    ad = Column(String(100), nullable=False)                # "Konteyner Y/B"
    aciklama = Column(Text)
    ikon = Column(String(50))                               # UI icon
    renk = Column(String(10))                               # Hex color
    sira = Column(Integer, default=0)                       # Display order
    
    aktif = Column(Boolean, default=True)
    created_at = Column(DateTime, default=now_utc)
    
    services = relationship("Service", back_populates="category", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<ServiceCategory {self.kod}:{self.ad}>"


class Service(Base):
    """
    Core service definition.
    Each service is a chargeable operation with automatic AX code.
    """
    __tablename__ = "services"

    id = Column(Integer, primary_key=True)
    # Multi-tenant izolasyon
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Identity
    hizmet_kodu = Column(String(50), unique=True, nullable=False, index=True)
    hizmet_adi = Column(String(200), nullable=False)
    aciklama = Column(Text)
    
    # Category
    category_id = Column(Integer, ForeignKey("service_categories.id"), nullable=False, index=True)
    category = relationship("ServiceCategory", back_populates="services")
    
    # Measurement
    olcum_birimi = Column(String(20), nullable=False, default="adet")
    # Values: adet, gun, saat, kg, ton, m3, km, sabit
    olcum_aciklama = Column(String(200))
    
    # Scope - where the service applies
    kapsam = Column(String(30), nullable=False, default="gemi_ve_musteri")
    # Values: gemi_hesabi, musteri_hesabi, gemi_ve_musteri
    
    # Formula type
    formul_tipi = Column(String(30), default="carpim")
    # Values: sabit (sabit fiyat), carpim (miktar × fiyat), kademeli (tier-based), ozel (custom)
    formul_ifadesi = Column(String(500))
    # Örnek: "miktar * birim_fiyat" or "adet * saat * birim_fiyat"
    
    # Required / optional fields (validation for UI)
    zorunlu_alanlar = Column(JSON, default=list)
    # Örnek: ["konteyner_no", "giris_tarihi"]
    opsiyonel_alanlar = Column(JSON, default=list)
    # Örnek: ["muhur_no", "aciklama"]
    
    # Tax & Accounting
    kdv_orani = Column(Float, default=0.0)           # 0, 1, 8, 18
    kdv_haric = Column(Boolean, default=True)
    ax_kodu = Column(String(50), unique=True)         # Auto-generated: ALP-KYB-40G
    ax_hesap_kodu = Column(String(30))                # Muhasebe: 600.01.001
    ax_musteri_grubu = Column(String(50))             # "Acente", "Musteri", "Ithalat"
    
    # Application rules (optional filters)
    sadece_dolu = Column(Boolean, default=False)
    sadece_bos = Column(Boolean, default=False)
    sadece_rf = Column(Boolean, default=False)
    sadece_oog = Column(Boolean, default=False)
    sadece_imo = Column(Boolean, default=False)
    
    # Status
    aktif = Column(Boolean, default=True)
    gecerlilik_basla = Column(Date)
    gecerlilik_bitti = Column(Date)
    
    # Meta
    olusturan_kullanici = Column(String(50), default="system")
    olusturma_tarihi = Column(DateTime, default=now_utc)
    son_guncelleme = Column(DateTime, default=now_utc, onupdate=now_utc)
    
    # Relationships
    rates = relationship("ServiceRate", back_populates="service", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index("ix_service_kategori_aktif", "category_id", "aktif"),
    )
    
    def __repr__(self):
        return f"<Service {self.hizmet_kodu}:{self.hizmet_adi}>"


class ServiceRate(Base):
    """
    Year-based pricing for a service.
    Supports tier-based pricing, minimum/maximum charges.
    """
    __tablename__ = "service_rates"
    
    id = Column(Integer, primary_key=True)
    service_id = Column(Integer, ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True)
    service = relationship("Service", back_populates="rates")
    
    # Year / validity
    yil = Column(Integer, nullable=False)
    gecerlilik_basla = Column(Date)
    gecerlilik_bitti = Column(Date)
    
    # Type-specific rates (optional filter)
    # Allows one service to have different rates per container type
    kont_tip = Column(String(5))       # "20", "40", "45", null=any
    kont_sinif = Column(String(10))    # "gp", "rf", "oog", null=any
    durum = Column(String(10))         # "dolu", "bos", null=any
    # Operation type for KYB and similar (bosalt, yukle, yb, tekrar)
    islem = Column(String(30), nullable=True)
    
    # Pricing
    birim_fiyat_usd = Column(Float, nullable=False)
    minimum_ucret_usd = Column(Float)
    maksimum_ucret_usd = Column(Float)
    
    # Tier-based pricing (JSON)
    kademeli_json = Column(JSON)
    # Format: [
    #   {"den": 1, "ke": 10, "fiyat": 32.00},
    #   {"den": 11, "ke": 50, "fiyat": 28.00},
    #   {"den": 51, "ke": null, "fiyat": 25.00}
    # ]
    
    # Volume discount rules (JSON, optional)
    hacim_indirimi_json = Column(JSON)
    # Format: [{"min_adet": 10, "indirim_yuzde": 5}]
    
    # Status
    aktif = Column(Boolean, default=True)
    
    created_at = Column(DateTime, default=now_utc)
    updated_at = Column(DateTime, default=now_utc, onupdate=now_utc)
    
    __table_args__ = (
        UniqueConstraint(
            "service_id", "yil", "kont_tip", "kont_sinif", "durum", "islem",
            name="uq_service_rate_unique",
        ),
        Index("ix_service_rate_lookup", "service_id", "yil", "aktif"),
    )
    
    def __repr__(self):
        return f"<ServiceRate {self.service_id}/{self.yil}={self.birim_fiyat_usd}>"


class ServiceChangeLog(Base):
    """
    Audit log for service changes.
    Tracks who changed what and when.
    """
    __tablename__ = "service_change_logs"
    
    id = Column(Integer, primary_key=True)
    service_id = Column(Integer, ForeignKey("services.id"), index=True)
    rate_id = Column(Integer, ForeignKey("service_rates.id"), index=True)
    
    degisiklik_tipi = Column(String(30))  # "created", "updated", "deactivated", "rate_changed"
    aciklama = Column(Text)
    eski_deger = Column(JSON)
    yeni_deger = Column(JSON)
    
    kullanici = Column(String(50))
    ip_adres = Column(String(50))
    tarih = Column(DateTime, default=now_utc)
    
    def __repr__(self):
        return f"<ServiceChangeLog {self.degisiklik_tipi} @ {self.tarih}>"