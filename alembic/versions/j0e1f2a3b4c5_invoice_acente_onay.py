"""invoice acente onay akisi alanlari

Tarife birimi acente icin tahakkuk olusturup onaya gonderir.
Acente onayladiginda cari kaydi olusur, finans takibe alir.

Idempotent.

Revision ID: j0e1f2a3b4c5
Revises: i9d0e1f2a3b4
Create Date: 2026-04-30
"""
from alembic import op
import sqlalchemy as sa


revision = "j0e1f2a3b4c5"
down_revision = "i9d0e1f2a3b4"
branch_labels = None
depends_on = None


def _has_col(insp, table, col):
    if table not in insp.get_table_names():
        return False
    return any(c["name"] == col for c in insp.get_columns(table))


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not _has_col(insp, "invoices", "acente_onay_durumu"):
        op.add_column(
            "invoices",
            sa.Column(
                "acente_onay_durumu", sa.String(20),
                nullable=False, server_default="yok",
            ),
        )
        op.create_index(
            "ix_invoices_acente_onay_durumu",
            "invoices", ["acente_onay_durumu"],
        )

    if not _has_col(insp, "invoices", "acente_onay_tarihi"):
        op.add_column(
            "invoices",
            sa.Column("acente_onay_tarihi", sa.DateTime(), nullable=True),
        )

    if not _has_col(insp, "invoices", "acente_red_sebebi"):
        op.add_column(
            "invoices",
            sa.Column("acente_red_sebebi", sa.Text(), nullable=True),
        )

    if not _has_col(insp, "invoices", "acente_onay_yapan"):
        op.add_column(
            "invoices",
            sa.Column("acente_onay_yapan", sa.String(50), nullable=True),
        )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for col in (
        "acente_onay_yapan",
        "acente_red_sebebi",
        "acente_onay_tarihi",
        "acente_onay_durumu",
    ):
        if _has_col(insp, "invoices", col):
            if col == "acente_onay_durumu":
                op.drop_index("ix_invoices_acente_onay_durumu", table_name="invoices")
            op.drop_column("invoices", col)
