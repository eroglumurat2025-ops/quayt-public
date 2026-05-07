"""
Quayt — Vessel Services (Yardimci Hizmetler)

Sefer bazli yardimci hizmet kayitlari — tek tabloda generic, hizmet tipine
gore JSON detay:

  pilot          — pilot ucu, alma/birakma noktasi, sure
  tug            — romork sayisi, sure, motor gucu
  bunker         — yakit turu (HFO/MDO/MGO), litre/ton, dehydrate
  provision      — provizyon kalemleri (gida, su)
  water          — tatli su tedariki (ton)
  waste_marpol   — atik tedarigi (slop/garbage/oil), MARPOL
  lashing        — sabitleme isi (twist lock, lashing rod, saat)
  pilotage_tax   — kilavuzluk vergi
  other          — serbest

Tahakkuk entegrasyonu (sonraki sprint):
  VesselService -> Calculation -> Invoice
"""

from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Integer, String, Float, DateTime, Text, Boolean,
    ForeignKey, Index, JSON,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.dt import now_utc


HIZMET_TIPLERI = (
    "pilot", "tug", "bunker", "provision", "water",
    "waste_marpol", "lashing", "pilotage_tax", "other",
)
HIZMET_DURUMLARI = ("planlandi", "verildi", "faturali", "iptal")
PARA_BIRIMLERI = ("TRY", "USD", "EUR", "GBP")


class VesselService(Base):
    """Bir sefer icin yardimci hizmet kaydi."""
    __tablename__ = "vessel_services"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    hizmet_tipi: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True,
    )

    # Tedarikci — Customer tablosundan (acente, romorkor sirketi, bunker firmasi)
    tedarikci_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    tedarikci_unvan: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True,
    )  # snapshot — tedarikci silinse bile gorunur

    # Zaman
    basla: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Miktar — birim hizmet tipine gore degisir (saat, litre, m3, adet, kg, ton)
    miktar: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    birim: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    birim_fiyat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Tutar (manuel veya miktar*birim_fiyat)
    tutar: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    para_birimi: Mapped[str] = mapped_column(
        String(5), default="TRY", nullable=False,
    )

    # Tipe ozel detaylar JSON olarak (esnek)
    # Ornegin pilot: {pilot_adi, alma_noktasi_lat/lon, birakma_lat/lon}
    # Ornegin bunker: {yakit_turu: 'MGO', yogunluk_g_l: 0.85, hf_kg: 25000}
    detay: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Durum + fatura
    durum: Mapped[str] = mapped_column(
        String(20), default="planlandi", nullable=False, index=True,
    )
    fatura_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    invoice_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Audit
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    __table_args__ = (
        Index("ix_vessel_service_call_tipi", "vessel_call_id", "hizmet_tipi"),
    )
