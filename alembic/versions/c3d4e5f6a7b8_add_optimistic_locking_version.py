"""add optimistic locking version column to 5 critical models

Concurrent edit conflict yakalama icin SQLAlchemy version_id_col.
Iki kullanici ayni kaydi guncellerse, ikincisi StaleDataError alir.

Modeller: calculations, invoices, containers, berth_allocations,
container_slot_assignments

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


# Version eklenecek tablolar
TABLES = [
    "calculations",
    "invoices",
    "containers",
    "berth_allocations",
    "container_slot_assignments",
]


def upgrade():
    """Her tabloya version sutunu (default=1) ekle."""
    for table in TABLES:
        op.add_column(
            table,
            sa.Column(
                "version",
                sa.Integer(),
                nullable=False,
                server_default="1",
            ),
        )
        # server_default kaldir — sonraki insertler model defaultu (1) kullanir
        op.alter_column(table, "version", server_default=None)


def downgrade():
    for table in reversed(TABLES):
        op.drop_column(table, "version")
