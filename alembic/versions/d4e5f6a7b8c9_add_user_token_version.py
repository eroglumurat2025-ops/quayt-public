"""add user.token_version (Q1 W1 missed migration)

Q1 W1'de JWT revocation eklenirken User modeline token_version sutunu
eklendi ama Alembic migration uretilmedi (baseline stamp_head sonrasi
ilk model degisikligi olarak gozden kacti).

Production'da hata: column users.token_version does not exist.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade():
    """Users tablosuna token_version sutunu ekle (default=1).

    Idempotent: baseline migration zaman zaman regenere edildiginde
    bu sutunu da iceriyor (line 473). CI fresh DB'de duplicate column
    hatasi vermesin diye var olup olmadigini kontrol ediyoruz.
    """
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("users")}
    if "token_version" in cols:
        return  # baseline veya onceki migration zaten ekledi
    op.add_column(
        "users",
        sa.Column(
            "token_version",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
    )
    op.alter_column("users", "token_version", server_default=None)


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("users")}
    if "token_version" in cols:
        op.drop_column("users", "token_version")
