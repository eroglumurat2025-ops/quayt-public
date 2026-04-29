"""
Quayt - Customer (Cari) Models
Manages customer master data and customer-specific tariff agreements.
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional
from sqlalchemy import (
    Integer, String, Float, DateTime, 
    ForeignKey, Boolean, Text, UniqueConstraint
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Customer(Base):
    """
    Müşteri (cari) master record.
    Stores company info for invoicing and agreements.
    """
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Multi-tenant izolasyon — SQLAlchemy event listener otomatik filtreler.
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False, default=1, index=True,
    )
    
    unvan: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    # Musteri tipi — talep kurallari icin onemli:
    #   'acente'  : gemi acentesi (BL detayli stuffing/stripping)
    #   '1_sahis' : 1. sahis (kendi adina, ihracatci/ithalatci)
    #   '3_sahis' : 3. sahis (lojistik firmasi, alici) — talep tarihi
    #               kurali: bir gun ileri, 17:00 sonrasi 2 gun ileri
    tip: Mapped[str] = mapped_column(
        String(20), default="1_sahis", nullable=False, index=True,
        server_default="1_sahis",
    )
    vergi_no: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    vergi_dairesi: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    adres: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    telefon: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    eposta: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    yetkili: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    # Relationships
    tariffs: Mapped[list["CustomerTariff"]] = relationship(
        "CustomerTariff", back_populates="customer", cascade="all, delete-orphan"
    )
    calculations: Mapped[list["Calculation"]] = relationship(
        "Calculation", back_populates="customer"
    )

    def __repr__(self):
        return f"<Customer(id={self.id}, unvan='{self.unvan}')>"


class CustomerTariff(Base):
    """
    Customer-specific tariff agreements (imtiyazli tarife).
    
    Two types of overrides:
    - 'sabit': Fixed price (override the standard rate)
    - 'yuzde': Percentage discount on standard rate
    """
    __tablename__ = "customer_tariffs"
    __table_args__ = (
        UniqueConstraint("customer_id", "hizmet_kodu", name="uq_customer_tariff"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), 
        nullable=False, 
        index=True,
    )
    
    hizmet_kodu: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    
    indirim_turu: Mapped[str] = mapped_column(
        String(20), default="sabit", nullable=False
    )  # 'sabit' or 'yuzde'
    
    deger: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    
    aciklama: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    # If set, agreement is cancelled as of this date
    iptal_tarihi: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )

    customer: Mapped["Customer"] = relationship("Customer", back_populates="tariffs")

    def __repr__(self):
        return f"<CustomerTariff({self.customer_id}, {self.hizmet_kodu}, {self.indirim_turu}={self.deger})>"