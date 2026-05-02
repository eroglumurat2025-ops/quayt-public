"""User 2FA (TOTP) + login attempt lockout

users tablosuna 2FA ve lockout alanlarini ekler.

Idempotent.

Revision ID: s9n0o1p2q3r4
Revises: r8m9n0o1p2q3
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "s9n0o1p2q3r4"
down_revision = "r8m9n0o1p2q3"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "users" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("users")}

    # 2FA
    if "totp_secret" not in cols:
        op.add_column("users", sa.Column("totp_secret", sa.String(64), nullable=True))
    if "totp_enabled" not in cols:
        op.add_column(
            "users",
            sa.Column("totp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "totp_last_code" not in cols:
        # Replay prevention — son kullanilan TOTP kodu (6 hane)
        op.add_column("users", sa.Column("totp_last_code", sa.String(8), nullable=True))
    if "totp_last_used_at" not in cols:
        op.add_column("users", sa.Column("totp_last_used_at", sa.DateTime(), nullable=True))

    # Lockout
    if "failed_login_count" not in cols:
        op.add_column(
            "users",
            sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0"),
        )
    if "last_failed_login_at" not in cols:
        op.add_column("users", sa.Column("last_failed_login_at", sa.DateTime(), nullable=True))
    if "locked_until" not in cols:
        op.add_column("users", sa.Column("locked_until", sa.DateTime(), nullable=True))


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "users" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("users")}

    for col in (
        "locked_until", "last_failed_login_at", "failed_login_count",
        "totp_last_used_at", "totp_last_code", "totp_enabled", "totp_secret",
    ):
        if col in cols:
            op.drop_column("users", col)
