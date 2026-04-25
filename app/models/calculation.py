"""
Quayt - Calculation Models
Core business records: saved price calculations (hesap + kalemler).

This is the heart of Quayt's operational data.
Each calculation represents a specific service transaction.
"""

from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Column, Integer, String, Float, DateTime, 
    ForeignKey, Text, Index, JSON
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Calculation(Base):
    """
    Hesap - main record for a service transaction.
    Contains header info and aggregated totals.
    Individual service items are stored in CalculationItem.
    """
    __tablename__ = "calculations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    # Unique reference (e.g., "MRT-2026-0001")
    ref_no: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    
    # Customer (optional for quick calculations)
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )
    
    # Ship info
    gemi_adi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    gemi_gelis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    gemi_gidis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    gemi_grt: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    gemi_nrt: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    # Status: 'taslak' (draft), 'kesinlesmis' (finalized), 'iptal' (cancelled)
    durum: Mapped[str] = mapped_column(String(20), default="taslak", nullable=False, index=True)
    
    # Financial totals
    kdv_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    kur_usd_tl: Mapped[float] = mapped_column(Float, default=38.5, nullable=False)
    kur_eur_usd: Mapped[float] = mapped_column(Float, default=1.08, nullable=False)
    
    toplam_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    kdv_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    genel_toplam_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    genel_toplam_tl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    
    # Metadata
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # Relationships
    customer: Mapped[Optional["Customer"]] = relationship(
        "Customer", back_populates="calculations"
    )
    items: Mapped[list["CalculationItem"]] = relationship(
        "CalculationItem",
        back_populates="calculation",
        cascade="all, delete-orphan",
        order_by="CalculationItem.sira",
    )

    def __repr__(self):
        return f"<Calculation(ref_no='{self.ref_no}', durum='{self.durum}', total=${self.genel_toplam_usd})>"


class CalculationItem(Base):
    """
    Hesap Kalem - individual service line item in a calculation.
    Each item represents one billable service (e.g., "40' container unloading").
    """
    __tablename__ = "calculation_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    calculation_id: Mapped[int] = mapped_column(
        ForeignKey("calculations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    
    sira: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    
    # Service classification
    kategori: Mapped[str] = mapped_column(String(50), nullable=False)  # 'konteyner', 'gk', 'dk', 'terminal', 'gemi'
    hizmet_kodu: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    hizmet_adi: Mapped[str] = mapped_column(String(200), nullable=False)
    
    # Container specifics (optional)
    kont_tip: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # '20', '40', '45'
    kont_sinif: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # 'gp', 'hc', 'rf', 'oog'
    durum: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # 'dolu', 'bos'
    rejim: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # 'ithal', 'ihrac', 'transit'
    
    # Quantities
    miktar: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    miktar_birim: Mapped[str] = mapped_column(String(20), default="adet", nullable=False)
    
    # Date range (for storage/ardiye)
    giris_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    cikis_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    gun_sayisi: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    muafiyet_gun: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ucretli_gun: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Pricing
    birim_fiyat: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tutar_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tutar_tl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    
    # Optional notes
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )

    calculation: Mapped["Calculation"] = relationship("Calculation", back_populates="items")

    __table_args__ = (
        Index("idx_item_calc_sira", "calculation_id", "sira"),
    )
    ek_bilgi = Column(JSON, nullable=True)
    def __repr__(self):
        return f"<CalculationItem({self.hizmet_adi}, ${self.tutar_usd})>"


class RefCounter(Base):
    """
    Reference number counter (per-user).
    Used to generate unique reference numbers like "MRT-2026-0001".
    """
    __tablename__ = "ref_counters"

    kullanici_adi: Mapped[str] = mapped_column(String(50), primary_key=True)
    sayac: Mapped[int] = mapped_column(Integer, default=0, nullable=False)