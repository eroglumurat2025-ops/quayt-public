"""
Quayt - Email Log

Gonderilen tum e-postalarin audit kaydi.
Email adapter mock mode'da bile DB'ye yazar (development'ta gormek icin).
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import Integer, String, DateTime, Text, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.dt import now_utc


class EmailLog(Base):
    """Gonderilen / sirada bekleyen e-posta kaydi."""
    __tablename__ = "email_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Alıcılar (virgülle ayrılmış)
    alici: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    cc: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Konu + içerik
    konu: Mapped[str] = mapped_column(String(300), nullable=False)
    icerik: Mapped[str] = mapped_column(Text, nullable=False)
    icerik_html: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Şablon kodu (örn 'demo_request', 'tenant_signup', 'trial_expiry')
    sablon: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    # Durum: 'queued' | 'sent' | 'failed' | 'mock'
    durum: Mapped[str] = mapped_column(String(20), default="queued", nullable=False, index=True)
    hata_mesaji: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Tetikleyen entity
    entity_tipi: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Adapter (smtp/sendgrid/mock)
    provider: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    olusturulma: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    gonderim_zamani: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_email_durum_zaman", "durum", "olusturulma"),
    )

    def __repr__(self):
        return f"<Email {self.sablon} {self.alici} {self.durum}>"
