"""acente / 3.sahis musteri ayrimi + service_request talep alanlari

Customer.tip — acente / 1_sahis / 3_sahis ayrimi.
ServiceRequest.bl_no — acente stuffing/stripping BL referansi.
ServiceRequest.planlanan_tarih — istenen operasyon tarihi.
ServiceRequest.odeme_durumu — 3. sahis 17:00 odeme kurali icin.

Idempotent — kolon zaten varsa skip eder.

Revision ID: g7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "g7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def _has_col(insp, table, col):
    return any(c["name"] == col for c in insp.get_columns(table))


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1. Customer.tip
    if not _has_col(insp, "customers", "tip"):
        op.add_column(
            "customers",
            sa.Column("tip", sa.String(20), nullable=False, server_default="1_sahis"),
        )
        op.create_index("ix_customers_tip", "customers", ["tip"])

    # 2. ServiceRequest yeni alanlar
    if not _has_col(insp, "service_requests", "bl_no"):
        op.add_column(
            "service_requests",
            sa.Column("bl_no", sa.String(50), nullable=True),
        )
        op.create_index("ix_service_requests_bl_no", "service_requests", ["bl_no"])

    if not _has_col(insp, "service_requests", "planlanan_tarih"):
        op.add_column(
            "service_requests",
            sa.Column("planlanan_tarih", sa.DateTime(), nullable=True),
        )
        # Index ismi SQLAlchemy auto-name (column name ile ayni) — alembic
        # check drift'e takilmasin diye 'ix_<table>_<col>' formati.
        op.create_index("ix_service_requests_planlanan_tarih", "service_requests", ["planlanan_tarih"])

    if not _has_col(insp, "service_requests", "odeme_durumu"):
        op.add_column(
            "service_requests",
            sa.Column("odeme_durumu", sa.String(20), nullable=False, server_default="onaylandi"),
        )
        op.create_index("ix_service_requests_odeme_durumu", "service_requests", ["odeme_durumu"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if _has_col(insp, "service_requests", "odeme_durumu"):
        op.drop_index("ix_service_requests_odeme_durumu", table_name="service_requests")
        op.drop_column("service_requests", "odeme_durumu")
    if _has_col(insp, "service_requests", "planlanan_tarih"):
        op.drop_index("ix_service_requests_planlanan_tarih", table_name="service_requests")
        op.drop_column("service_requests", "planlanan_tarih")
    if _has_col(insp, "service_requests", "bl_no"):
        op.drop_index("ix_service_requests_bl_no", table_name="service_requests")
        op.drop_column("service_requests", "bl_no")
    if _has_col(insp, "customers", "tip"):
        op.drop_index("ix_customers_tip", table_name="customers")
        op.drop_column("customers", "tip")
