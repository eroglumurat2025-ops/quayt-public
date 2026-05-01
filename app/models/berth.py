"""
Quayt - Berth (Iskele/Rihtim) Yonetim Modelleri
Faz 2B.3: rihtim listesi + gemi yanasma planlamasi (Gantt chart icin temel).

Yapisi:
    Berth                          — fiziksel rihtim (Pier 01, Pier 6 A, vs.)
        └─ BerthAllocation         — gemi atamasi (basla/bitis tarihi, durum)

Atama durumlari (durum):
    'planli'      — gelecekte planli yanaşma
    'yanasti'     — gemi şu anda burada (etd verilmiş ama henüz cikis yok)
    'tamamlandi'  — yanaşma sona erdi (cikti)
    'iptal'       — atama iptal edildi
    'demir'       — gemi demirde bekliyor (rihtim degil ama 'ANCHORED'
                    sanal Berth olarak temsil edilebilir)

Servis tipi (servis_tipi): GullsEye'deki 'servise göre renklendir' filtresine
karsilik gelir. Albayrak demosu için: konteyner / genel_yuk / sivi / roro /
ropax / tren — UI renk paleti.

Cakisma kontrolu: ayni berth'te ayni anda 1 yanaşma olur (DB constraint
yerine API tarafında kontrol; iki gemi ust uste deniyle nadiren olabilir
ama hata mesaji aciklayici olur).
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import (
    Integer, String, Float, DateTime, Text, Boolean,
    ForeignKey, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Berth(Base):
    """Rihtim/Iskele (master data)."""
    __tablename__ = "berths"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Kullaniciya gorunen kod (orn 'PIER-01', 'PIER-6A', 'ANCHORED')
    kod: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    ad: Mapped[str] = mapped_column(String(100), nullable=False)

    # Tip:
    #  'rihtim' — fiziksel yanaşma noktası (default)
    #  'demir'  — demirde bekleme alani (ANCHORED)
    #  'peron'  — RoRo / RoPax peron
    #  'sivi'   — sıvı yük rıhtımı
    tip: Mapped[str] = mapped_column(
        String(20), default="rihtim", nullable=False, index=True
    )

    # Fiziksel ozellikler (opsiyonel, planlamada filter icin)
    uzunluk_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    derinlik_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_grt: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_loa_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Gantt ekraninda satir sirasi
    sira: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    allocations: Mapped[list["BerthAllocation"]] = relationship(
        "BerthAllocation",
        back_populates="berth",
        order_by="BerthAllocation.basla",
    )

    def __repr__(self):
        return f"<Berth {self.kod} ({self.tip})>"


class BerthAllocation(Base):
    """
    Bir gemi atamasi: hangi rihtim, hangi zaman araligi, hangi durum.
    Gantt chart'taki bir cubuk = bir BerthAllocation.
    """
    __tablename__ = "berth_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Optimistic locking — Berth Gantt'ta concurrent yanasma duzenleme
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}

    berth_id: Mapped[int] = mapped_column(
        ForeignKey("berths.id"), nullable=False, index=True
    )

    # Vessel FK opsiyonel — saatlik bekleme demir alaninda gemi tanimlanmadan
    # da plana eklenebilir (sadece serbest text vessel_name ile).
    vessel_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("vessels.id"), nullable=True, index=True
    )
    # Snapshot (vessel sicilinde olmayan eski gemiler icin)
    vessel_name: Mapped[str] = mapped_column(String(100), nullable=False)
    sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    imo: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    acente: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # Zaman araligi (yanasma takvimi)
    basla: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    bitis: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)

    # Gercek olaylar (ETA/ETD'den ayri, sahada ne oldu)
    eta: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    etd: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ata: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # actual arrival
    atd: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # actual departure

    # Durum: planli / yanasti / tamamlandi / iptal / demir
    durum: Mapped[str] = mapped_column(
        String(20), default="planli", nullable=False, index=True
    )

    # Gemi servis tipi (GullsEye 'servise göre renklendir' filtresi)
    # konteyner / genel_yuk / sivi / roro / ropax / tren / proje
    servis_tipi: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True, index=True
    )

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Vessel Call (sefer) baglantisi — bir sefer N yanasma olabilir
    # (operasyon yarida kesilip demire cikip tekrar yanasma).
    vessel_call_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    berth: Mapped["Berth"] = relationship("Berth", back_populates="allocations")
    vessel: Mapped[Optional["Vessel"]] = relationship("Vessel")

    __table_args__ = (
        Index("ix_alloc_berth_zaman", "berth_id", "basla", "bitis"),
        Index("ix_alloc_durum_zaman", "durum", "basla"),
    )

    def __repr__(self):
        return f"<BerthAllocation berth={self.berth_id} {self.vessel_name} {self.basla}-{self.bitis}>"
