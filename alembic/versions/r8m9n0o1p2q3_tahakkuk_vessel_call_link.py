"""Tahakkuk: vessel_call_id linki + CalculationItem kaynak_tip/kaynak_id

Mevcut Calculation modelini "tahakkuk" olarak vessel_call'a bagliyoruz.
CalculationItem'a kaynak_tip + kaynak_id ekliyoruz ki otomatik onerilen
satirlarin hangi move/service'den turedigi izlenebilsin (idempotency + audit).

Idempotent.

Revision ID: r8m9n0o1p2q3
Revises: q7l8m9n0o1p2
Create Date: 2026-05-02
"""
from alembic import op
import sqlalchemy as sa


revision = "r8m9n0o1p2q3"
down_revision = "q7l8m9n0o1p2"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # 1) calculations.vessel_call_id
    if "calculations" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("calculations")}
        if "vessel_call_id" not in cols:
            op.add_column(
                "calculations",
                sa.Column("vessel_call_id", sa.Integer(), nullable=True),
            )
            op.create_foreign_key(
                "fk_calculations_vessel_call_id",
                "calculations",
                "vessel_calls",
                ["vessel_call_id"],
                ["id"],
                ondelete="SET NULL",
            )
            existing_idx = {ix["name"] for ix in insp.get_indexes("calculations")}
            if "ix_calculations_vessel_call_id" not in existing_idx:
                op.create_index(
                    "ix_calculations_vessel_call_id",
                    "calculations",
                    ["vessel_call_id"],
                )

    # 2) calculation_items.kaynak_tip + kaynak_id
    if "calculation_items" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("calculation_items")}
        if "kaynak_tip" not in cols:
            op.add_column(
                "calculation_items",
                sa.Column("kaynak_tip", sa.String(20), nullable=True),
            )
        if "kaynak_id" not in cols:
            op.add_column(
                "calculation_items",
                sa.Column("kaynak_id", sa.Integer(), nullable=True),
            )
        existing_idx = {ix["name"] for ix in insp.get_indexes("calculation_items")}
        if "ix_calc_items_kaynak" not in existing_idx:
            op.create_index(
                "ix_calc_items_kaynak",
                "calculation_items",
                ["calculation_id", "kaynak_tip", "kaynak_id"],
            )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "calculation_items" in insp.get_table_names():
        existing_idx = {ix["name"] for ix in insp.get_indexes("calculation_items")}
        if "ix_calc_items_kaynak" in existing_idx:
            op.drop_index("ix_calc_items_kaynak", table_name="calculation_items")
        cols = {c["name"] for c in insp.get_columns("calculation_items")}
        if "kaynak_id" in cols:
            op.drop_column("calculation_items", "kaynak_id")
        if "kaynak_tip" in cols:
            op.drop_column("calculation_items", "kaynak_tip")

    if "calculations" in insp.get_table_names():
        existing_idx = {ix["name"] for ix in insp.get_indexes("calculations")}
        if "ix_calculations_vessel_call_id" in existing_idx:
            op.drop_index("ix_calculations_vessel_call_id", table_name="calculations")
        try:
            op.drop_constraint(
                "fk_calculations_vessel_call_id", "calculations", type_="foreignkey"
            )
        except Exception:
            pass
        cols = {c["name"] for c in insp.get_columns("calculations")}
        if "vessel_call_id" in cols:
            op.drop_column("calculations", "vessel_call_id")
