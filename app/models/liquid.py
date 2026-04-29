"""
Quayt - Sivi Yuk Operasyon Modelleri
Faz 2C.3

Sivi yuk: petrol urunleri, kimyasal, LPG/LNG, bitkisel yag.
Tipik akis:
    - Gemi tanker yanasti
    - Pompa baglandi
    - Tanka sivi aktarildi (yon: tahliye=gemi->tank, yukleme=tank->gemi)
    - Akis miktari kantar (flowmeter) ile olculur
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, Float, DateTime, Text, ForeignKey, Boolean, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class LiquidTank(Base):
    """Liman sivi yuk depolama tanki."""
    __tablename__ = "liquid_tanks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    kod: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    ad: Mapped[str] = mapped_column(String(100), nullable=False)

    # Akiskan tipi: petrol_urunleri / kimyasal / lpg / lng / bitkisel_yag
    akiskan_tipi: Mapped[str] = mapped_column(String(30), nullable=False, index=True)

    kapasite_m3: Mapped[float] = mapped_column(Float, nullable=False)
    mevcut_m3: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Bagli oldugu pier (varsa)
    berth_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("berths.id"), nullable=True, index=True
    )

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    berth = relationship("Berth")

    @property
    def doluluk_pct(self) -> float:
        if self.kapasite_m3 == 0:
            return 0.0
        return round((self.mevcut_m3 / self.kapasite_m3) * 100, 1)

    def __repr__(self):
        return f"<LiquidTank {self.kod} {self.akiskan_tipi}>"


class LiquidOperation(Base):
    """Sivi yuk transfer operasyonu (gemi <-> tank)."""
    __tablename__ = "liquid_operations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    operasyon_no: Mapped[str] = mapped_column(
        String(30), unique=True, nullable=False, index=True
    )

    # Yon: tahliye (gemi->tank) | yukleme (tank->gemi)
    yon: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # Durum: planli | basladi | tamamlandi | iptal
    durum: Mapped[str] = mapped_column(
        String(20), default="planli", nullable=False, index=True
    )

    tank_id: Mapped[int] = mapped_column(
        ForeignKey("liquid_tanks.id"), nullable=False, index=True
    )

    # Gemi bilgisi (snapshot)
    gemi_adi: Mapped[str] = mapped_column(String(100), nullable=False)
    imo: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    acente: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Akiskan ve miktar
    akiskan_tipi: Mapped[str] = mapped_column(String(30), nullable=False)
    plan_miktar_m3: Mapped[float] = mapped_column(Float, nullable=False)
    gerceklesen_m3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Zaman
    plan_basla: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    plan_bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    gercek_basla: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    gercek_bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    tank = relationship("LiquidTank")

    __table_args__ = (
        Index("ix_liquid_durum_tarih", "durum", "plan_basla"),
    )

    def __repr__(self):
        return f"<LiquidOp {self.operasyon_no} {self.yon} {self.durum}>"
