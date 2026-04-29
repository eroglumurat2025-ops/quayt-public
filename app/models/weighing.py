"""
Quayt - Kantar / VGM Modulleri

T.C. Denizcilik Genel Mudurlugu standardinda Konteyner Dogrulanmis
Brut Agirlik (VGM = Verified Gross Mass) belgesi.

Iki tablo:
    KantarFirma   — kantar firmasi master data (vergi no, unvan, kantar no,
                    DGM operator no, lokasyon). Bir liman 1+ kantar firmasi
                    ile calisir. Her kayit secilen kantar firmasini snapshot'lar.
    WeighingTicket — bir VGM tartim kaydi. Resmi belge formati ile birebir.

DBA Belge No formati: KKKK-YYYYMMDD-NNNN  (kantar_no, tarih, sira)
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey, Index, Text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.dt import now_utc


class KantarFirma(Base):
    """
    Kantar firmasi master data — DGM lisansli kantar isletmesi.
    Birden fazla kantar firmasi tanimlanabilir; tartimda secilir.
    """
    __tablename__ = "kantar_firmalari"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    vergi_no: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    unvan: Mapped[str] = mapped_column(String(200), nullable=False)
    operator_no: Mapped[str] = mapped_column(
        String(50), nullable=False,
        comment="DGM lisans no (orn: DGM.1102560.Y-1.35.385)",
    )
    kantar_no: Mapped[str] = mapped_column(String(20), nullable=False)
    lokasyon: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    yontem: Mapped[str] = mapped_column(
        String(20), default="yontem1", nullable=False,
        comment="VGM yontemi: yontem1 (direkt tartim) | yontem2 (hesaplanmis)",
    )

    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc, nullable=False
    )

    def __repr__(self):
        return f"<KantarFirma {self.unvan} (no={self.kantar_no})>"


class WeighingTicket(Base):
    """
    Bir VGM tartim kaydi — Resmi T.C. DBA belgesinin tum alanlari.
    PDF ciktida goruldugu sekilde 1:1 alan eslemesi.
    """
    __tablename__ = "weighing_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # ============ Belge bilgisi ============
    dba_belge_no: Mapped[str] = mapped_column(
        String(30), unique=True, nullable=False, index=True,
        comment="DBA Belge No (otomatik): kantar_no + YYYYMMDD + sira",
    )
    tartim_tarihi: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    # ============ Kantar firma snapshot (tartim aninda) ============
    kantar_firma_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("kantar_firmalari.id"), nullable=True, index=True,
    )
    kantar_vergi_no: Mapped[str] = mapped_column(String(20), nullable=False)
    kantar_unvan: Mapped[str] = mapped_column(String(200), nullable=False)
    kantar_operator_no: Mapped[str] = mapped_column(String(50), nullable=False)
    kantar_no: Mapped[str] = mapped_column(String(20), nullable=False)
    yontem: Mapped[str] = mapped_column(String(20), default="yontem1", nullable=False)
    lokasyon: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # ============ Konteyner ============
    container_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("containers.id"), nullable=True, index=True
    )
    konteyner_no: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    pay_load_kg: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # max yuk
    dara_kg: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # ⭐ Doğrulanmış Brüt Ağırlık — VGM degeri
    dogrulanmis_brut_kg: Mapped[int] = mapped_column(Integer, nullable=False)

    # ============ Yukleme ============
    yuklenecegi_terminal: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    yukleten_vergi_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    yukleten_unvan: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # ============ Operator (kantar gorevlisi) ============
    operator_tc: Mapped[Optional[str]] = mapped_column(String(11), nullable=True)
    operator_ad: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # ============ Arac ============
    arac_plaka: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    arac_bos_kg: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # ============ Foto (opsiyonel) ============
    foto1_path: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    foto2_path: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    # ============ Notlar / durum ============
    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    durum: Mapped[str] = mapped_column(
        String(20), default="kesin", nullable=False, index=True,
        comment="taslak | kesin | iptal",
    )

    # ============ Yetki ============
    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    iptal_eden: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    iptal_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc, nullable=False
    )

    kantar_firma = relationship("KantarFirma")
    container = relationship("Container")

    __table_args__ = (
        Index("ix_weighing_tarih_durum", "tartim_tarihi", "durum"),
    )

    def __repr__(self):
        return f"<WeighingTicket {self.dba_belge_no} {self.konteyner_no} {self.dogrulanmis_brut_kg}kg>"
