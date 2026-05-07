"""
Quayt - Invoice Models
Faturalar ve fatura kalemleri.

Bir Calculation (hesap) bir veya daha fazla Invoice (fatura) cikarabilir.
Fatura kayitlari snapshot mantigiyla calisir: olusturuldugunda musteri/gemi/
kalem bilgileri kaydedilir ve bir daha degismez. Hesap sonradan duzenlense
bile fatura aynen kalir (vergi/audit guvenligi).
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional
from sqlalchemy import (
    Integer, String, Float, DateTime,
    ForeignKey, Text, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Invoice(Base):
    """
    Fatura - bir hesabin tahsilat icin basilan kaydi.
    Olusturuldugunda 'kesinlesmis' duruma girer ve degistirilemez.
    Hatali ise iptal edilir, yenisi cikarilir.
    """
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )

    # Optimistic locking — Tahakkuk muhasebe acisindan kritik, race condition yasak.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}

    # Unique invoice number, e.g. FTR-2026-0001
    fatura_no: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)

    # Linked calculation
    calculation_id: Mapped[int] = mapped_column(
        ForeignKey("calculations.id"), nullable=False, index=True
    )

    # Issue date
    tarih: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    # Customer snapshot (frozen at invoice time)
    musteri_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )
    musteri_unvan: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    musteri_vergi_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    musteri_vergi_dairesi: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    musteri_adres: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Ship snapshot
    gemi_adi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    sefer_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Calculation header snapshot
    ref_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Tax / FX
    kdv_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    kur_usd_tl: Mapped[float] = mapped_column(Float, default=38.5, nullable=False)
    kur_eur_usd: Mapped[float] = mapped_column(Float, default=1.08, nullable=False)

    # Totals (immutable)
    ara_toplam_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    kdv_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    genel_toplam_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    genel_toplam_tl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Local status: kesinlesmis / iptal (Quayt ic kayit durumu)
    durum: Mapped[str] = mapped_column(
        String(20), default="kesinlesmis", nullable=False, index=True
    )

    iptal_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    iptal_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    iptal_yapan: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Acente onay akisi (yeni): tarife birimi tahakkuk olusturup acente'ye
    # onaya gonderir. Acente onay verince cari kaydi olusur (finans takibe alir).
    # 'yok'        -> acente onay akisinda degil (1.sahis musteri tahakkugu)
    # 'beklemede'  -> tarife acente'ye gonderdi, acente bekliyor
    # 'onayli'    -> acente onayladi (CARI ACILDI - finans takip eder)
    # 'red'        -> acente reddetti (tarife duzeltir veya iptal eder)
    acente_onay_durumu: Mapped[str] = mapped_column(
        String(20), default="yok", nullable=False, index=True
    )
    acente_onay_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    acente_red_sebebi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    acente_onay_yapan: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # ERP entegrasyon durumu (dis fatura programi):
    # 'beklemede' (default) -> 'gonderildi' -> 'fatura_kesildi' / 'reddedildi'
    erp_durum: Mapped[str] = mapped_column(
        String(20), default="beklemede", nullable=False, index=True
    )
    # ERP'den donen resmi fatura no (e-fatura UUID veya seri-sira no)
    erp_fatura_no: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    erp_gonderim_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Batch / transaction reference for the ERP call
    erp_referans: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Last response/error message from ERP
    erp_yanit: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    olusturan_kullanici: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    items: Mapped[list["InvoiceItem"]] = relationship(
        "InvoiceItem",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceItem.sira",
    )
    calculation: Mapped["Calculation"] = relationship("Calculation")

    __table_args__ = (
        Index("idx_invoice_calc_durum", "calculation_id", "durum"),
    )

    def __repr__(self):
        return f"<Invoice(no={self.fatura_no}, calc={self.calculation_id}, total=${self.genel_toplam_usd})>"


class InvoiceItem(Base):
    """Fatura kalem - hesap kaleminden snapshot."""
    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Reference to original calculation item (audit only — invoice doesn't depend on it)
    calculation_item_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("calculation_items.id"), nullable=True, index=True,
    )

    sira: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    hizmet_kodu: Mapped[str] = mapped_column(String(50), nullable=False)
    hizmet_adi: Mapped[str] = mapped_column(String(200), nullable=False)

    miktar: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    miktar_birim: Mapped[str] = mapped_column(String(20), default="adet", nullable=False)

    birim_fiyat: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tutar_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tutar_tl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="items")

    __table_args__ = (
        Index("idx_invoice_item_invoice_sira", "invoice_id", "sira"),
    )

    def __repr__(self):
        return f"<InvoiceItem({self.hizmet_adi}, ${self.tutar_usd})>"
