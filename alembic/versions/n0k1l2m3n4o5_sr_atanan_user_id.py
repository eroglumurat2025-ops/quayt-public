"""service_requests.atanan_user_id (Vardiya Yonetimi atama uyumu)

Yanasma + posta talepleri Vardiya Yonetimi'nde atanabilsin diye
ServiceRequest'e atanan_user_id FK alani eklenir. Eskisi (atanan_kullanici
string) backward compat icin kalir.

Revision ID: n0k1l2m3n4o5
Revises: m9j0k1l2m3n4
Create Date: 2026-05-09
"""
from alembic import op
import sqlalchemy as sa


revision = "n0k1l2m3n4o5"
down_revision = "m9j0k1l2m3n4"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "service_requests" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("service_requests")}
    if "atanan_user_id" not in cols:
        op.add_column(
            "service_requests",
            sa.Column(
                "atanan_user_id", sa.Integer,
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )

    # Index
    indexes = {ix["name"] for ix in insp.get_indexes("service_requests")}
    if "ix_service_requests_atanan_user_id" not in indexes:
        op.create_index(
            "ix_service_requests_atanan_user_id",
            "service_requests", ["atanan_user_id"],
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "service_requests" not in insp.get_table_names():
        return

    indexes = {ix["name"] for ix in insp.get_indexes("service_requests")}
    if "ix_service_requests_atanan_user_id" in indexes:
        op.drop_index(
            "ix_service_requests_atanan_user_id",
            table_name="service_requests",
        )

    cols = {c["name"] for c in insp.get_columns("service_requests")}
    if "atanan_user_id" in cols:
        op.drop_column("service_requests", "atanan_user_id")
