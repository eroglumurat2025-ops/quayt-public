"""
Quayt — Kapali Depo (Closed Warehouse) Modeli

Yard'dan farkli olarak kapali depolar bina seklinde, m² + kapasite ile
yonetilir. Block-slot-tier yapisi yok; raf/lot yapisi olabilir.

Tipik kullanim:
  - CFS aktarma kapali depo talepleri
  - Hassas yuk depolama (kuru gida, elektronik vb.)
  - Gumruk antrepo (depocu hizmeti)
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Integer, String, Boolean, ForeignKey, Float, Text, DateTime,
    UniqueConstraint, Index,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.utils.dt import now_utc


class ClosedWarehouse(Base):
    """Kapali depo (bina) — m² ve kapasite ile yonetim.

    Tipik kullanim: CFS aktarma kapali depo, hassas yuk, gumruk antrepo.
    """
    __tablename__ = "closed_warehouses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False, default=1, index=True,
    )

    kod: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    ad: Mapped[str] = mapped_column(String(200), nullable=False)
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Boyut (m cinsinden) — m² otomatik hesaplanir
    en_m: Mapped[float] = mapped_column(Float, nullable=False)
    boy_m: Mapped[float] = mapped_column(Float, nullable=False)
    yukseklik_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    alan_m2: Mapped[float] = mapped_column(Float, nullable=False)  # en × boy
    hacim_m3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # en × boy × yukseklik

    # Kapasite (manuel — palet, ton, koli vb.)
    kapasite: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    kapasite_birimi: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True,
    )  # 'palet', 'ton', 'koli', 'm3'

    # Tipi (depocu kategorisi)
    tip: Mapped[str] = mapped_column(
        String(30), default="genel", nullable=False, index=True,
    )  # 'genel', 'gumrukle_antrepo', 'sogutma', 'tehlikeli', 'gida'

    # Yer/lokasyon
    lokasyon: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    rıhtım_yakinlik_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Durum
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    durum: Mapped[str] = mapped_column(
        String(20), default="bos", nullable=False, index=True,
    )  # 'bos', 'kismen_dolu', 'dolu', 'bakim'

    # Notlar
    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc,
    )
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "kod", name="uq_warehouse_tenant_kod"),
        Index("ix_warehouse_tenant_aktif", "tenant_id", "aktif"),
    )

    def __repr__(self):
        return f"<ClosedWarehouse #{self.id} {self.kod} {self.ad} ({self.alan_m2}m²)>"


class WarehouseLot(Base):
    """Kapali depodaki yuk lotlari — FIFO ardiye hesabi icin.

    Her giriş bir 'lot' olusturur. Ayni yuk türü/musteri farkli zamanlarda
    girerse farkli lot olur. Cikis FIFO (ilk giren ilk cikar) mantigiyla
    yapilir — ardiye hesabi en eski lot'tan baslar.
    """
    __tablename__ = "warehouse_lots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False, default=1, index=True,
    )

    warehouse_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("closed_warehouses.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    # Lot kimlik
    lot_no: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    # Yuk
    yuk_cinsi: Mapped[str] = mapped_column(String(150), nullable=False)
    paketleme_tipi: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    miktar: Mapped[float] = mapped_column(Float, nullable=False)
    miktar_birimi: Mapped[str] = mapped_column(
        String(20), nullable=False, default="palet",
    )  # 'palet', 'ton', 'koli', 'kg'

    # Müsteri
    customer_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    bl_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)

    # FIFO icin kritik tarihler
    giris_tarihi: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, index=True,
    )
    cikis_tarihi: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, index=True,
    )

    # Durum
    durum: Mapped[str] = mapped_column(
        String(20), default="depoda", nullable=False, index=True,
    )  # 'depoda', 'kismen_cikis', 'cikti'

    # Kalan miktar (kismi cikis sonrasi)
    kalan_miktar: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Notlar
    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    __table_args__ = (
        Index("ix_lot_warehouse_durum", "warehouse_id", "durum"),
        Index("ix_lot_customer_giris", "customer_id", "giris_tarihi"),
    )

    def __repr__(self):
        return f"<WarehouseLot #{self.id} {self.lot_no} {self.yuk_cinsi} {self.miktar}{self.miktar_birimi}>"
