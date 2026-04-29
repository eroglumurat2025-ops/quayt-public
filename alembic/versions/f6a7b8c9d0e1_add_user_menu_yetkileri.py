"""add user.menu_yetkileri JSON

Per-user menu yetkileri — admin kullanici yaratirken her birinin hangi
sidebar/nav oğelerini görebileceğini seçer. Liste null/bos -> sadece
varsayılan (rol + admin).

Format: List[str] — sidebar/nav data-key'leri (URL path).
Ornek: ["/yard", "/gate", "/dashboard"]

Idempotent: kolon zaten varsa skip eder (tarayıcıda manuel eklenmis olabilir).

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade():
    """users.menu_yetkileri JSON kolonu ekle (idempotent)."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("users")}
    if "menu_yetkileri" in cols:
        return  # zaten var
    op.add_column(
        "users",
        sa.Column("menu_yetkileri", sa.JSON(), nullable=True),
    )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("users")}
    if "menu_yetkileri" in cols:
        op.drop_column("users", "menu_yetkileri")
