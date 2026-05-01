"""baplie_files.dosya_hash UNIQUE CONSTRAINT -> UNIQUE INDEX

Sorun: m3h4i5j6k7l8 migration'inda hem UniqueConstraint hem de non-unique
index olusturuluyordu. Modelde mapped_column(unique=True, index=True) ile
SQLAlchemy tek UNIQUE INDEX bekliyordu — alembic check drift veriyordu.

Bu migration production DB'sini model ile senkronlar:
  - DROP CONSTRAINT uq_baplie_files_dosya_hash
  - DROP INDEX ix_baplie_files_dosya_hash (non-unique olan)
  - CREATE UNIQUE INDEX ix_baplie_files_dosya_hash

m3h4i5j6k7l8 dosyasi da duzeltildi — sifirdan baslayan ortamlarda dogru
yapida olusturulur (UniqueConstraint yerine direkt UNIQUE INDEX).

Idempotent — varlik kontrolu yapar.

Revision ID: n4i5j6k7l8m9
Revises: m3h4i5j6k7l8
Create Date: 2026-05-01
"""
from alembic import op
import sqlalchemy as sa


revision = "n4i5j6k7l8m9"
down_revision = "m3h4i5j6k7l8"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "baplie_files" not in insp.get_table_names():
        return

    # 1) UniqueConstraint varsa drop et
    uniques = insp.get_unique_constraints("baplie_files")
    for uc in uniques:
        if uc.get("name") == "uq_baplie_files_dosya_hash":
            op.drop_constraint("uq_baplie_files_dosya_hash", "baplie_files", type_="unique")
            break

    # 2) Mevcut index'i drop et + UNIQUE olarak yeniden olustur
    indexes = {ix["name"]: ix for ix in insp.get_indexes("baplie_files")}
    if "ix_baplie_files_dosya_hash" in indexes:
        ix = indexes["ix_baplie_files_dosya_hash"]
        if not ix.get("unique"):
            op.drop_index("ix_baplie_files_dosya_hash", table_name="baplie_files")
            op.create_index("ix_baplie_files_dosya_hash", "baplie_files", ["dosya_hash"], unique=True)
    else:
        # Index hic yok — sadece UNIQUE INDEX yarat
        op.create_index("ix_baplie_files_dosya_hash", "baplie_files", ["dosya_hash"], unique=True)


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "baplie_files" not in insp.get_table_names():
        return

    indexes = {ix["name"]: ix for ix in insp.get_indexes("baplie_files")}
    if "ix_baplie_files_dosya_hash" in indexes:
        op.drop_index("ix_baplie_files_dosya_hash", table_name="baplie_files")
        op.create_index("ix_baplie_files_dosya_hash", "baplie_files", ["dosya_hash"])

    # UniqueConstraint geri ekle
    op.create_unique_constraint(
        "uq_baplie_files_dosya_hash", "baplie_files", ["dosya_hash"]
    )
