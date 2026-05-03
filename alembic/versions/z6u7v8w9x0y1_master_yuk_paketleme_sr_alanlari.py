"""Master tablolar (yuk_cinsleri, paketleme_tipleri) + ServiceRequest yeni alanlar

Sprint 16:
- yuk_cinsleri: master kayit (ad benzersiz, tenant bazli; kullanim_sayisi denorm)
- paketleme_tipleri: ayni
- service_requests'e:
  - yuk_cinsi      (string)
  - paketleme_tipi (string)
  - kap_adet       (integer)
  - tonaj_kg       (float)
  - secili_konteynerler (JSON list[int]) — 3.sahis konteyner secimi
  - hizmet_hesabi_snapshot (JSON) — talep aninda hesaplanmis hizmetler

Idempotent.

Revision ID: z6u7v8w9x0y1
Revises: y5t6u7v8w9x0
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "z6u7v8w9x0y1"
down_revision = "y5t6u7v8w9x0"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # ===== 1) yuk_cinsleri =====
    if "yuk_cinsleri" not in insp.get_table_names():
        op.create_table(
            "yuk_cinsleri",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("ad", sa.String(150), nullable=False),
            sa.Column("ad_normalize", sa.String(150), nullable=False),  # lookup icin lower
            sa.Column("aciklama", sa.Text(), nullable=True),
            sa.Column("aktif", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("kullanim_sayisi", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("tenant_id", "ad_normalize", name="uq_yuk_cinsi_tenant_ad"),
        )
        op.create_index("ix_yuk_cinsleri_tenant_id", "yuk_cinsleri", ["tenant_id"])
        op.create_index("ix_yuk_cinsleri_ad_normalize", "yuk_cinsleri", ["ad_normalize"])

    # ===== 2) paketleme_tipleri =====
    if "paketleme_tipleri" not in insp.get_table_names():
        op.create_table(
            "paketleme_tipleri",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("ad", sa.String(150), nullable=False),
            sa.Column("ad_normalize", sa.String(150), nullable=False),
            sa.Column("aciklama", sa.Text(), nullable=True),
            sa.Column("aktif", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("kullanim_sayisi", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("tenant_id", "ad_normalize", name="uq_paketleme_tipi_tenant_ad"),
        )
        op.create_index("ix_paketleme_tipleri_tenant_id", "paketleme_tipleri", ["tenant_id"])
        op.create_index("ix_paketleme_tipleri_ad_normalize", "paketleme_tipleri", ["ad_normalize"])

    # ===== 3) service_requests yeni alanlar =====
    if "service_requests" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("service_requests")}
        new_cols = {
            "yuk_cinsi": sa.Column("yuk_cinsi", sa.String(150), nullable=True),
            "paketleme_tipi": sa.Column("paketleme_tipi", sa.String(150), nullable=True),
            "kap_adet": sa.Column("kap_adet", sa.Integer(), nullable=True),
            "tonaj_kg": sa.Column("tonaj_kg", sa.Float(), nullable=True),
            "secili_konteynerler": sa.Column("secili_konteynerler", sa.JSON(), nullable=True),
            "hizmet_hesabi_snapshot": sa.Column("hizmet_hesabi_snapshot", sa.JSON(), nullable=True),
        }
        for name, col in new_cols.items():
            if name not in cols:
                op.add_column("service_requests", col)


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "service_requests" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("service_requests")}
        drop_cols = [
            "hizmet_hesabi_snapshot", "secili_konteynerler",
            "tonaj_kg", "kap_adet", "paketleme_tipi", "yuk_cinsi",
        ]
        for c in drop_cols:
            if c in cols:
                op.drop_column("service_requests", c)

    if "paketleme_tipleri" in insp.get_table_names():
        op.drop_table("paketleme_tipleri")
    if "yuk_cinsleri" in insp.get_table_names():
        op.drop_table("yuk_cinsleri")
