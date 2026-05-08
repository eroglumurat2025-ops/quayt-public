"""gate_events.transport_mode + vagon_no + tren_no (Demir yolu destegi)

Tirlerden farkli demir yolu giris/cikislari icin GateEvent'e ek alanlar:
  transport_mode: kara_yolu (default) | demir_yolu | deniz_yolu
  vagon_no, tren_no — sadece demir_yolu icin

Revision ID: p2m3n4o5p6q7
Revises: o1l2m3n4o5p6
Create Date: 2026-05-09
"""
from alembic import op
import sqlalchemy as sa


revision = "p2m3n4o5p6q7"
down_revision = "o1l2m3n4o5p6"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "gate_events" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("gate_events")}
    if "transport_mode" not in cols:
        op.add_column(
            "gate_events",
            sa.Column("transport_mode", sa.String(20),
                      nullable=False, server_default="kara_yolu"),
        )
    if "vagon_no" not in cols:
        op.add_column(
            "gate_events", sa.Column("vagon_no", sa.String(30), nullable=True)
        )
    if "tren_no" not in cols:
        op.add_column(
            "gate_events", sa.Column("tren_no", sa.String(30), nullable=True)
        )

    indexes = {ix["name"] for ix in insp.get_indexes("gate_events")}
    if "ix_gate_events_transport_mode" not in indexes:
        op.create_index("ix_gate_events_transport_mode", "gate_events", ["transport_mode"])
    if "ix_gate_events_vagon_no" not in indexes:
        op.create_index("ix_gate_events_vagon_no", "gate_events", ["vagon_no"])
    if "ix_gate_events_tren_no" not in indexes:
        op.create_index("ix_gate_events_tren_no", "gate_events", ["tren_no"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "gate_events" not in insp.get_table_names():
        return

    indexes = {ix["name"] for ix in insp.get_indexes("gate_events")}
    for ix_name in ("ix_gate_events_transport_mode", "ix_gate_events_vagon_no", "ix_gate_events_tren_no"):
        if ix_name in indexes:
            op.drop_index(ix_name, table_name="gate_events")

    cols = {c["name"] for c in insp.get_columns("gate_events")}
    for col in ("transport_mode", "vagon_no", "tren_no"):
        if col in cols:
            op.drop_column("gate_events", col)
