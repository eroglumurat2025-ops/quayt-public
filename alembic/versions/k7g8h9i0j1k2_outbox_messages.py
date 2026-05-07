"""Faz 18 — EDI/ERP outbox messages tablosu

Outbox pattern: dis sistemlere (gumruk EDI, ERP, VTS, webhook) gonderilecek
mesajlarin guvenilir kuyrugu. Dispatcher worker bu tablodan okur, dis
sisteme post eder, basarisizsa retry'lar (exponential backoff).

Revision ID: k7g8h9i0j1k2
Revises: j6f7a8b9c0d1
Create Date: 2026-05-08
"""
from alembic import op
import sqlalchemy as sa


revision = "k7g8h9i0j1k2"
down_revision = "j6f7a8b9c0d1"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "outbox_messages" in insp.get_table_names():
        return  # Idempotent

    op.create_table(
        "outbox_messages",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer,
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False, default=1),
        sa.Column("target", sa.String(30), nullable=False),
        sa.Column("message_type", sa.String(50), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("endpoint_url", sa.String(500), nullable=True),
        sa.Column("status", sa.String(20), default="pending", nullable=False),
        sa.Column("retry_count", sa.Integer, default=0, nullable=False),
        sa.Column("max_retries", sa.Integer, default=5, nullable=False),
        sa.Column("next_attempt_at", sa.DateTime, nullable=True),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column("response_data", sa.JSON, nullable=True),
        # NOT: unique kisitlamasi index uzerinden saglanir (asagida unique=True)
        # Model ile birebir uyum icin sa.Column'da unique=True KOYMUYORUZ.
        sa.Column("idempotency_key", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("sent_at", sa.DateTime, nullable=True),
        sa.Column("created_by_user_id", sa.Integer,
                  sa.ForeignKey("users.id", ondelete="SET NULL"),
                  nullable=True),
    )

    # Index'ler
    op.create_index("ix_outbox_messages_tenant_id", "outbox_messages", ["tenant_id"])
    op.create_index("ix_outbox_messages_target", "outbox_messages", ["target"])
    op.create_index("ix_outbox_messages_message_type", "outbox_messages", ["message_type"])
    op.create_index("ix_outbox_messages_status", "outbox_messages", ["status"])
    op.create_index("ix_outbox_messages_next_attempt_at", "outbox_messages", ["next_attempt_at"])
    op.create_index("ix_outbox_messages_idempotency_key", "outbox_messages", ["idempotency_key"], unique=True)
    op.create_index("ix_outbox_messages_created_by_user_id", "outbox_messages", ["created_by_user_id"])
    op.create_index("ix_outbox_status_next", "outbox_messages", ["status", "next_attempt_at"])
    op.create_index("ix_outbox_target_type", "outbox_messages", ["target", "message_type"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "outbox_messages" in insp.get_table_names():
        op.drop_table("outbox_messages")
