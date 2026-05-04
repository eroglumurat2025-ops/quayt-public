"""
Quayt - CFS (Container Freight Station) Modelleri
Faz 2C.2

Stuffing  : bos konteyner + yuk -> dolu konteyner cikar
Stripping : dolu konteyner -> yuk depola, bos konteyner cikar
Transit   : transit yuk operasyonu
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, Float, DateTime, Text, ForeignKey, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CfsRequest(Base):
    __tablename__ = "cfs_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    talep_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)

    # Tip: stuffing | stripping | transit
    tip: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # Durum: acik | onaylandi | operasyonda | duraklatildi | tamamlandi |
    #        iptal | reddedildi
    # Sprint 16 ek: duraklatildi (operasyonda -> mola), reddedildi (acik -> red)
    durum: Mapped[str] = mapped_column(
        String(20), default="acik", nullable=False, index=True
    )

    # Acente/3.sahis musteri talebinden geldiyse SR linki (Faz 11a)
    service_request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("service_requests.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Konteyner referansi (stripping icin dolu konteyner, stuffing icin bos)
    container_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("containers.id"), nullable=True, index=True
    )
    konteyner_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # Musteri/Acente
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )
    acente: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Yuk bilgileri
    yuk_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    toplam_agirlik_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    paket_sayisi: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    hs_kod: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    rejim: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # ihrac/ithal/transit

    # Zaman
    talep_tarihi: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    operasyon_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    tamamlanma_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    onaylayan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Faz 15a — Saha puantorune atama (vardiya amiri tarafindan)
    atanan_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Sprint 16 ek — Duraklat / iptal / reddet
    duraklatildi_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    # Duraklat / iptal / reddet sebebi (durum'a gore yorumlanir)
    son_durum_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    container = relationship("Container")
    customer = relationship("Customer")

    __table_args__ = (
        Index("ix_cfs_durum_tarih", "durum", "talep_tarihi"),
    )

    def __repr__(self):
        return f"<CFS {self.talep_no} {self.tip} {self.durum}>"
