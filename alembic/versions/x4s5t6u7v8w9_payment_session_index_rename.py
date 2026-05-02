"""service_requests.payment_session_id index ismi standardize

Onceki migration w3r4s5t6u7v8 'ix_sr_payment_session_id' ismi kullaniyordu.
SQLAlchemy convention: 'ix_service_requests_payment_session_id'.

Bu migration:
  1. Eski isimli index varsa drop
  2. Standart isimli index yoksa create
  Idempotent.

Revision ID: x4s5t6u7v8w9
Revises: w3r4s5t6u7v8
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "x4s5t6u7v8w9"
down_revision = "w3r4s5t6u7v8"
branch_labels = None
depends_on = None


OLD_NAME = "ix_sr_payment_session_id"
NEW_NAME = "ix_service_requests_payment_session_id"


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "service_requests" not in insp.get_table_names():
        return

    existing = {ix["name"] for ix in insp.get_indexes("service_requests")}

    # Drop old name if present
    if OLD_NAME in existing:
        op.drop_index(OLD_NAME, table_name="service_requests")

    # Add new name if missing
    if NEW_NAME not in existing or OLD_NAME in existing:
        # OLD_NAME drop edildi, simdi new_name ekle
        try:
            op.create_index(
                NEW_NAME,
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
    existing = {ix["name"] for ix in insp.get_indexes("service_requests")}
    if NEW_NAME in existing:
        op.drop_index(NEW_NAME, table_name="service_requests")
    if OLD_NAME not in existing:
        op.create_index(OLD_NAME, "service_requests", ["payment_session_id"])
