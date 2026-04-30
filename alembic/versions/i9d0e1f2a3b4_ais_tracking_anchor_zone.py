"""AIS tracking — AnchorZone polygon + VesselSubscription customer/user FK

Sprint 1: Acente takip altyapisi.
1. anchor_zones tablosu — polygon based demir alani
2. vessel_subscriptions: customer_id, user_id, notify_anchor kolonlari

Idempotent (her iki yon de) — kolon/tablo zaten varsa skip eder.

Revision ID: i9d0e1f2a3b4
Revises: h8c9d0e1f2a3
Create Date: 2026-04-30
"""
from alembic import op
import sqlalchemy as sa


revision = "i9d0e1f2a3b4"
down_revision = "h8c9d0e1f2a3"
branch_labels = None
depends_on = None


def _has_col(insp, table, col):
    if table not in insp.get_table_names():
        return False
    return any(c["name"] == col for c in insp.get_columns(table))


def _has_table(insp, table):
    return table in insp.get_table_names()


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1. anchor_zones tablosu
    if not _has_table(insp, "anchor_zones"):
        op.create_table(
            "anchor_zones",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("kod", sa.String(length=50), nullable=False),
            sa.Column("ad", sa.String(length=150), nullable=False),
            sa.Column("aciklama", sa.String(length=500), nullable=True),
            sa.Column("port_code", sa.String(length=30), nullable=True),
            sa.Column("polygon", sa.JSON(), nullable=False),
            sa.Column("bbox_min_lat", sa.Float(), nullable=True),
            sa.Column("bbox_max_lat", sa.Float(), nullable=True),
            sa.Column("bbox_min_lon", sa.Float(), nullable=True),
            sa.Column("bbox_max_lon", sa.Float(), nullable=True),
            sa.Column("zone_tipi", sa.String(length=20), nullable=False, server_default="demir"),
            sa.Column("aktif", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        )
        op.create_index("ix_anchor_zones_tenant_id", "anchor_zones", ["tenant_id"])
        op.create_index("ix_anchor_zones_kod", "anchor_zones", ["kod"], unique=True)
        op.create_index("ix_anchor_zones_port_code", "anchor_zones", ["port_code"])
        op.create_index("ix_anchor_zones_zone_tipi", "anchor_zones", ["zone_tipi"])
        op.create_index("ix_anchor_zones_aktif_port", "anchor_zones", ["aktif", "port_code"])

    # 2. vessel_subscriptions: customer_id, user_id, notify_anchor
    if not _has_col(insp, "vessel_subscriptions", "customer_id"):
        op.add_column(
            "vessel_subscriptions",
            sa.Column("customer_id", sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            "fk_vessel_subs_customer", "vessel_subscriptions",
            "customers", ["customer_id"], ["id"],
        )
        op.create_index(
            "ix_vessel_subscriptions_customer_id",
            "vessel_subscriptions", ["customer_id"],
        )

    if not _has_col(insp, "vessel_subscriptions", "user_id"):
        op.add_column(
            "vessel_subscriptions",
            sa.Column("user_id", sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            "fk_vessel_subs_user", "vessel_subscriptions",
            "users", ["user_id"], ["id"],
        )
        op.create_index(
            "ix_vessel_subscriptions_user_id",
            "vessel_subscriptions", ["user_id"],
        )

    if not _has_col(insp, "vessel_subscriptions", "notify_anchor"):
        op.add_column(
            "vessel_subscriptions",
            sa.Column("notify_anchor", sa.Boolean(), nullable=False, server_default="true"),
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if _has_col(insp, "vessel_subscriptions", "notify_anchor"):
        op.drop_column("vessel_subscriptions", "notify_anchor")

    if _has_col(insp, "vessel_subscriptions", "user_id"):
        op.drop_index("ix_vessel_subscriptions_user_id", table_name="vessel_subscriptions")
        op.drop_constraint("fk_vessel_subs_user", "vessel_subscriptions", type_="foreignkey")
        op.drop_column("vessel_subscriptions", "user_id")

    if _has_col(insp, "vessel_subscriptions", "customer_id"):
        op.drop_index("ix_vessel_subscriptions_customer_id", table_name="vessel_subscriptions")
        op.drop_constraint("fk_vessel_subs_customer", "vessel_subscriptions", type_="foreignkey")
        op.drop_column("vessel_subscriptions", "customer_id")

    if _has_table(insp, "anchor_zones"):
        op.drop_table("anchor_zones")
