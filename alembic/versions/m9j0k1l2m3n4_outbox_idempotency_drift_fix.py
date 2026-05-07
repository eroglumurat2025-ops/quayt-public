"""Outbox idempotency_key drift fix

Onceki migration k7g8h9i0j1k2 sa.Column(..., unique=True) + ayrica
non-unique create_index yarattigi icin DB'de:
  - outbox_messages_idempotency_key_key (UNIQUE CONSTRAINT)
  - ix_outbox_messages_idempotency_key (NON-UNIQUE INDEX)
ikiz var. Model ise tek bir UNIQUE INDEX bekliyor (mapped_column
unique=True + index=True).

Bu migration drift'i kapatir:
  1. UNIQUE CONSTRAINT'i drop
  2. Mevcut non-unique INDEX'i drop
  3. UNIQUE INDEX olarak yeniden yarat (model ile uyumlu)

Idempotent — birden fazla calistirilabilir.

Revision ID: m9j0k1l2m3n4
Revises: l8h9i0j1k2l3
Create Date: 2026-05-08
"""
from alembic import op
import sqlalchemy as sa


revision = "m9j0k1l2m3n4"
down_revision = "l8h9i0j1k2l3"
branch_labels = None
depends_on = None


CONSTRAINT_NAME = "outbox_messages_idempotency_key_key"
INDEX_NAME = "ix_outbox_messages_idempotency_key"
TABLE_NAME = "outbox_messages"


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if TABLE_NAME not in insp.get_table_names():
        return  # outbox_messages henuz yoksa atla

    # 1. UNIQUE CONSTRAINT'i drop (varsa)
    try:
        constraints = insp.get_unique_constraints(TABLE_NAME)
        for c in constraints:
            if c.get("name") == CONSTRAINT_NAME:
                op.drop_constraint(CONSTRAINT_NAME, TABLE_NAME, type_="unique")
                break
    except Exception:
        pass

    # 2. Mevcut INDEX'i drop (varsa — unique olabilir, olmayabilir)
    try:
        indexes = insp.get_indexes(TABLE_NAME)
        for ix in indexes:
            if ix.get("name") == INDEX_NAME:
                op.drop_index(INDEX_NAME, table_name=TABLE_NAME)
                break
    except Exception:
        pass

    # 3. UNIQUE INDEX olarak yeniden yarat
    try:
        op.create_index(
            INDEX_NAME, TABLE_NAME, ["idempotency_key"], unique=True,
        )
    except Exception:
        # Race condition / zaten var
        pass


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if TABLE_NAME not in insp.get_table_names():
        return

    # 1. UNIQUE INDEX'i drop
    try:
        indexes = insp.get_indexes(TABLE_NAME)
        for ix in indexes:
            if ix.get("name") == INDEX_NAME:
                op.drop_index(INDEX_NAME, table_name=TABLE_NAME)
                break
    except Exception:
        pass

    # 2. Non-unique INDEX olarak yeniden yarat (eski hal)
    try:
        op.create_index(INDEX_NAME, TABLE_NAME, ["idempotency_key"])
    except Exception:
        pass

    # 3. UNIQUE CONSTRAINT geri ekle
    try:
        op.create_unique_constraint(
            CONSTRAINT_NAME, TABLE_NAME, ["idempotency_key"],
        )
    except Exception:
        pass
