"""stowage_plans — teyit_edildi + teyit_at + teyit_kullanici (Sprint 16 Faz V)

User feedback: Sanal yukleme drag-drop sonrasi plan teyit edilir,
BAPLIE export edilip gemiye gonderilir, operasyon teyit sonrasi yuklemeye
baslanir.

Yeni alanlar:
  - teyit_edildi (Boolean, default False)
  - teyit_at (DateTime, nullable)
  - teyit_kullanici (String 50, nullable)

Idempotent.

Revision ID: f2b3c4d5e6f7
Revises: e1a2b3c4d5e6
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "f2b3c4d5e6f7"
down_revision = "e1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "stowage_plans" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("stowage_plans")}
    if "teyit_edildi" not in cols:
        op.add_column("stowage_plans", sa.Column("teyit_edildi", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "teyit_at" not in cols:
        op.add_column("stowage_plans", sa.Column("teyit_at", sa.DateTime(), nullable=True))
    if "teyit_kullanici" not in cols:
        op.add_column("stowage_plans", sa.Column("teyit_kullanici", sa.String(50), nullable=True))


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "stowage_plans" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("stowage_plans")}
    for c in ("teyit_kullanici", "teyit_at", "teyit_edildi"):
        if c in cols:
            op.drop_column("stowage_plans", c)
