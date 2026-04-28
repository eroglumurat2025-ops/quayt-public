"""
Quayt - Tenant (Faz 4)

Multi-tenant SaaS isolation. Mevcut User.tenant_id ile uyumlu.
Her tenant ayrı bir liman/organizasyon temsil eder.

Plan tier:
  - free: 30 gün trial, 1 kullanici, 100 kayit limit
  - pro: aylik abonelik, 10 kullanici, sinirsiz kayit
  - enterprise: ozel anlasma, white-label, on-premise opsiyonu
"""

from datetime import datetime
from app.utils.dt import now_utc
from typing import Optional

from sqlalchemy import Integer, String, DateTime, Boolean, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Tenant(Base):
    """Liman/organizasyon — multi-tenant SaaS izolasyonu için."""
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Slug: URL'de kullanilir (orn 'alsancak-tos')
    slug: Mapped[str] = mapped_column(String(60), unique=True, nullable=False, index=True)

    # Görünür ad (orn 'Alsancak Limanı')
    ad: Mapped[str] = mapped_column(String(200), nullable=False)

    # Plan: 'free', 'pro', 'enterprise'
    plan: Mapped[str] = mapped_column(String(20), default="free", nullable=False, index=True)

    # Aktif mi
    aktif: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Trial bitiş tarihi
    trial_bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Abonelik bitiş (pro/enterprise)
    abonelik_bitis: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # İletişim
    iletisim_eposta: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    iletisim_telefon: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    iletisim_kisi: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    # Branding
    logo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    primary_color: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # Notlar (admin için)
    notlar: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc
    )

    def __repr__(self):
        return f"<Tenant id={self.id} slug={self.slug} plan={self.plan}>"


class DemoRequest(Base):
    """Public demo isteme formu — lead capture."""
    __tablename__ = "demo_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    ad_soyad: Mapped[str] = mapped_column(String(120), nullable=False)
    firma: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    eposta: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    telefon: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    liman: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    mesaj: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Lead durumu: 'yeni', 'iletisim', 'demo_yapildi', 'satildi', 'kayip'
    durum: Mapped[str] = mapped_column(String(20), default="yeni", nullable=False, index=True)

    # Tenant'a doneduyse (demo'dan abonelige)
    tenant_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, nullable=False, index=True
    )

    def __repr__(self):
        return f"<DemoRequest {self.eposta} {self.firma}>"
