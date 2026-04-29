"""
Quayt - Yard (Saha) Yonetim Modelleri
Faz 2B.1: konteyner saha pozisyonu yonetimi.

Yapi:
    YardBlock                 — saha bloku/alani (A1, REEFER-1, IMO-A, ...)
        └─ YardSlot           — bir bloktaki tek slot (sira × kolon × kat)
              └─ ContainerSlotAssignment  — konteyner slot ataması
                                            (gate-in / gate-out tarihleriyle)

Slot pozisyonu 3 boyutlu: (sira, kolon, kat).
    sira    : blok icindeki x ekseni (1..max_sira)
    kolon   : y ekseni (1..max_kolon)
    kat     : istif yuksekligi (1..max_yukseklik)

Bir slotta ayni anda en fazla 1 aktif assignment olabilir
(gate_out_tarihi IS NULL). Bu kural partial unique index ile DB'de zorlanir.

Gate-out yapilan kayit silinmez; assignment satiri durur, gate_out_tarihi
dolar — yarinki tarihsel rapor icin.
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, Boolean, DateTime, Text,
    ForeignKey, UniqueConstraint, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class YardBlock(Base):
    """Saha bloku (A1, B2, REEFER-1, IMO-A, OOG, BOS-PARK)."""
    __tablename__ = "yard_blocks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Kullanicinin verecegi blok kodu — UI'da koordinat etiketi gibi gozukur
    kod: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    ad: Mapped[str] = mapped_column(String(100), nullable=False)

    # tip:
    #   'genel'  - normal kuru konteyner alani
    #   'reefer' - elektrik fisli soguk konteyner alani
    #   'imo'    - tehlikeli madde
    #   'oog'    - out-of-gauge / proje yuk
    #   'bos'    - bos konteyner park
    tip: Mapped[str] = mapped_column(String(20), default="genel", nullable=False, index=True)

    # 3D izgara boyutlari (kullanici tanimlar)
    max_sira: Mapped[int] = mapped_column(Integer, nullable=False)
    max_kolon: Mapped[int] = mapped_column(Integer, nullable=False)
    max_yukseklik: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    slots: Mapped[list["YardSlot"]] = relationship(
        "YardSlot",
        back_populates="block",
        cascade="all, delete-orphan",
        order_by="(YardSlot.sira, YardSlot.kolon, YardSlot.kat)",
    )

    @property
    def kapasite(self) -> int:
        return self.max_sira * self.max_kolon * self.max_yukseklik

    def __repr__(self):
        return f"<YardBlock {self.kod} ({self.tip}, {self.max_sira}x{self.max_kolon}x{self.max_yukseklik})>"


class YardSlot(Base):
    """Bir blok icinde tek bir 3D pozisyon."""
    __tablename__ = "yard_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    block_id: Mapped[int] = mapped_column(
        ForeignKey("yard_blocks.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    sira: Mapped[int] = mapped_column(Integer, nullable=False)
    kolon: Mapped[int] = mapped_column(Integer, nullable=False)
    kat: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    # Otomatik uretilen okunabilir kod (orn "A1-03-02-01")
    kod: Mapped[str] = mapped_column(String(40), nullable=False, index=True)

    # Slot turu (slot bazinda override; block.tip default).
    # 'genel', 'reefer', 'imo', 'oog', 'bos'
    slot_tipi: Mapped[str] = mapped_column(
        String(20), default="genel", nullable=False, index=True
    )

    # Slot fiziksel boyutu (TEU birimi):
    #   1 = 20' tek konteyner
    #   2 = 40' / 1 adet 40' veya 2 adet 20'
    #   3 = 45' / HC ozel slot
    genislik_birimi: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    block: Mapped["YardBlock"] = relationship("YardBlock", back_populates="slots")
    assignments: Mapped[list["ContainerSlotAssignment"]] = relationship(
        "ContainerSlotAssignment",
        back_populates="slot",
        order_by="ContainerSlotAssignment.gate_in_tarihi.desc()",
    )

    __table_args__ = (
        UniqueConstraint("block_id", "sira", "kolon", "kat", name="uq_yard_slot_pos"),
        UniqueConstraint("kod", name="uq_yard_slot_kod"),
        Index("ix_yard_slot_block_aktif", "block_id", "aktif"),
    )

    def __repr__(self):
        return f"<YardSlot {self.kod}>"


class ContainerSlotAssignment(Base):
    """
    Konteynerin bir slota atamasi (gate-in / gate-out kaydi).

    Aktif atama: gate_out_tarihi IS NULL.
    Bir slotta ayni anda en fazla 1 aktif atama olabilir
    (uq_active_slot partial index ile zorlanir; CREATE INDEX migration'da).
    """
    __tablename__ = "container_slot_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Optimistic locking — concurrent gate-out (tahliye) race koruma
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}

    container_id: Mapped[int] = mapped_column(
        ForeignKey("containers.id"), nullable=False, index=True
    )
    slot_id: Mapped[int] = mapped_column(
        ForeignKey("yard_slots.id"), nullable=False, index=True
    )

    gate_in_tarihi: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    gate_out_tarihi: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, index=True
    )

    # Operasyon notu (varsa)
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Kayit operasyonel iz - kim yerlestirdi / kim cikardi
    yerlestirme_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    cikis_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    slot: Mapped["YardSlot"] = relationship("YardSlot", back_populates="assignments")
    # Container relationship optional — string ref to avoid circular import
    container: Mapped["Container"] = relationship("Container")  # type: ignore[name-defined]

    __table_args__ = (
        Index(
            "ix_assignment_active",
            "slot_id",
            unique=True,
            postgresql_where="gate_out_tarihi IS NULL",
        ),
        Index("ix_assignment_container_active", "container_id", "gate_out_tarihi"),
    )

    @property
    def aktif(self) -> bool:
        return self.gate_out_tarihi is None

    def __repr__(self):
        return f"<Assignment slot={self.slot_id} container={self.container_id} aktif={self.aktif}>"
