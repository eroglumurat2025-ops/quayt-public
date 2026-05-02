"""users.puantor_tipi + cfs_requests.atanan_user_id (Faz 15a)

Puantor tipi (gemi/saha/her_ikisi) — el terminalinde gosterilecek isleri filtreler.
CFS'e atanan_user_id eklenir — vardiya amiri saha puantorune atayabilir.

Idempotent.

Revision ID: y5t6u7v8w9x0
Revises: x4s5t6u7v8w9
Create Date: 2026-05-03
"""
from alembic import op
import sqlalchemy as sa


revision = "y5t6u7v8w9x0"
down_revision = "x4s5t6u7v8w9"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1) users.puantor_tipi
    if "users" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("users")}
        if "puantor_tipi" not in cols:
            op.add_column(
                "users",
                sa.Column("puantor_tipi", sa.String(20), nullable=True),
            )
            op.create_index(
                "ix_users_puantor_tipi",
                "users",
                ["puantor_tipi"],
            )

    # 2) cfs_requests.atanan_user_id
    if "cfs_requests" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("cfs_requests")}
        if "atanan_user_id" not in cols:
            op.add_column(
                "cfs_requests",
                sa.Column("atanan_user_id", sa.Integer(), nullable=True),
            )
            op.create_foreign_key(
                "fk_cfs_atanan_user_id",
                "cfs_requests",
                "users",
                ["atanan_user_id"],
                ["id"],
                ondelete="SET NULL",
            )
            op.create_index(
                "ix_cfs_requests_atanan_user_id",
                "cfs_requests",
                ["atanan_user_id"],
            )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "cfs_requests" in insp.get_table_names():
        existing = {ix["name"] for ix in insp.get_indexes("cfs_requests")}
        if "ix_cfs_requests_atanan_user_id" in existing:
            op.drop_index("ix_cfs_requests_atanan_user_id", table_name="cfs_requests")
        try:
            op.drop_constraint("fk_cfs_atanan_user_id", "cfs_requests", type_="foreignkey")
        except Exception:
            pass
        cols = {c["name"] for c in insp.get_columns("cfs_requests")}
        if "atanan_user_id" in cols:
            op.drop_column("cfs_requests", "atanan_user_id")

    if "users" in insp.get_table_names():
        existing = {ix["name"] for ix in insp.get_indexes("users")}
        if "ix_users_puantor_tipi" in existing:
            op.drop_index("ix_users_puantor_tipi", table_name="users")
        cols = {c["name"] for c in insp.get_columns("users")}
        if "puantor_tipi" in cols:
            op.drop_column("users", "puantor_tipi")
