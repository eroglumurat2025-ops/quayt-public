"""service_requests'e gemi operasyon alanlari (Sprint 16 Faz V ek)

Acente'nin gemi operasyon talebi icin:
  - vessel_call_id: hangi sefer
  - operasyon_tipi: tahliye / yukleme / her_ikisi
  - tahliye_adet, yukleme_adet (planlanan)
  - vinc_sayisi (1-4)
  - ek_hizmetler (JSON: pilot, tug, lashing, su, marpol vb.)

Idempotent.

Revision ID: h4d5e6f7a8b9
Revises: g3c4d5e6f7a8
Create Date: 2026-05-06
"""
from alembic import op
import sqlalchemy as sa


revision = "h4d5e6f7a8b9"
down_revision = "g3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "service_requests" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("service_requests")}
    new_cols = {
        "vessel_call_id": sa.Column(
            "vessel_call_id", sa.Integer(),
            sa.ForeignKey("vessel_calls.id", ondelete="SET NULL"),
            nullable=True,
        ),
        "operasyon_tipi": sa.Column("operasyon_tipi", sa.String(20), nullable=True),
        "tahliye_adet": sa.Column("tahliye_adet", sa.Integer(), nullable=True),
        "yukleme_adet": sa.Column("yukleme_adet", sa.Integer(), nullable=True),
        "vinc_sayisi": sa.Column("vinc_sayisi", sa.Integer(), nullable=True),
        "ek_hizmetler": sa.Column("ek_hizmetler", sa.JSON(), nullable=True),
    }
    for name, col in new_cols.items():
        if name not in cols:
            op.add_column("service_requests", col)
    # Index for vessel_call_id (sefer bazli sorgu icin)
    try:
        op.create_index(
            "ix_service_requests_vessel_call_id",
            "service_requests", ["vessel_call_id"],
        )
    except Exception:
        pass


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "service_requests" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("service_requests")}
    try:
        op.drop_index("ix_service_requests_vessel_call_id", table_name="service_requests")
    except Exception:
        pass
    for c in ("ek_hizmetler", "vinc_sayisi", "yukleme_adet", "tahliye_adet",
              "operasyon_tipi", "vessel_call_id"):
        if c in cols:
            op.drop_column("service_requests", c)
