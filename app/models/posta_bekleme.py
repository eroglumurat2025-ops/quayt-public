"""
Quayt — Posta Bekleme (Sprint 16 Faz III)

Operasyon sirasinda ortaya cikan bekleme kayitlari:
  - Yagmur / hava kosullari
  - Ekipman arizasi
  - Gumruk evraki
  - Forklift / ekipman bekleme
  - Trafik / tedarikci gec kalmasi
  - vs.

Puantor bekleme baslat -> bekleme bitir; dakika otomatik hesaplanir.
CFS tamamlandiginda toplam dakika -> tam saate yukari yuvarlanir
-> POSTA_BEKLEME hizmet kodlu CalculationItem olarak tahakkuga eklenir.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Integer, String, DateTime, Text, ForeignKey, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.dt import now_utc


class PostaBekleme(Base):
    """Operasyon sirasinda bekleme kaydi.

    Durum:
      - devam_ediyor: bekleme baslatilmis, henuz bitmemiş
      - tamamlandi:   bekleme bitirilmis, dakika hesaplanmis

    Tahakkuk:
      CFS complete sirasinda tum tamamlanmis posta_bekleme kayitlari
      toplam dakika -> ceil(dakika/60) saat -> POSTA_BEKLEME tarifesi
      ile CalculationItem olarak tahakkuga eklenir.
    """
    __tablename__ = "posta_bekleme"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Parent: CFS request (zorunlu) + opsiyonel container satiri
    cfs_request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("cfs_requests.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    cfs_container_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("cfs_containers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Puantor (kayit eden)
    puantor_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # Vardiya snapshot (talepten kopyalanan: '1' veya '2')
    vardiya: Mapped[Optional[str]] = mapped_column(String(1), nullable=True)

    # Bekleme sebebi (zorunlu)
    sebep: Mapped[str] = mapped_column(Text, nullable=False)

    # Zaman damgalari
    baslangic_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    bitis_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Hesaplanan dakika (bitis_at set olunca)
    dakika: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Durum
    durum: Mapped[str] = mapped_column(
        String(20), default="devam_ediyor", nullable=False, index=True,
    )

    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    cfs_request = relationship("CfsRequest")
    cfs_container = relationship("CfsContainer")

    def __repr__(self):
        return (
            f"<PostaBekleme #{self.id} cfs={self.cfs_request_id} "
            f"{self.durum} {self.dakika or '?'}dk>"
        )
