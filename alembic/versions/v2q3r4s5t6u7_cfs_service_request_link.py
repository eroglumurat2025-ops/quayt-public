"""cfs_requests.service_request_id linki

ServiceRequest (acente/3.sahis talep) -> CfsRequest baglantisi.
Stuffing/stripping kategorili talepler onaylandiginda otomatik CfsRequest
olusur, puantor el terminalinden gerceklestirir.

Idempotent.

Revision ID: v2q3r4s5t6u7
Revises: u1p2q3r4s5t6
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "v2q3r4s5t6u7"
down_revision = "u1p2q3r4s5t6"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "cfs_requests" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("cfs_requests")}
    if "service_request_id" not in cols:
        op.add_column(
            "cfs_requests",
            sa.Column("service_request_id", sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            "fk_cfs_service_request_id",
            "cfs_requests",
            "service_requests",
            ["service_request_id"],
            ["id"],
            ondelete="SET NULL",
        )
        existing_idx = {ix["name"] for ix in insp.get_indexes("cfs_requests")}
        if "ix_cfs_requests_service_request_id" not in existing_idx:
            op.create_index(
                "ix_cfs_requests_service_request_id",
                "cfs_requests",
                ["service_request_id"],
            )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "cfs_requests" not in insp.get_table_names():
        return
    existing_idx = {ix["name"] for ix in insp.get_indexes("cfs_requests")}
    if "ix_cfs_requests_service_request_id" in existing_idx:
        op.drop_index("ix_cfs_requests_service_request_id", table_name="cfs_requests")
    try:
        op.drop_constraint(
            "fk_cfs_service_request_id", "cfs_requests", type_="foreignkey"
        )
    except Exception:
        pass
    cols = {c["name"] for c in insp.get_columns("cfs_requests")}
    if "service_request_id" in cols:
        op.drop_column("cfs_requests", "service_request_id")
