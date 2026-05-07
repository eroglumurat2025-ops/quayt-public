"""
Quayt - Calculation Models
Core business records: saved price calculations (hesap + kalemler).

This is the heart of Quayt's operational data.
Each calculation represents a specific service transaction.

UPDATED for Faz 2A: Multi-service per BL/Container
- Calculation now links to Manifesto + BL (which BL is being billed)
- CalculationItem has scope: "all BL", "all containers", "selected containers"
- Each item can have its own scope, allowing flexible billing
"""

from datetime import datetime
from app.utils.dt import now_utc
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

    Each Calculation belongs to:
    - One Customer (acente / shipper)
    - Optional: One Manifesto (which ship arrival)
    - Optional: One BL (specific bill of lading)

    A Manifesto can have multiple Calculations (different services
    billed to different customers, e.g., agent vs. consignee).
    """
    __tablename__ = "calculations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Optimistic locking — concurrent edit conflict yakalama.
    # Iki kullanici ayni hesabi ayni anda guncellerse, ikincisi
    # StaleDataError alir (DB'de version artmis).
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}

    # Unique reference (e.g., "MRT-2026-0001")
    ref_no: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)

    # Customer (optional for quick calculations)
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )

    # Manifesto + BL links (Faz 2A)
    manifesto_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("manifestos.id"), nullable=True, index=True
    )
    bl_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("bls.id"), nullable=True, index=True
    )

    # Vessel Call link (Faz 7 — Tahakkuk)
    # Operasyon raporundan otomatik tahakkuk olusturuldugunda hangi sefere baglandi
    vessel_call_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("vessel_calls.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Ship info (mirrored from manifesto for quick access / quick calcs)
    gemi_adi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    gemi_gelis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    gemi_gidis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    gemi_grt: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    gemi_nrt: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Status: 'taslak' (draft), 'kesinlesmis' (finalized), 'tahsil' (collected), 'iptal' (cancelled)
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
        DateTime, default=now_utc, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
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
    payments: Mapped[list["Payment"]] = relationship(
        "Payment",
        back_populates="calculation",
        cascade="all, delete-orphan",
        order_by="Payment.tahsilat_tarihi",
    )

    def __repr__(self):
        return f"<Calculation(ref_no='{self.ref_no}', durum='{self.durum}', total=${self.genel_toplam_usd})>"


class CalculationItem(Base):
    """
    Hesap Kalem - individual service line item in a calculation.
    Each item represents one billable service (e.g., "40' container unloading").

    Faz 2A additions:
    - kapsam_tipi: scope of this item (whole BL, all containers, selected ones)
    - secili_konteynerler: JSON list of container IDs (when scope='secili_konteyner')
    - kapsam_aciklamasi: human-readable scope description for invoice/audit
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

    # ==========================================
    # Faz 2A: Scope (kapsam) — what this item covers
    # ==========================================
    # 'tum_bl'             — entire BL (all containers/cargo in BL)
    # 'tum_konteynerler'   — all containers in BL/manifesto
    # 'secili_konteynerler' — specific selected containers (use secili_konteynerler list)
    # 'manuel'             — manual quantity entry, no container link (e.g., gemi services)
    kapsam_tipi: Mapped[str] = mapped_column(
        String(30), default="manuel", nullable=False
    )

    # JSON list of container IDs when kapsam_tipi='secili_konteynerler'
    # e.g., [123, 124, 125] (refers to containers.id)
    secili_konteynerler: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # Human-readable scope description (for invoice / audit log)
    # e.g., "5 dolu 40' konteyner (TCLU1234567, MSCU8765432, ...)"
    # e.g., "Tüm BL (3 konteyner)"
    # e.g., "Manuel: 50 ton genel kargo"
    kapsam_aciklamasi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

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

    # Optional notes (calculation audit trail)
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Extra fields (flexibility for future)
    ek_bilgi: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Faz 7 — Tahakkuk: kaynak izleme (otomatik onerilen kalemler)
    # 'move'    -> ContainerMove'den turedi (kaynak_id = container_moves.id)
    # 'service' -> VesselService'den turedi (kaynak_id = vessel_services.id)
    # 'manuel'  -> kullanici elle ekledi
    # null      -> Faz 7 oncesi eski kayitlar
    kaynak_tip: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    kaynak_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    calculation: Mapped["Calculation"] = relationship("Calculation", back_populates="items")

    __table_args__ = (
        Index("idx_item_calc_sira", "calculation_id", "sira"),
        Index("ix_calc_items_kaynak", "calculation_id", "kaynak_tip", "kaynak_id"),
    )

    def __repr__(self):
        return f"<CalculationItem({self.hizmet_adi}, ${self.tutar_usd}, kapsam={self.kapsam_tipi})>"


class RefCounter(Base):
    """
    Reference number counter (per-user).
    Used to generate unique reference numbers like "MRT-2026-0001".
    """
    __tablename__ = "ref_counters"

    kullanici_adi: Mapped[str] = mapped_column(String(50), primary_key=True)
    sayac: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
