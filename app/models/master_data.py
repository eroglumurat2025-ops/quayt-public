"""
Quayt — Master Data (Yuk Cinsi, Paketleme Tipi) — Sprint 16

Acente ve 3.sahis taleplerinde kullanilan referans kayitlari.

Akis:
  1. Kullanici talep formunda dropdown gorur (tenant'a ait master kayitlar)
  2. Yeni bir deger yazarsa "+ ekle" linki ile master'a eklenir
  3. ad_normalize (lower+strip) ile dedup — "Demir cubuk" ve "demir CUBUK"
     ayni kabul edilir
  4. Kullanim_sayisi her referans verildiginde +1 (sik kullanilan ust sirada)

Bu detaylar talep onaylandiktan sonra:
  - CfsRequest.yuk_aciklama
  - WorkOrder.aciklama
  - El terminali ekrani
  ekranlarinda gorulur (snapshot olarak ServiceRequest'te tutulur).
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Integer, String, Text, Boolean, DateTime,
    ForeignKey, Index, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.dt import now_utc


class YukCinsi(Base):
    """Yuk cinsi master kaydi (Acente talep formundan biriktirilir)."""
    __tablename__ = "yuk_cinsleri"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    ad: Mapped[str] = mapped_column(String(150), nullable=False)
    # Lookup icin lower+strip — "Demir cubuk" / "demir CUBUK" ayni
    ad_normalize: Mapped[str] = mapped_column(
        String(150), nullable=False, index=True,
    )
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Sik kullanilan ust sirada
    kullanim_sayisi: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "ad_normalize", name="uq_yuk_cinsi_tenant_ad"),
    )

    def __repr__(self) -> str:
        return f"<YukCinsi {self.ad}>"


class PaketlemeTipi(Base):
    """Paketleme tipi master kaydi."""
    __tablename__ = "paketleme_tipleri"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    ad: Mapped[str] = mapped_column(String(150), nullable=False)
    ad_normalize: Mapped[str] = mapped_column(
        String(150), nullable=False, index=True,
    )
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    kullanim_sayisi: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "ad_normalize", name="uq_paketleme_tipi_tenant_ad"),
    )

    def __repr__(self) -> str:
        return f"<PaketlemeTipi {self.ad}>"


# ---- Helper ----

def _normalize(s: str) -> str:
    """Lookup normalize: lower + strip + collapse spaces."""
    if not s:
        return ""
    return " ".join(s.lower().strip().split())
