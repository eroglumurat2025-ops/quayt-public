"""
Quayt - Page Visit (Faz 2D)

Hangi modullerin ne kadar kullanildigini olcer:
  - Sidebar'daki "Sik Kullanilan" widget'i bu tablodan beslenir
  - Dashboard'da "Modul kullanim istatistigi" gosterilir
  - Audit/analitik amacli (BI/raporlama icin)

Kullanim:
  POST /api/usage/visit  body={"path": "/yard"}
  GET  /api/usage/most-used?limit=8
  GET  /api/usage/summary
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import Integer, String, DateTime, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PageVisit(Base):
    """Sayfa ziyareti kaydi — basit, append-only."""
    __tablename__ = "page_visits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Ziyaret edilen yol (orn '/yard', '/calculations', '/dashboard')
    path: Mapped[str] = mapped_column(String(120), nullable=False, index=True)

    # Insan dostu modül adı ('Yard', 'Hesaplar', 'Dashboard')
    modul_ad: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    # Kim ziyaret etti
    kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    rol: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    zaman: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    __table_args__ = (
        Index("ix_pv_path_zaman", "path", "zaman"),
        Index("ix_pv_kullanici_zaman", "kullanici", "zaman"),
    )

    def __repr__(self):
        return f"<PageVisit {self.path} {self.kullanici} {self.zaman}>"
