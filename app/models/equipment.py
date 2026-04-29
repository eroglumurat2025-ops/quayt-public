"""
Quayt - Equipment + Weighing Modelleri
Faz 2B.4: liman ekipmanlari (RTG/RMG/forklift/cekici/vinc) + kantar.

Equipment:
    - Master data + durum (aktif/bakimda/arizali/hizmetdisi)
    - EquipmentEvent: kullanim, bakim, ariza kayitlari (audit trail)

WeighingRecord:
    - Tir/konteyner kantar tartisi (GullsEye 'Tartim Yap')
    - Gross / dara / net agirlik
    - Plaka, sofor, konteyner referansi
    - Hesap motoruna baglanabilir (genel yuk faturasi tartiya gore)
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, Float, DateTime, Date, Boolean, Text,
    ForeignKey, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Equipment(Base):
    """Liman ekipmani (RTG, RMG, forklift, cekici, vinc, vb.)"""
    __tablename__ = "equipments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    kod: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    ad: Mapped[str] = mapped_column(String(100), nullable=False)

    # Tip: rtg, rmg, forklift, cekici, vinc, kepce, kantar, diger
    tip: Mapped[str] = mapped_column(String(30), nullable=False, index=True)

    marka: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    seri_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    uretim_yili: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Kapasite (vinc icin ton, forklift icin kg, vs.)
    kapasite: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    kapasite_birimi: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # Durum: aktif / bakimda / arizali / hizmetdisi
    durum: Mapped[str] = mapped_column(
        String(20), default="aktif", nullable=False, index=True
    )

    son_bakim_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sonraki_bakim_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    events: Mapped[list["EquipmentEvent"]] = relationship(
        "EquipmentEvent",
        back_populates="equipment",
        cascade="all, delete-orphan",
        order_by="EquipmentEvent.zaman.desc()",
    )

    def __repr__(self):
        return f"<Equipment {self.kod} ({self.tip})>"


class EquipmentEvent(Base):
    """Equipment audit trail: kullanim, bakim, ariza."""
    __tablename__ = "equipment_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    equipment_id: Mapped[int] = mapped_column(
        ForeignKey("equipments.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    # Tip: kullanim, bakim, ariza, durum_degisikligi
    tip: Mapped[str] = mapped_column(String(30), nullable=False, index=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    operator: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    sure_dakika: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    maliyet: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    zaman: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    equipment: Mapped["Equipment"] = relationship("Equipment", back_populates="events")

    __table_args__ = (
        Index("ix_eq_event_eq_zaman", "equipment_id", "zaman"),
    )

    def __repr__(self):
        return f"<EqEvent eq={self.equipment_id} {self.tip} {self.zaman}>"


class WeighingRecord(Base):
    """
    Kantar tartisi kaydi.
    Bir tir kantarda tartilir; konteyner ya bos (sadece tir agirligi)
    ya da dolu (tir+konteyner+yuk).

    Gross = brut (tir+yuk dahil tum agirlik)
    Dara  = tir agirligi
    Net   = gross - dara = sadece yuk agirligi
    """
    __tablename__ = "weighing_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Otomatik tartilkayit no, orn 'TRT-2026-00001'
    tarti_no: Mapped[str] = mapped_column(
        String(30), unique=True, nullable=False, index=True
    )

    # Konteyner referansi (opsiyonel — bos tir tartisi da olabilir)
    container_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("containers.id"), nullable=True, index=True
    )
    konteyner_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # Tir/sofor
    tir_plaka: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    surucu_ad: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    nakliye_firmasi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Agirlik (kg)
    gross_kg: Mapped[float] = mapped_column(Float, nullable=False)
    dara_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    net_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Yon: giris (yuklu girdi) / cikis (bos cikti) / bos_giris / dolu_cikis
    yon: Mapped[str] = mapped_column(String(20), default="giris", nullable=False, index=True)

    # Yuk tipi (genel kargo, konteyner, dokme vs.)
    yuk_tipi: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Kantar lokasyonu (multi-kantar destegi)
    kantar_no: Mapped[str] = mapped_column(
        String(20), default="kantar1", nullable=False, index=True
    )

    # Iliskili Calculation (faturaya yansimak icin)
    calculation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("calculations.id"), nullable=True, index=True
    )

    zaman: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    operator: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    container = relationship("Container")

    __table_args__ = (
        Index("ix_weigh_zaman_kantar", "zaman", "kantar_no"),
        Index("ix_weigh_plaka_zaman", "tir_plaka", "zaman"),
    )

    def __repr__(self):
        return f"<Weighing {self.tarti_no} {self.tir_plaka} {self.gross_kg}kg>"
