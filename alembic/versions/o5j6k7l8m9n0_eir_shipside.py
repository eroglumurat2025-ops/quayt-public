"""container_interchanges shipside destegi

ContainerInterchange (EIR) gate disinda gemi yaninda da olusturulabilir hale
gelir:
  - gate_event_id NOT NULL -> NULL'a izin ver
  - UNIQUE constraint -> partial unique (sadece gate_event_id NOT NULL ise)
  - kaynak (gate|shipside) ekle
  - vessel_call_id FK ekle (shipside operasyon takibi)

Idempotent.

Revision ID: o5j6k7l8m9n0
Revises: n4i5j6k7l8m9
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "o5j6k7l8m9n0"
down_revision = "n4i5j6k7l8m9"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "container_interchanges" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("container_interchanges")}

    # 1) gate_event_id NULL'a izin ver
    op.alter_column(
        "container_interchanges", "gate_event_id",
        nullable=True,
    )

    # 2) Eski UNIQUE constraint kaldir + partial unique index olustur
    indexes = {ix["name"]: ix for ix in insp.get_indexes("container_interchanges")}
    if "ix_container_interchanges_gate_event_id" in indexes:
        ix = indexes["ix_container_interchanges_gate_event_id"]
        if ix.get("unique"):
            op.drop_index("ix_container_interchanges_gate_event_id", table_name="container_interchanges")
            # Partial unique — sadece NOT NULL satirlarda unique
            op.create_index(
                "ix_container_interchanges_gate_event_id",
                "container_interchanges",
                ["gate_event_id"],
                postgresql_where=sa.text("gate_event_id IS NOT NULL"),
                unique=True,
            )

    # 3) kaynak kolonu
    if "kaynak" not in cols:
        op.add_column(
            "container_interchanges",
            sa.Column("kaynak", sa.String(20), nullable=False, server_default="gate"),
        )
        op.create_index("ix_container_interchanges_kaynak", "container_interchanges", ["kaynak"])

    # 4) vessel_call_id kolonu
    if "vessel_call_id" not in cols:
        op.add_column(
            "container_interchanges",
            sa.Column("vessel_call_id", sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            "fk_container_interchanges_vessel_call",
            "container_interchanges", "vessel_calls",
            ["vessel_call_id"], ["id"],
            ondelete="SET NULL",
        )
        op.create_index("ix_container_interchanges_vessel_call_id", "container_interchanges", ["vessel_call_id"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "container_interchanges" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("container_interchanges")}

    if "vessel_call_id" in cols:
        op.drop_index("ix_container_interchanges_vessel_call_id", table_name="container_interchanges")
        op.drop_constraint("fk_container_interchanges_vessel_call", "container_interchanges", type_="foreignkey")
        op.drop_column("container_interchanges", "vessel_call_id")

    if "kaynak" in cols:
        op.drop_index("ix_container_interchanges_kaynak", table_name="container_interchanges")
        op.drop_column("container_interchanges", "kaynak")

    indexes = {ix["name"]: ix for ix in insp.get_indexes("container_interchanges")}
    if "ix_container_interchanges_gate_event_id" in indexes:
        op.drop_index("ix_container_interchanges_gate_event_id", table_name="container_interchanges")
        op.create_index(
            "ix_container_interchanges_gate_event_id",
            "container_interchanges",
            ["gate_event_id"],
            unique=True,
        )

    op.alter_column(
        "container_interchanges", "gate_event_id",
        nullable=False,
    )
