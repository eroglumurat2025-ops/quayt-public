"""ServiceRequest'e konteyner_adet + konteyner_tipi + iso_kod (Sprint 16)

User feedback: "Acente talep — kont adedi/tipi/ISO kodu detayini ekleyelim"

Idempotent.

Revision ID: a7v8w9x0y1z2
Revises: z6u7v8w9x0y1
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "a7v8w9x0y1z2"
down_revision = "z6u7v8w9x0y1"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "service_requests" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("service_requests")}

    new_cols = {
        # Acente: kac konteyner istiyor
        "konteyner_adet": sa.Column("konteyner_adet", sa.Integer(), nullable=True),
        # Konteyner tipi: '20' / '40' / '45'
        "konteyner_tipi": sa.Column("konteyner_tipi", sa.String(10), nullable=True),
        # ISO kod: 22G1, 42G1, 45R1, 22T0 vs. (Container'in iso_kod alani ile uyumlu)
        "iso_kod": sa.Column("iso_kod", sa.String(10), nullable=True),
    }

    for name, col in new_cols.items():
        if name not in cols:
            op.add_column("service_requests", col)


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "service_requests" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("service_requests")}
    for c in ("iso_kod", "konteyner_tipi", "konteyner_adet"):
        if c in cols:
            op.drop_column("service_requests", c)
