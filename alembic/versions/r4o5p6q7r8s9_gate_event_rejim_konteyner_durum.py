"""gate_events: anlik konteyner durum + rejim (rapor / denetim)

Her gate-in / gate-out kaydinda o andaki:
  - konteyner_durum: dolu | bos (Container.durum anlik)
  - rejim: ithal | ihrac | transit | tekrar_sevk vb. (Container.rejim, yoksa BL.rejim)

Revision ID: r4o5p6q7r8s9
Revises: q3n4o5p6q7r8
Create Date: 2026-05-10
"""
from alembic import op
import sqlalchemy as sa


revision = "r4o5p6q7r8s9"
down_revision = "q3n4o5p6q7r8"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "gate_events" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("gate_events")}
    if "konteyner_durum" not in cols:
        op.add_column(
            "gate_events",
            sa.Column("konteyner_durum", sa.String(10), nullable=True),
        )
    if "rejim" not in cols:
        op.add_column(
            "gate_events",
            sa.Column("rejim", sa.String(30), nullable=True),
        )

    insp = sa.inspect(bind)
    indexes = {ix["name"] for ix in insp.get_indexes("gate_events")}
    if "ix_gate_events_rejim" not in indexes:
        op.create_index("ix_gate_events_rejim", "gate_events", ["rejim"])
    if "ix_gate_events_konteyner_durum" not in indexes:
        op.create_index(
            "ix_gate_events_konteyner_durum", "gate_events", ["konteyner_durum"]
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "gate_events" not in insp.get_table_names():
        return

    indexes = {ix["name"] for ix in insp.get_indexes("gate_events")}
    for ix_name in ("ix_gate_events_rejim", "ix_gate_events_konteyner_durum"):
        if ix_name in indexes:
            op.drop_index(ix_name, table_name="gate_events")

    cols = {c["name"] for c in insp.get_columns("gate_events")}
    for col in ("rejim", "konteyner_durum"):
        if col in cols:
            op.drop_column("gate_events", col)
