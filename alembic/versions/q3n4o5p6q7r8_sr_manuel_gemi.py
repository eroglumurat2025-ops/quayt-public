"""ServiceRequest — manuel gemi yanasma alanlari

Musteri sistemde sefer kaydi olmadigi gemi icin yanasma talebi acabilsin diye:
- manuel_gemi_adi
- manuel_imo
- manuel_eta
- manuel_acente
- manuel_sefer_no

Liman tarafi onayinda bu bilgilerle vessel_calls kaydi acar.

Revision ID: q3n4o5p6q7r8
Revises: p2m3n4o5p6q7
Create Date: 2026-05-08
"""
from alembic import op
import sqlalchemy as sa


revision = "q3n4o5p6q7r8"
down_revision = "p2m3n4o5p6q7"
branch_labels = None
depends_on = None


def _has_column(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade():
    # Idempotent: alanlar yoksa ekle
    if not _has_column("service_requests", "manuel_gemi_adi"):
        op.add_column(
            "service_requests",
            sa.Column("manuel_gemi_adi", sa.String(200), nullable=True),
        )
    if not _has_column("service_requests", "manuel_imo"):
        op.add_column(
            "service_requests",
            sa.Column("manuel_imo", sa.String(20), nullable=True),
        )
    if not _has_column("service_requests", "manuel_eta"):
        op.add_column(
            "service_requests",
            sa.Column("manuel_eta", sa.DateTime(), nullable=True),
        )
    if not _has_column("service_requests", "manuel_acente"):
        op.add_column(
            "service_requests",
            sa.Column("manuel_acente", sa.String(200), nullable=True),
        )
    if not _has_column("service_requests", "manuel_sefer_no"):
        op.add_column(
            "service_requests",
            sa.Column("manuel_sefer_no", sa.String(50), nullable=True),
        )


def downgrade():
    for col in (
        "manuel_sefer_no", "manuel_acente", "manuel_eta",
        "manuel_imo", "manuel_gemi_adi",
    ):
        if _has_column("service_requests", col):
            op.drop_column("service_requests", col)
