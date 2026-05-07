"""Outbox idempotency_key drift fix

Idempotent migration — production DB'sinde k7g8h9i0j1k2'nin eski versiyonu
uygulanmis ise drift'i kapatir:
  - DROP CONSTRAINT outbox_messages_idempotency_key_key (UNIQUE)
  - DROP INDEX ix_outbox_messages_idempotency_key (NON-UNIQUE)
  - CREATE UNIQUE INDEX ix_outbox_messages_idempotency_key

Yeni temiz CI DB'sinde k7'nin yeni versiyonu zaten dogru yarattigi icin
hicbir sey yapmaz (idempotent skip).

Geçmiş: baplie_files.dosya_hash icin ayni dönüsüm n4i5j6k7l8m9'da var.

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
        return

    # 1) UNIQUE CONSTRAINT'i drop (varsa)
    uniques = insp.get_unique_constraints(TABLE_NAME)
    for uc in uniques:
        if uc.get("name") == CONSTRAINT_NAME:
            op.drop_constraint(CONSTRAINT_NAME, TABLE_NAME, type_="unique")
            break

    # 2) Mevcut INDEX'i kontrol et — unique degilse drop edip unique olarak yeniden yarat
    indexes = {ix["name"]: ix for ix in insp.get_indexes(TABLE_NAME)}
    if INDEX_NAME in indexes:
        ix = indexes[INDEX_NAME]
        if not ix.get("unique"):
            op.drop_index(INDEX_NAME, table_name=TABLE_NAME)
            op.create_index(INDEX_NAME, TABLE_NAME, ["idempotency_key"], unique=True)
        # Zaten unique ise dokunma
    else:
        # Index hic yoksa direkt UNIQUE INDEX yarat
        op.create_index(INDEX_NAME, TABLE_NAME, ["idempotency_key"], unique=True)


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if TABLE_NAME not in insp.get_table_names():
        return

    indexes = {ix["name"]: ix for ix in insp.get_indexes(TABLE_NAME)}
    if INDEX_NAME in indexes:
        op.drop_index(INDEX_NAME, table_name=TABLE_NAME)
        op.create_index(INDEX_NAME, TABLE_NAME, ["idempotency_key"])

    op.create_unique_constraint(
        CONSTRAINT_NAME, TABLE_NAME, ["idempotency_key"]
    )
