"""vessel_services tablosu (yardimci hizmetler)

Sefer bazli pilot/tug/bunker/provision/water/waste_marpol/lashing kayitlari.

Idempotent.

Revision ID: q7l8m9n0o1p2
Revises: p6k7l8m9n0o1
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "q7l8m9n0o1p2"
down_revision = "p6k7l8m9n0o1"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "vessel_services" in insp.get_table_names():
        return

    op.create_table(
        "vessel_services",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("vessel_call_id", sa.Integer(), nullable=False),
        sa.Column("hizmet_tipi", sa.String(30), nullable=False),
        sa.Column("tedarikci_id", sa.Integer(), nullable=True),
        sa.Column("tedarikci_unvan", sa.String(200), nullable=True),
        sa.Column("basla", sa.DateTime(), nullable=True),
        sa.Column("bitis", sa.DateTime(), nullable=True),
        sa.Column("miktar", sa.Float(), nullable=True),
        sa.Column("birim", sa.String(20), nullable=True),
        sa.Column("birim_fiyat", sa.Float(), nullable=True),
        sa.Column("tutar", sa.Float(), nullable=True),
        sa.Column("para_birimi", sa.String(5), nullable=False, server_default="TRY"),
        sa.Column("detay", sa.JSON(), nullable=True),
        sa.Column("durum", sa.String(20), nullable=False, server_default="planlandi"),
        sa.Column("fatura_no", sa.String(50), nullable=True),
        sa.Column("invoice_id", sa.Integer(), nullable=True),
        sa.Column("notlar", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tedarikci_id"], ["customers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_vessel_services_tenant_id", "vessel_services", ["tenant_id"])
    op.create_index("ix_vessel_services_vessel_call_id", "vessel_services", ["vessel_call_id"])
    op.create_index("ix_vessel_services_hizmet_tipi", "vessel_services", ["hizmet_tipi"])
    op.create_index("ix_vessel_services_tedarikci_id", "vessel_services", ["tedarikci_id"])
    op.create_index("ix_vessel_services_basla", "vessel_services", ["basla"])
    op.create_index("ix_vessel_services_durum", "vessel_services", ["durum"])
    op.create_index("ix_vessel_service_call_tipi", "vessel_services", ["vessel_call_id", "hizmet_tipi"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "vessel_services" in insp.get_table_names():
        op.drop_table("vessel_services")
