"""work_orders.is_emri_no drift fix

Onceki migration t0o1p2q3r4s5'te is_emri_no icin hem UniqueConstraint hem de
ayri bir non-unique index olusturulmustu. Model `unique=True + index=True`
ile tek bir unique index bekliyor. Drift'i temizle:

  1) Eski constraint 'work_orders_is_emri_no_key' varsa drop et
  2) Eski non-unique index 'ix_work_orders_is_emri_no' varsa drop et
  3) Unique index 'ix_work_orders_is_emri_no' yarat (yoksa)

Idempotent — fresh DB'de t0o1p2q3r4s5 zaten dogru durumda biraktiysa
hicbir sey yapmaz.

Revision ID: u1p2q3r4s5t6
Revises: t0o1p2q3r4s5
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "u1p2q3r4s5t6"
down_revision = "t0o1p2q3r4s5"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "work_orders" not in insp.get_table_names():
        return

    # 1) Constraint drop (idempotent)
    constraints = {c["name"] for c in insp.get_unique_constraints("work_orders")}
    if "work_orders_is_emri_no_key" in constraints:
        op.drop_constraint(
            "work_orders_is_emri_no_key", "work_orders", type_="unique"
        )

    # 2 + 3) Index — eskiyi at, unique olarak yarat
    indexes = {ix["name"]: ix for ix in insp.get_indexes("work_orders")}
    existing = indexes.get("ix_work_orders_is_emri_no")
    if existing and not existing.get("unique"):
        op.drop_index("ix_work_orders_is_emri_no", table_name="work_orders")
        existing = None

    if not existing:
        op.create_index(
            "ix_work_orders_is_emri_no",
            "work_orders",
            ["is_emri_no"],
            unique=True,
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "work_orders" not in insp.get_table_names():
        return

    indexes = {ix["name"]: ix for ix in insp.get_indexes("work_orders")}
    if "ix_work_orders_is_emri_no" in indexes:
        op.drop_index("ix_work_orders_is_emri_no", table_name="work_orders")

    # Eski yapiyi geri kur
    op.create_unique_constraint(
        "work_orders_is_emri_no_key", "work_orders", ["is_emri_no"]
    )
    op.create_index(
        "ix_work_orders_is_emri_no", "work_orders", ["is_emri_no"]
    )
