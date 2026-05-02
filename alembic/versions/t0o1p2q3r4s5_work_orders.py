"""work_orders tablosu (saha is emri)

ServiceRequest -> WorkOrder -> VesselService akisi.

Idempotent.

Revision ID: t0o1p2q3r4s5
Revises: s9n0o1p2q3r4
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "t0o1p2q3r4s5"
down_revision = "s9n0o1p2q3r4"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "work_orders" in insp.get_table_names():
        return

    op.create_table(
        "work_orders",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_emri_no", sa.String(30), nullable=False),
        sa.Column("service_request_id", sa.Integer(), nullable=True),
        sa.Column("vessel_call_id", sa.Integer(), nullable=True),
        sa.Column("container_id", sa.Integer(), nullable=True),
        sa.Column("hizmet_tipi", sa.String(30), nullable=False),
        sa.Column("baslik", sa.String(200), nullable=False),
        sa.Column("aciklama", sa.Text(), nullable=True),
        sa.Column("oncelik", sa.String(10), nullable=False, server_default="normal"),
        sa.Column("tedarikci_id", sa.Integer(), nullable=True),
        sa.Column("tedarikci_unvan", sa.String(200), nullable=True),
        sa.Column("equipment_id", sa.Integer(), nullable=True),
        sa.Column("atanan_user_id", sa.Integer(), nullable=True),
        sa.Column("saha_ekibi", sa.JSON(), nullable=True),
        sa.Column("durum", sa.String(20), nullable=False, server_default="acildi"),
        sa.Column("tahmini_sure_dk", sa.Integer(), nullable=True),
        sa.Column("planlanan_basla", sa.DateTime(), nullable=True),
        sa.Column("atandi_at", sa.DateTime(), nullable=True),
        sa.Column("basladi_at", sa.DateTime(), nullable=True),
        sa.Column("duraklatildi_at", sa.DateTime(), nullable=True),
        sa.Column("duraklatma_sebebi", sa.String(200), nullable=True),
        sa.Column("tamamlandi_at", sa.DateTime(), nullable=True),
        sa.Column("onaylandi_at", sa.DateTime(), nullable=True),
        sa.Column("onaylayan_user_id", sa.Integer(), nullable=True),
        sa.Column("iptal_at", sa.DateTime(), nullable=True),
        sa.Column("iptal_sebebi", sa.Text(), nullable=True),
        sa.Column("aktif_sure_saniye", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duraklamalar", sa.JSON(), nullable=True),
        sa.Column("miktar", sa.Float(), nullable=True),
        sa.Column("birim", sa.String(20), nullable=True),
        sa.Column("birim_fiyat", sa.Float(), nullable=True),
        sa.Column("tutar", sa.Float(), nullable=True),
        sa.Column("para_birimi", sa.String(5), nullable=False, server_default="TRY"),
        sa.Column("detay", sa.JSON(), nullable=True),
        sa.Column("foto_urls", sa.JSON(), nullable=True),
        sa.Column("saha_notlari", sa.Text(), nullable=True),
        sa.Column("vessel_service_id", sa.Integer(), nullable=True),
        sa.Column("notlar", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["service_request_id"], ["service_requests.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["container_id"], ["containers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tedarikci_id"], ["customers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["equipment_id"], ["equipments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["atanan_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["onaylayan_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["vessel_service_id"], ["vessel_services.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_work_orders_tenant_id", "work_orders", ["tenant_id"])
    # is_emri_no — model'de unique=True + index=True -> tek unique index
    op.create_index("ix_work_orders_is_emri_no", "work_orders", ["is_emri_no"], unique=True)
    op.create_index("ix_work_orders_service_request_id", "work_orders", ["service_request_id"])
    op.create_index("ix_work_orders_vessel_call_id", "work_orders", ["vessel_call_id"])
    op.create_index("ix_work_orders_container_id", "work_orders", ["container_id"])
    op.create_index("ix_work_orders_hizmet_tipi", "work_orders", ["hizmet_tipi"])
    op.create_index("ix_work_orders_oncelik", "work_orders", ["oncelik"])
    op.create_index("ix_work_orders_tedarikci_id", "work_orders", ["tedarikci_id"])
    op.create_index("ix_work_orders_equipment_id", "work_orders", ["equipment_id"])
    op.create_index("ix_work_orders_atanan_user_id", "work_orders", ["atanan_user_id"])
    op.create_index("ix_work_orders_durum", "work_orders", ["durum"])
    op.create_index("ix_work_orders_vessel_service_id", "work_orders", ["vessel_service_id"])
    op.create_index("ix_wo_call_durum", "work_orders", ["vessel_call_id", "durum"])
    op.create_index("ix_wo_atanan_durum", "work_orders", ["atanan_user_id", "durum"])
    op.create_index("ix_wo_durum_oncelik", "work_orders", ["durum", "oncelik"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "work_orders" in insp.get_table_names():
        op.drop_table("work_orders")
