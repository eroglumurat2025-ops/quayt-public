"""
Quayt - Vessel Call (Sefer / Port Call) Models

Bir 'sefer' = bir geminin tek bir limana ugragi. Tum operasyonel kayitlar
(manifest, berth allocation, NOR, SOF, stowage, moves, hizmetler)
bu parent kayda baglanir.

Yasam dongusu state machine:
    pre_arrival   - ETA bildirildi, gemi henuz uzakta
    anchored      - demir alaninda
    alongside     - yanasti (BerthAllocation aktif)
    working       - operasyon devam ediyor (NOR kabul + ilk move)
    shifted_anchor- operasyon kesildi, demire cikti (yeni yanasma bekleniyor)
    departed      - cikis yapti
    cancelled     - iptal

shifted_anchor durumundan tekrar 'alongside'a donulebilir (yeni BerthAllocation).
Bu sayede 1 sefer x N yanasma desteklenir (operasyon yarida kesilirse).
"""

from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Integer, String, Float, DateTime, Text,
    ForeignKey, Boolean, Index, JSON,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.dt import now_utc


# Gemi tipi (operasyon detayi belirler)
GEMI_TIPLERI = ("container", "bulk", "liquid", "roro", "general")

# State machine — geçerli geçişler
DURUM_GECISLERI = {
    "pre_arrival":     ("anchored", "alongside", "cancelled"),
    "anchored":        ("alongside", "departed", "cancelled"),
    "alongside":       ("working", "shifted_anchor", "departed"),
    "working":         ("alongside", "shifted_anchor", "departed"),
    "shifted_anchor":  ("alongside", "departed"),
    "departed":        (),
    "cancelled":       (),
}


class VesselCall(Base):
    """Bir gemi seferi (port call). Tum operasyonel kayitlarin parent'i."""
    __tablename__ = "vessel_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Gemi referansi
    vessel_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessels.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )

    # Tip — operasyon detay tablosunu belirler (container/bulk/liquid/roro)
    tip: Mapped[str] = mapped_column(
        String(20), default="container", nullable=False, index=True,
    )

    # Sefer no (acente bildirimi) ve voyage no (charterer)
    sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    voyage_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # ============ Zaman ============
    # Estimated (planned)
    eta: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    etb: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # est. time of berthing
    etso: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # est. start of operation
    etd: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Actual
    ata: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    atb: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    atso: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    atd: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # ============ Acente / Master ============
    agent_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    master_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    # ============ Voyage rotasi ============
    port_of_origin: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    port_of_destination: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    # ============ Tonaj snapshot (vessel master'dan farkli olabilir bu seferde) ============
    gross_tonnage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    deadweight: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    arrival_draft_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    departure_draft_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # ============ State ============
    durum: Mapped[str] = mapped_column(
        String(30), default="pre_arrival", nullable=False, index=True,
        server_default="pre_arrival",
    )

    # Notlar — operasyonel
    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Audit
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc)
    created_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # ============ Relationships ============
    vessel = relationship("Vessel", foreign_keys=[vessel_id])
    agent = relationship("Customer", foreign_keys=[agent_id])
    events: Mapped[list["VesselCallEvent"]] = relationship(
        "VesselCallEvent", back_populates="vessel_call",
        cascade="all, delete-orphan",
        order_by="VesselCallEvent.timestamp",
    )
    nors: Mapped[list["NoticeOfReadiness"]] = relationship(
        "NoticeOfReadiness", back_populates="vessel_call",
        cascade="all, delete-orphan",
    )
    sofs: Mapped[list["StatementOfFacts"]] = relationship(
        "StatementOfFacts", back_populates="vessel_call",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_vessel_calls_vessel_eta", "vessel_id", "eta"),
        Index("ix_vessel_calls_durum_eta", "durum", "eta"),
    )

    def __repr__(self) -> str:
        return (
            f"<VesselCall id={self.id} vessel={self.vessel_id} "
            f"sefer={self.sefer_no} durum={self.durum}>"
        )


class VesselCallEvent(Base):
    """VesselCall durum/yasam dongusu eventleri.

    Her durum degisikligi, NOR olayi, manuel not eklendiginde bir kayit acilir.
    Statement of Facts (SOF) raporu bu eventlerden uretilir.
    """
    __tablename__ = "vessel_call_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    # Event tipi:
    #   durum_change       - state machine gecisi
    #   nor_tendered       - NOR verildi
    #   nor_accepted       - NOR kabul
    #   nor_rejected       - NOR red
    #   manuel             - operatorun ekledigi serbest not
    #   ais_zone_change    - AIS pozisyonundan otomatik tespit
    #   pilot_on_board     - pilot bindi
    #   pilot_off          - pilot indi
    #   first_line         - ilk halat verildi
    #   last_line          - son halat alindi
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)

    from_durum: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    to_durum: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)

    timestamp: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True,
    )

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Bagli olabilen FK'ler — opsiyonel (event'in ilgili oldugu kayit)
    berth_allocation_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("berth_allocations.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    vessel_call: Mapped["VesselCall"] = relationship("VesselCall", back_populates="events")

    __table_args__ = (
        Index("ix_vc_event_call_time", "vessel_call_id", "timestamp"),
    )


class NoticeOfReadiness(Base):
    """NOR — kaptan tarafindan operasyon hazirligi bildirimi.

    Acente NOR'u terminal'e iletir; operasyon planlamacisi kabul eder.
    Bir sefer icin birden fazla NOR olabilir (ornegin red sonrasi yeni NOR).
    """
    __tablename__ = "notice_of_readiness"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    # Tendered (acentenin verdiği)
    tendered_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    tendered_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)

    # Accepted/Rejected
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    accepted_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    rejected_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    reject_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Orijinal NOR dosyasi (PDF/email'den export)
    dosya_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)

    vessel_call: Mapped["VesselCall"] = relationship("VesselCall", back_populates="nors")


class StatementOfFacts(Base):
    """SOF — sefer boyunca olan tum olaylarin zaman cizelgesi raporu.

    VesselCallEvent'lerden generate edilir. Acente/charterer'a gonderilir,
    laytime hesabinda kullanilir.
    """
    __tablename__ = "statement_of_facts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vessel_call_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    hazirlanan_tarih: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False,
    )
    hazirlayan_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # JSON timeline — VesselCallEvent'lerden snapshot
    # [{event_type, from_durum, to_durum, timestamp, notlar}, ...]
    olaylar: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # Generated PDF / dosya path
    dosya_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Mühür — son hali kilit (acenteye gonderildikten sonra immutable)
    muhurlu: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    muhur_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    vessel_call: Mapped["VesselCall"] = relationship("VesselCall", back_populates="sofs")
