"""
Quayt — LoadList (Sprint 16 Faz V — yeni mimari)

User feedback: 'COPRAR Load List ≠ Plan. Calisma tamamen basarisiz, dogru
kurguyu yapalim.'

LoadList: yuklenecek konteyner listesi. COPRAR'dan gelir veya manuel eklenir.
Plan'dan bagimsiz — slot'a atanana kadar serbest gezer.

Yasam dongusu:
  - bekliyor: yuklenecek, henuz slot atanmamis
  - atandi:   StowageSlot'a yerlesti (drag-drop / barkod)
  - yuklendi: gemiye yuklendi (ContainerMove[load] olustu)
  - iptal:    yuklemeyecek (acente vazgecti)
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Integer, String, Float, DateTime, Text, ForeignKey, Boolean,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.dt import now_utc


class LoadList(Base):
    __tablename__ = "load_list"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )
    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    kaynak_baplie_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("baplie_files.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )

    # Konteyner kimligi
    konteyner_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    iso_tip: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    boy_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    operator_kod: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    booking_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Lokasyon
    pol: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    pod: Mapped[Optional[str]] = mapped_column(String(10), nullable=True, index=True)
    place_of_delivery: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # Yuk bilgileri
    weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_full: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_dg: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_reefer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_oog: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    imdg_class: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    un_no: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    ftx_notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Durum: bekliyor / atandi / yuklendi / iptal
    durum: Mapped[str] = mapped_column(
        String(20), default="bekliyor", nullable=False, index=True,
    )
    atandigi_slot_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("stowage_slots.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    def __repr__(self):
        return f"<LoadList #{self.id} {self.konteyner_no} POD={self.pod} {self.durum}>"
