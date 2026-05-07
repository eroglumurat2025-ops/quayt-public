"""
Quayt — Web Push Subscription Modeli (Faz 19)

Tarayici Web Push API ile sunucuya abonelik gonderir. Sunucu Push Service
(Mozilla, Google FCM) uzerinden cihaza bildirim push'lar.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, ForeignKey, Index,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.dt import now_utc


class PushSubscription(Base):
    """Kullanici tarayici/cihaz abonelig.

    Endpoint + auth keys (p256dh + auth) Web Push standardi.
    """
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False, default=1, index=True,
    )

    # Web Push subscription bilgileri
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh_key: Mapped[str] = mapped_column(Text, nullable=False)
    auth_key: Mapped[str] = mapped_column(Text, nullable=False)

    # Cihaz/tarayici bilgisi (kullanici icin gosterim)
    user_agent: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    cihaz_ad: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )
    last_used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True,
    )

    __table_args__ = (
        Index("ix_push_sub_user_aktif", "user_id", "aktif"),
    )

    def __repr__(self):
        return f"<PushSubscription #{self.id} user={self.user_id} aktif={self.aktif}>"
