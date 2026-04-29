"""
Quayt - Payment (Tahsilat) Models
Vezne modülü - hesapların tahsilat kayıtları.
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional
from sqlalchemy import (
    Column, Integer, String, Float, DateTime,
    ForeignKey, Text, Index, Boolean
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Payment(Base):
    """Tahsilat kaydi - bir hesap icin yapilan odeme."""
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    calculation_id: Mapped[int] = mapped_column(
        ForeignKey("calculations.id"), nullable=False, index=True
    )

    tutar_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tutar_tl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tutar_eur: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    odeme_birimi: Mapped[str] = mapped_column(String(10), nullable=False)
    odeme_tipi: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    odenen_tutar: Mapped[float] = mapped_column(Float, nullable=False)

    cek_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    cek_banka: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    cek_vade_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    havale_referans: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    havale_banka: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    kur_usd_tl: Mapped[float] = mapped_column(Float, default=38.5, nullable=False)
    kur_eur_usd: Mapped[float] = mapped_column(Float, default=1.08, nullable=False)

    veznedar_kullanici: Mapped[str] = mapped_column(String(50), nullable=False)

    durum: Mapped[str] = mapped_column(
        String(20), default="tahsil_edildi", nullable=False, index=True
    )

    iade_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    iade_yapan: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    iade_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    tahsilat_tarihi: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    calculation: Mapped["Calculation"] = relationship(
        "Calculation", back_populates="payments"
    )

    __table_args__ = (
        Index("idx_payment_calc_durum", "calculation_id", "durum"),
        Index("idx_payment_tarih_durum", "tahsilat_tarihi", "durum"),
    )

    def __repr__(self):
        return f"<Payment(calc_id={self.calculation_id}, ${self.odenen_tutar} {self.odeme_birimi})>"


class CashRegister(Base):
    """Kasa - veznedarin gunluk hareketleri."""
    __tablename__ = "cash_registers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    veznedar_kullanici: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    tarih: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)

    acilis_nakit_tl: Mapped[float] = mapped_column(Float, default=0.0)
    kapanis_nakit_tl: Mapped[float] = mapped_column(Float, default=0.0)

    toplam_nakit_tl: Mapped[float] = mapped_column(Float, default=0.0)
    toplam_nakit_usd: Mapped[float] = mapped_column(Float, default=0.0)
    toplam_nakit_eur: Mapped[float] = mapped_column(Float, default=0.0)
    toplam_cek_tl: Mapped[float] = mapped_column(Float, default=0.0)
    toplam_eft_tl: Mapped[float] = mapped_column(Float, default=0.0)
    toplam_havale_tl: Mapped[float] = mapped_column(Float, default=0.0)

    durum: Mapped[str] = mapped_column(String(20), default="acik", nullable=False)

    acilis_zamani: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    kapanis_zamani: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def __repr__(self):
        return f"<CashRegister({self.veznedar_kullanici}, {self.tarih.date()}, {self.durum})>"