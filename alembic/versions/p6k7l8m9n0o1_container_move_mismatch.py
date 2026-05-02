"""container_moves BAPLIE mismatch tracking

Saha tahliyesinde operator BAPLIE'deki konteynerden farkli bir konteyner
girerse mismatch isaretlenir. Sefer sonu raporunda kullanilir (5a — mismatch
listesi, 5c — plan diff).

Yeni alanlar:
  - container_moves.mismatch_baplie BOOLEAN NOT NULL DEFAULT false
  - container_moves.expected_konteyner_no VARCHAR(20) NULL

Idempotent.

Revision ID: p6k7l8m9n0o1
Revises: o5j6k7l8m9n0
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "p6k7l8m9n0o1"
down_revision = "o5j6k7l8m9n0"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "container_moves" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("container_moves")}

    if "mismatch_baplie" not in cols:
        op.add_column(
            "container_moves",
            sa.Column("mismatch_baplie", sa.Boolean(), nullable=False, server_default="false"),
        )
        op.create_index("ix_container_moves_mismatch_baplie", "container_moves", ["mismatch_baplie"])

    if "expected_konteyner_no" not in cols:
        op.add_column(
            "container_moves",
            sa.Column("expected_konteyner_no", sa.String(20), nullable=True),
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "container_moves" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("container_moves")}

    if "expected_konteyner_no" in cols:
        op.drop_column("container_moves", "expected_konteyner_no")

    if "mismatch_baplie" in cols:
        op.drop_index("ix_container_moves_mismatch_baplie", table_name="container_moves")
        op.drop_column("container_moves", "mismatch_baplie")
