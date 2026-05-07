"""Faz 19 — push_subscriptions tablosu (Web Push)

Revision ID: l8h9i0j1k2l3
Revises: k7g8h9i0j1k2
Create Date: 2026-05-08
"""
from alembic import op
import sqlalchemy as sa


revision = "l8h9i0j1k2l3"
down_revision = "k7g8h9i0j1k2"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "push_subscriptions" in insp.get_table_names():
        return

    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer,
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tenant_id", sa.Integer,
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False, default=1),
        sa.Column("endpoint", sa.Text, nullable=False, unique=True),
        sa.Column("p256dh_key", sa.Text, nullable=False),
        sa.Column("auth_key", sa.Text, nullable=False),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column("cihaz_ad", sa.String(100), nullable=True),
        sa.Column("aktif", sa.Boolean, default=True, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("last_used_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"])
    op.create_index("ix_push_subscriptions_tenant_id", "push_subscriptions", ["tenant_id"])
    op.create_index("ix_push_sub_user_aktif", "push_subscriptions", ["user_id", "aktif"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "push_subscriptions" in insp.get_table_names():
        op.drop_table("push_subscriptions")
