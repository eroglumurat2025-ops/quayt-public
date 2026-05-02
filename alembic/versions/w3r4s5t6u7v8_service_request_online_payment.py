"""service_requests.online_payment alanlari (Faz 14b)

3.sahis musteri online sanal POS odeme akisi:
  - payment_provider: 'iyzico' / 'paytr' / 'mock'
  - payment_session_id: provider session/token
  - payment_transaction_id: banka tarafi islem no
  - payment_status: pending / success / failed / cancelled
  - payment_amount: gercekten odenen tutar
  - payment_paid_at: odeme zamani
  - payment_card_masked: 411111****1111

Idempotent.

Revision ID: w3r4s5t6u7v8
Revises: v2q3r4s5t6u7
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "w3r4s5t6u7v8"
down_revision = "v2q3r4s5t6u7"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "service_requests" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("service_requests")}

    new_cols = {
        "payment_provider": sa.Column("payment_provider", sa.String(30), nullable=True),
        "payment_session_id": sa.Column("payment_session_id", sa.String(100), nullable=True),
        "payment_transaction_id": sa.Column("payment_transaction_id", sa.String(100), nullable=True),
        "payment_status": sa.Column("payment_status", sa.String(20), nullable=True),
        "payment_amount": sa.Column("payment_amount", sa.Float(), nullable=True),
        "payment_paid_at": sa.Column("payment_paid_at", sa.DateTime(), nullable=True),
        "payment_card_masked": sa.Column("payment_card_masked", sa.String(30), nullable=True),
        "payment_raw_response": sa.Column("payment_raw_response", sa.JSON(), nullable=True),
    }

    for name, col in new_cols.items():
        if name not in cols:
            op.add_column("service_requests", col)

    existing_idx = {ix["name"] for ix in insp.get_indexes("service_requests")}
    if "ix_sr_payment_session_id" not in existing_idx and "payment_session_id" not in cols:
        # Yeni eklediysek index olustur
        op.create_index(
            "ix_sr_payment_session_id",
            "service_requests",
            ["payment_session_id"],
        )
    elif "ix_sr_payment_session_id" not in existing_idx:
        # Mevcut tabloda index yoksa ekleme dene
        try:
            op.create_index(
                "ix_sr_payment_session_id",
                "service_requests",
                ["payment_session_id"],
            )
        except Exception:
            pass


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "service_requests" not in insp.get_table_names():
        return

    existing_idx = {ix["name"] for ix in insp.get_indexes("service_requests")}
    if "ix_sr_payment_session_id" in existing_idx:
        op.drop_index("ix_sr_payment_session_id", table_name="service_requests")

    cols = {c["name"] for c in insp.get_columns("service_requests")}
    drop_cols = [
        "payment_raw_response", "payment_card_masked", "payment_paid_at",
        "payment_amount", "payment_status", "payment_transaction_id",
        "payment_session_id", "payment_provider",
    ]
    for c in drop_cols:
        if c in cols:
            op.drop_column("service_requests", c)
