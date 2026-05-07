"""
Quayt — EDI/ERP Outbox Pattern (Faz 18)

Dis sistemlere (Turk Gumruk, SAP/Logo/Mikro ERP, VTS, vb.) gonderim icin
guvenilir kuyruk. Outbox pattern:

  1. Yerel transaction icinde mesaj outbox'a yazilir (atomik)
  2. Dispatcher worker outbox'tan alip dis sisteme gonderir
  3. Basarisiz olursa retry (exponential backoff)
  4. Belli sayida deneme sonrasi DLQ (dead letter queue)

Avantaj: Dis sistem yavas/dusuk olsa bile, ana islem etkilenmez. Mesaj
guvenilir sekilde teslim edilir.

Tipik kullanim:
  - Tahakkuk kesinlestirme -> ERP'ye invoice push
  - Vessel arrival -> VTS bildirimi
  - Container gate-in -> Gumruk EDI (BAGS)
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, JSON, Boolean,
    Index, ForeignKey,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.dt import now_utc


class OutboxMessage(Base):
    """Dis sisteme gonderilecek mesaj kuyrugu (Faz 18).

    Status akisi:
      pending  -> ilk olusturulan
      sending  -> dispatcher su an gonderiyor
      sent     -> basariyla teslim edildi
      failed   -> tum retry'lar tukendi (DLQ)
      cancelled -> manuel iptal
    """
    __tablename__ = "outbox_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False, default=1, index=True,
    )

    # Hedef sistem
    target: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True,
    )
    # 'gumruk_edi' | 'erp_logo' | 'erp_sap' | 'erp_mikro' | 'vts' | 'webhook'

    # Mesaj tipi (target icinde)
    message_type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True,
    )
    # 'invoice_push' | 'vessel_arrival' | 'gate_in' | 'gate_out' | ...

    # Payload (JSON — XML/CSV de string olarak burada saklanabilir)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)

    # Endpoint (varsa) — webhook URL gibi
    endpoint_url: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True,
    )

    # Status
    status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False, index=True,
    )

    # Retry sayisi + son deneme
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    next_attempt_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, index=True,
    )

    # Sonuc
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    response_data: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Idempotency key (ayni isi tekrar yapma)
    idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, unique=True, index=True,
    )

    # Audit
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    __table_args__ = (
        Index("ix_outbox_status_next", "status", "next_attempt_at"),
        Index("ix_outbox_target_type", "target", "message_type"),
    )

    def __repr__(self):
        return f"<OutboxMessage #{self.id} {self.target}/{self.message_type} {self.status}>"
