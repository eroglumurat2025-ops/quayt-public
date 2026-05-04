"""tally_records — kapsamli tespit alanlari (hasar / muhur / VGM / foto / belge)

User feedback: "Puantor kayitlari fakir gorunuyor, bir cok hizmet var
gerceginde". Profile-based tally:
  - Sik kullanilan ALANLAR column (queryable + filter)
  - Detaylar 'detay' JSON'da (esnek)

Idempotent.

Revision ID: b8w9x0y1z2a3
Revises: a7v8w9x0y1z2
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "b8w9x0y1z2a3"
down_revision = "a7v8w9x0y1z2"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "tally_records" not in insp.get_table_names():
        return

    cols = {c["name"] for c in insp.get_columns("tally_records")}

    new_cols = {
        # Hasar (var/yok summary — detaylar 'detay' JSON'da)
        "hasar_var": sa.Column("hasar_var", sa.Boolean(), nullable=True),
        # Muhur durumu summary (saglam/kirik/kayip/degisik)
        "muhur_durumu": sa.Column("muhur_durumu", sa.String(20), nullable=True),
        # Brut tartim
        "brut_kg": sa.Column("brut_kg", sa.Float(), nullable=True),
        # VGM onay
        "vgm_onayli": sa.Column("vgm_onayli", sa.Boolean(), nullable=True),
        # DG var/yok summary
        "dg_var": sa.Column("dg_var", sa.Boolean(), nullable=True),
        # Reefer calisma summary (var/yok/arizali)
        "reefer_durumu": sa.Column("reefer_durumu", sa.String(20), nullable=True),
        # Foto urls (multi)
        "foto_urls": sa.Column("foto_urls", sa.JSON(), nullable=True),
        # Belge urls (multi — gumruk formu, tarti fisi vs.)
        "belge_urls": sa.Column("belge_urls", sa.JSON(), nullable=True),
        # Esnek detay JSON: hasar_tipleri, hasar_yerleri, muhur_no'lar, reefer detay, DG detay, ops flag'ler
        "detay": sa.Column("detay", sa.JSON(), nullable=True),
    }

    for name, col in new_cols.items():
        if name not in cols:
            op.add_column("tally_records", col)


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "tally_records" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("tally_records")}
    drop_cols = [
        "detay", "belge_urls", "foto_urls", "reefer_durumu", "dg_var",
        "vgm_onayli", "brut_kg", "muhur_durumu", "hasar_var",
    ]
    for c in drop_cols:
        if c in cols:
            op.drop_column("tally_records", c)
