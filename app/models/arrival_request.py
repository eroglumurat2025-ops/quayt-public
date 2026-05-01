"""
Quayt - Gemi/Tren Yanasma Talebi (GYT) Modelleri
Faz 2C.1: GullsEye'in operasyon baslangic adimi.

Akis:
    1. Acente GYT acar (durum=acik)
    2. Liman onaylayinca durum=onaylandi (Berth allocation otomatik)
    3. Operasyon baslayinca durum=operasyonda
    4. Bitis: tamamlandi / kapali
    5. Iptal: iptal

Servis tipleri (GullsEye'de gordugumuz):
    konteyner / roro / ropax / genel_yuk / sivi_yuk / tren / proje
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, DateTime, Text, ForeignKey, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class ArrivalRequest(Base):
    """Gemi/Tren Yanasma Talebi (GYT)."""
    __tablename__ = "arrival_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # GYT-2026-NNNNNN auto
    talep_no: Mapped[str] = mapped_column(
        String(30), unique=True, nullable=False, index=True
    )

    # Durum: acik | onaylandi | operasyonda | tamamlandi | kapali | iptal
    durum: Mapped[str] = mapped_column(
        String(20), default="acik", nullable=False, index=True
    )

    # Servis tipi
    servis_tipi: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True
    )

    # Acente/Firma
    acente: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    liner_kodu: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Gemi/Tren bilgileri
    gemi_adi: Mapped[str] = mapped_column(String(100), nullable=False)
    imo: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    varis_sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    kalkis_sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Zaman
    eta: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    etd: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    talep_tarihi: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )
    onaylanma_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Yuk bilgileri
    yuk_tipi: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    yuk_miktar: Mapped[Optional[float]] = mapped_column(nullable=True)
    yuk_birimi: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # Berth atamasi (onaylandiginda olusur)
    berth_allocation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("berth_allocations.id"), nullable=True, index=True
    )

    # Vessel Call (sefer) baglantisi — talep onaylanip operasyona gecince
    # parent VesselCall yaratilir ve bu FK doldurulur.
    vessel_call_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    onaylayan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    iptal_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    berth_allocation = relationship("BerthAllocation")

    __table_args__ = (
        Index("ix_arr_durum_tarih", "durum", "talep_tarihi"),
        Index("ix_arr_servis_durum", "servis_tipi", "durum"),
    )

    def __repr__(self):
        return f"<GYT {self.talep_no} {self.gemi_adi} {self.durum}>"
