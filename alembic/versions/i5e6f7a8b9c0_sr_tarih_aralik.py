"""service_requests'e tarih_basla + tarih_bitis (Sprint 16 Faz V ek2)

User feedback: 'Posta talebi 2 tarih secimi olmali, tarihlere gore
vardiya secilecek. Vardiyalar 3 adet: 08-16, 16-24, 24-08.'

Yeni alanlar:
  - tarih_basla (DateTime, nullable) — operasyon baslangic
  - tarih_bitis (DateTime, nullable) — operasyon bitis

Vardiyalar JSON olarak ek_hizmetler icinde tutulacak (vardiyalar: [1,2,3]).
Mevcut vardiya (String(1)) field'i geriye uyumluluk icin korunacak.

Idempotent.

Revision ID: i5e6f7a8b9c0
Revises: h4d5e6f7a8b9
Create Date: 2026-05-06
"""
from alembic import op
import sqlalchemy as sa


revision = "i5e6f7a8b9c0"
down_revision = "h4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "service_requests" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("service_requests")}
    if "tarih_basla" not in cols:
        op.add_column("service_requests", sa.Column("tarih_basla", sa.DateTime(), nullable=True))
    if "tarih_bitis" not in cols:
        op.add_column("service_requests", sa.Column("tarih_bitis", sa.DateTime(), nullable=True))


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "service_requests" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("service_requests")}
    for c in ("tarih_bitis", "tarih_basla"):
        if c in cols:
            op.drop_column("service_requests", c)
