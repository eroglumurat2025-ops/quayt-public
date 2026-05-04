"""cfs_requests — duraklatildi_at + son_durum_sebebi (Sprint 16 ek)

User feedback: "CFS sekmesinde sadece talep/baslat/tamamla var, iptal/durdur yok"
WorkOrder zaten duraklat/devam et destekliyor; CFS de paritay edinsin.

Yeni alanlar:
  - duraklatildi_at (DateTime) — duraklatma zamani (devam edince temizlenir)
  - son_durum_sebebi (Text) — duraklatma / iptal / reddetme sebebi tek alanda

Yeni durum degerleri (String column, validation yok):
  - duraklatildi (operasyonda iken duraklatma)
  - reddedildi   (acik iken kabul edilmeme — atama yapilmadan)

Idempotent.

Revision ID: c9x0y1z2a3b4
Revises: b8w9x0y1z2a3
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "c9x0y1z2a3b4"
down_revision = "b8w9x0y1z2a3"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "cfs_requests" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("cfs_requests")}

    if "duraklatildi_at" not in cols:
        op.add_column(
            "cfs_requests",
            sa.Column("duraklatildi_at", sa.DateTime(), nullable=True),
        )
    if "son_durum_sebebi" not in cols:
        op.add_column(
            "cfs_requests",
            sa.Column("son_durum_sebebi", sa.Text(), nullable=True),
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "cfs_requests" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("cfs_requests")}
    if "son_durum_sebebi" in cols:
        op.drop_column("cfs_requests", "son_durum_sebebi")
    if "duraklatildi_at" in cols:
        op.drop_column("cfs_requests", "duraklatildi_at")
