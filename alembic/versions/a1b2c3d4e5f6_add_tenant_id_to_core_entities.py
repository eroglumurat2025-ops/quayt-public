"""add tenant_id to core entities (Customer, Calculation, Container, Invoice, Payment)

Multi-tenant izolasyon — Reviewer'in P0 onerisi tamamlanmasi.

Strateji:
  1. server_default=1 ile NOT NULL sutun ekle (mevcut data tenant 1'e bagli)
  2. FK constraint ekle (tenants.id'ye)
  3. Index ekle (tenant filter performansi)
  4. server_default kaldir (yeni satirlarda model default=1 kullansin)

Mevcut deployment: tek tenant (tenant_id=1). Yeni tenant'lar sign-up'la gelir.

Revision ID: a1b2c3d4e5f6
Revises: 7523001ad3c9
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "a1b2c3d4e5f6"
down_revision = "7523001ad3c9"
branch_labels = None
depends_on = None


# Tenant_id eklenecek tablolar
TABLES = ["customers", "calculations", "containers", "invoices", "payments"]


def upgrade():
    """Her tabloya tenant_id sutunu + FK + index ekle."""
    # 0. Default tenant (id=1) garantile — backfill icin gerekli.
    # Idempotent: zaten varsa atla.
    op.execute("""
        INSERT INTO tenants (id, slug, ad, plan, aktif, created_at, updated_at)
        VALUES (1, 'default', 'Default Tenant', 'enterprise', true, NOW(), NOW())
        ON CONFLICT (id) DO NOTHING
    """)
    # Auto-increment sequence'i ileri al (sign-up'larda id=1 cakismasin)
    op.execute("""
        SELECT setval(
            pg_get_serial_sequence('tenants', 'id'),
            (SELECT GREATEST(COALESCE(MAX(id), 0), 1) FROM tenants)
        )
    """)

    for table in TABLES:
        # 1. Sutun ekle (server_default=1 ile mevcut data backfill olur)
        op.add_column(
            table,
            sa.Column(
                "tenant_id",
                sa.Integer(),
                nullable=False,
                server_default="1",
            ),
        )

        # 2. Foreign key (tenants.id)
        op.create_foreign_key(
            f"fk_{table}_tenant",
            table,
            "tenants",
            ["tenant_id"],
            ["id"],
            ondelete="RESTRICT",
        )

        # 3. Index (filter performance)
        op.create_index(
            f"ix_{table}_tenant_id",
            table,
            ["tenant_id"],
        )

        # 4. server_default kaldir (model katmanindaki default=1 yeterli)
        op.alter_column(table, "tenant_id", server_default=None)


def downgrade():
    """Sutunu kaldir."""
    for table in reversed(TABLES):
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        op.drop_constraint(f"fk_{table}_tenant", table, type_="foreignkey")
        op.drop_column(table, "tenant_id")
