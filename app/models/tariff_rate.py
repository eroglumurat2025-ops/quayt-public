"""
Tariff Rates - SQLite-based tariff system.
"""

from sqlalchemy import Column, Integer, String, JSON, DateTime, Date, Index
from sqlalchemy.sql import func

from app.database import Base


class TariffYear(Base):
    __tablename__ = "tariff_years"

    id = Column(Integer, primary_key=True)
    yil = Column(Integer, unique=True, nullable=False, index=True)
    genelge = Column(String(100), nullable=True)
    baslangic = Column(Date, nullable=True)
    bitis = Column(Date, nullable=True)
    liman = Column(String(100), nullable=True)
    aktif = Column(Integer, default=1)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class TariffRate(Base):
    __tablename__ = "tariff_rates"

    id = Column(Integer, primary_key=True)
    yil = Column(Integer, nullable=False, index=True)
    kategori = Column(String(50), nullable=False, index=True)
    kod = Column(String(100), nullable=False)
    ad = Column(String(200), nullable=True)
    deger = Column(JSON, nullable=False)
    sira = Column(Integer, default=0)
    aciklama = Column(String(500), nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(100), nullable=True)

    __table_args__ = (
        Index("ix_tariff_year_cat_code", "yil", "kategori", "kod", unique=True),
    )


class TariffChangeLog(Base):
    __tablename__ = "tariff_change_log"

    id = Column(Integer, primary_key=True)
    tariff_rate_id = Column(Integer, nullable=False, index=True)
    yil = Column(Integer, nullable=False)
    kategori = Column(String(50), nullable=False)
    kod = Column(String(100), nullable=False)
    eski_deger = Column(JSON, nullable=True)
    yeni_deger = Column(JSON, nullable=False)
    degistiren = Column(String(100), nullable=True)
    sebep = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())