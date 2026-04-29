"""add tenant_id to remaining entities (Manifesto, BL, Yard, Gate, Berth, Equipment, Service, Vessel, Arrival, Cfs, Liquid, ServiceRequest, Tally, EventLog)

Multi-tenant izolasyon — tum core entity'ler artik tenant'a bagli.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


# Tenant_id eklenecek tablolar
TABLES = [
    "manifestos",
    "bls",
    "yard_blocks",
    "gate_events",
    "berths",
    "berth_allocations",
    "equipments",
    "service_categories",
    "services",
    "vessels",
    "arrival_requests",
    "cfs_requests",
    "liquid_tanks",
    "liquid_operations",
    "service_requests",
    "tally_records",
    "event_logs",
]


def upgrade():
    """Her tabloya tenant_id sutunu + FK + index ekle."""
    for table in TABLES:
        op.add_column(
            table,
            sa.Column(
                "tenant_id",
                sa.Integer(),
                nullable=False,
                server_default="1",
            ),
        )
        op.create_foreign_key(
            f"fk_{table}_tenant",
            table,
            "tenants",
            ["tenant_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index(
            f"ix_{table}_tenant_id",
            table,
            ["tenant_id"],
        )
        op.alter_column(table, "tenant_id", server_default=None)


def downgrade():
    for table in reversed(TABLES):
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        op.drop_constraint(f"fk_{table}_tenant", table, type_="foreignkey")
        op.drop_column(table, "tenant_id")
