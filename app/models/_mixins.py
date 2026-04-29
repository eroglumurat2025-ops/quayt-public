"""
Quayt - Model Mixin'leri

TenantMixin: tenant_id sutunu ve indexi ekler.
Core entity'ler bu mixin'i kullanir, otomatik filter event listener
sayesinde cross-tenant veri sızıntısı engellenir.

Kullanim:
    class Customer(Base, TenantMixin):
        __tablename__ = "customers"
        ...
"""

from sqlalchemy import Column, Integer, ForeignKey, Index
from sqlalchemy.orm import declared_attr


class TenantMixin:
    """
    Tenant'a ait entity'ler bu mixin'den inherit eder.
    tenant_id sütunu + index otomatik eklenir.

    Default tenant_id=1 — mevcut single-tenant deployment ile uyumlu.
    Migration'da backfill: var olan satirlar tenant_id=1 olur.
    """

    @declared_attr
    def tenant_id(cls):
        return Column(
            Integer,
            ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            default=1,
            index=True,
        )

    # NOT: __table_args__ override etme. Modeller kendi __table_args__'ini
    # tanimlayabilir ama tenant_id zaten index'te.
