"""
Quayt - Event Log
Faz 2B.6: tum operasyonel olaylar tek bir audit/timeline'a kaydedilir.

Bu tablo:
  - Audit trail (kim ne zaman ne yapti)
  - Real-time event stream kaynagi (SSE)
  - Yard, Gate, Vezne, Tahakkuk, Berth modullerindeki onemli aksiyonlar
    record_event() helper'i ile buraya yazilir.

EventLog asla siliyenmez (audit gerekligi).
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import Integer, String, DateTime, Text, JSON, Index, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class EventLog(Base):
    """Sistem genelinde audit + real-time event kaydi."""
    __tablename__ = "event_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Olay turu — uygulama dilini takip eden semantic key
    # Ornekler:
    #   yard.assignment_created
    #   yard.assignment_released
    #   gate.gate_in
    #   gate.gate_out
    #   vezne.payment_collected
    #   vezne.payment_refunded
    #   invoice.created
    #   invoice.erp_sent
    #   berth.allocation_created
    #   weighing.recorded
    #   calculation.finalized
    tip: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    # Insanlara gosterilen kisa mesaj (Turkce)
    mesaj: Mapped[str] = mapped_column(String(500), nullable=False)

    # Hangi entity (orn 'calculation', 'yard_slot', 'invoice')
    entity_tipi: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)

    # Ek detaylar (JSON) — olaya gore degisken alanlar
    detaylar: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Kim yapti
    kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)

    # Onemlilik / kategori — UI'da rozet rengi belirler
    # 'info'  (default) | 'success' | 'warning' | 'danger'
    seviye: Mapped[str] = mapped_column(
        String(10), default="info", nullable=False
    )

    zaman: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    __table_args__ = (
        Index("ix_event_zaman_tip", "zaman", "tip"),
        Index("ix_event_entity", "entity_tipi", "entity_id"),
    )

    def __repr__(self):
        return f"<Event {self.tip} {self.zaman}>"
