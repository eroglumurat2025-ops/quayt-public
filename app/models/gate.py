"""
Quayt - Gate (Kapi) Operasyon Modelleri
Faz 2B.2: limana giris/cikis kayitlari (gate-in / gate-out).

Gate event = bir konteynerin gate'ten (kapidan) giris/cikis kaydi.
Tir plakasi, surucu, acente, nakliye firmasi gibi operasyonel detaylar.

Yard ile entegre:
- gate_in event sirasinda opsiyonel olarak bir slot atamasi
  (ContainerSlotAssignment) baglantisi tutulabilir.
- gate_out otomatik olarak slot tahliyesini tetikleyebilir.

Kapi numarasi (multi-gate destegi): bir limanda birden fazla kapi olur.
Liman tarafi default tek kapi ('main') ile baslayabilir.
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, DateTime, Text,
    ForeignKey, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class GateEvent(Base):
    """
    Gate event = kapida konteyner giris/cikis kaydi.
    Bu tablo immutable kabul edilir; hatali kayit varsa yeni 'iptal' event
    eklenir, satir silinmez. (Audit/yasal kaynak.)
    """
    __tablename__ = "gate_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Tip: 'gate_in' (giris) | 'gate_out' (cikis) | 'iptal' (yanlis kayit)
    tip: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # Tasima modu: 'kara_yolu' (default), 'demir_yolu', 'deniz_yolu'
    # Demir yolu giris/cikis tirlerden farkli — vagon_no + tren_no kullanir.
    transport_mode: Mapped[str] = mapped_column(
        String(20), default="kara_yolu", nullable=False, index=True,
    )

    # Demir yolu icin ek alanlar (transport_mode='demir_yolu' ise)
    vagon_no: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    tren_no: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)

    # Hareket aninda anlik goruntu (rapor / denetim) — manifest/BL ile uyumlu
    # dolu | bos — Container.durum o andaki deger
    konteyner_durum: Mapped[Optional[str]] = mapped_column(String(10), nullable=True, index=True)
    # ithal | ihrac | transit | tekrar_sevk ... — once Container.rejim, yoksa BL.rejim
    rejim: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)

    # Konteyner FK (zorunlu)
    container_id: Mapped[int] = mapped_column(
        ForeignKey("containers.id"), nullable=False, index=True
    )

    # Tir/sosur bilgileri
    tir_plaka: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    surucu_ad: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    surucu_kimlik: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    nakliye_firmasi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    acente: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Kapı (multi-gate destegi) — default 'main'
    kapi_no: Mapped[str] = mapped_column(
        String(20), default="main", nullable=False, index=True
    )

    # Yard atamasi baglantisi (opsiyonel — gate_in sonrasi yapilirsa)
    yard_assignment_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("container_slot_assignments.id"), nullable=True, index=True
    )

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Zaman damgalari
    zaman: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    gate_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    # Relationships
    container: Mapped["Container"] = relationship("Container")  # type: ignore[name-defined]
    yard_assignment: Mapped[Optional["ContainerSlotAssignment"]] = relationship(
        "ContainerSlotAssignment"
    )

    __table_args__ = (
        Index("ix_gate_event_container_zaman", "container_id", "zaman"),
        Index("ix_gate_event_tip_zaman", "tip", "zaman"),
        Index("ix_gate_event_kapi_zaman", "kapi_no", "zaman"),
    )

    def __repr__(self):
        return f"<GateEvent {self.tip} container={self.container_id} {self.zaman}>"
