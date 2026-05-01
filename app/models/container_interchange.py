"""
Quayt - Konteyner Interchange (EIR — Equipment Interchange Receipt)

Gate'ten giris/cikis sirasinda konteynerin fiziksel durumunu kaydeder.
Mührü var mi? Bolgesel hasar var mi? Genel durum nedir?

Standart EIR formu (ISO/uluslararasi liman pratigi):
    1. Mühür kontrolu (saglam / kirik / yok)
    2. 6 bolge durumu (on, arka, sol, sag, ust, alt) + ic
    3. Genel sinif: A (temiz) | B (hafif) | C (orta) | D (agir hasar)
    4. Notlar / foto referanslari

Bir GateEvent'e en fazla 1 interchange kaydi eklenir (1-to-1 unique FK).
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Integer, String, Boolean, DateTime, ForeignKey, Text, JSON, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.dt import now_utc


class ContainerInterchange(Base):
    """
    Konteyner Interchange Receipt (EIR) — gate'ten gecisin fiziksel
    durum kaydi. GateEvent ile 1-to-1.
    """
    __tablename__ = "container_interchanges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # GateEvent ile bagi — gate'ten gecirsen NOT NULL olmali, saha ops
    # (ship-side discharge inspection) icin NULL. Partial unique index
    # __table_args__ icinde tanimli (gate_event_id IS NOT NULL ise unique).
    # Bu sayede alembic check drift vermez.
    gate_event_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("gate_events.id", ondelete="CASCADE"),
        nullable=True,
    )

    # Kaynak: gate'ten mi geliyor yoksa saha ops (gemi yaninda) mi
    kaynak: Mapped[str] = mapped_column(
        String(20), default="gate", nullable=False, index=True,
    )

    # Vessel call referansi (saha ops icin) — operasyonel takip
    vessel_call_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("vessel_calls.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Konteyner snapshot (gate event'i ile uyumlu olmasi icin)
    konteyner_no: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # ============ Muhur (seal) ============
    muhur_var: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    muhur_no: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # 'saglam' (intact) | 'kirik' (broken) | 'yok' (none)
    muhur_durumu: Mapped[str] = mapped_column(
        String(20), default="yok", nullable=False, index=True,
    )

    # ============ Bolgesel kontrol ============
    # Her bolge: hasarli (bool) + aciklama (text). UI checkbox + textarea.
    on_hasarli: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    on_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    arka_hasarli: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    arka_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sol_hasarli: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sol_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sag_hasarli: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sag_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ust_hasarli: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ust_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    alt_hasarli: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    alt_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Ic kontrol (sadece bos konteyner icin anlamli)
    ic_temiz: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    ic_aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ============ Genel sinif ============
    # 'A_temiz' | 'B_hafif' | 'C_orta' | 'D_agir'
    genel_durum: Mapped[str] = mapped_column(
        String(20), default="A_temiz", nullable=False, index=True,
    )

    # Hasar fotograflari (path listesi — sonradan upload icin yer ayrildi)
    foto_paths: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc, nullable=False,
    )

    gate_event = relationship("GateEvent")

    __table_args__ = (
        Index("ix_interchange_genel_durum", "genel_durum"),
        # Partial unique — sadece gate'ten gelen kayitlarda gate_event_id unique
        # (saha ops kayitlari NULL olabilir, NULL'lar uniqueness'i bozmaz)
        Index(
            "ix_container_interchanges_gate_event_id",
            "gate_event_id",
            unique=True,
            postgresql_where="gate_event_id IS NOT NULL",
        ),
    )

    @property
    def hasarli_bolge_sayisi(self) -> int:
        """Hasarli bolgelerin sayisi (UI rapor icin)."""
        flags = [
            self.on_hasarli, self.arka_hasarli, self.sol_hasarli,
            self.sag_hasarli, self.ust_hasarli, self.alt_hasarli,
        ]
        return sum(1 for f in flags if f)

    def __repr__(self):
        return f"<ContainerInterchange gate_event={self.gate_event_id} {self.konteyner_no} {self.genel_durum}>"
