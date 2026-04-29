"""kantar firmalari + weighing_tickets (VGM Dogrulanmis Brut Agirlik)

Resmi T.C. DGM standartinda VGM belgesi modulu.
KantarFirma: master data (multiple kantar firmasi tanimlanabilir).
WeighingTicket: bir VGM tartim kaydi (DBA Belge No, kantar+arac+konteyner).

Idempotent: tablolar zaten varsa skip.

Revision ID: h8c9d0e1f2a3
Revises: g7b8c9d0e1f2
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "h8c9d0e1f2a3"
down_revision = "g7b8c9d0e1f2"
branch_labels = None
depends_on = None


def _has_table(insp, name):
    return name in insp.get_table_names()


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # ============ kantar_firmalari ============
    if not _has_table(insp, "kantar_firmalari"):
        op.create_table(
            "kantar_firmalari",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vergi_no", sa.String(20), nullable=False),
            sa.Column("unvan", sa.String(200), nullable=False),
            sa.Column("operator_no", sa.String(50), nullable=False),
            sa.Column("kantar_no", sa.String(20), nullable=False),
            sa.Column("lokasyon", sa.String(100), nullable=True),
            sa.Column("yontem", sa.String(20), nullable=False, server_default="yontem1"),
            sa.Column("aktif", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        )
        op.create_index("ix_kantar_firmalari_tenant_id", "kantar_firmalari", ["tenant_id"])
        op.create_index("ix_kantar_firmalari_vergi_no", "kantar_firmalari", ["vergi_no"])

    # ============ weighing_tickets ============
    if not _has_table(insp, "weighing_tickets"):
        op.create_table(
            "weighing_tickets",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("dba_belge_no", sa.String(30), nullable=False),
            sa.Column("tartim_tarihi", sa.DateTime(), nullable=False),
            sa.Column("kantar_firma_id", sa.Integer(), nullable=True),
            sa.Column("kantar_vergi_no", sa.String(20), nullable=False),
            sa.Column("kantar_unvan", sa.String(200), nullable=False),
            sa.Column("kantar_operator_no", sa.String(50), nullable=False),
            sa.Column("kantar_no", sa.String(20), nullable=False),
            sa.Column("yontem", sa.String(20), nullable=False, server_default="yontem1"),
            sa.Column("lokasyon", sa.String(100), nullable=True),
            sa.Column("container_id", sa.Integer(), nullable=True),
            sa.Column("konteyner_no", sa.String(20), nullable=False),
            sa.Column("pay_load_kg", sa.Integer(), nullable=True),
            sa.Column("dara_kg", sa.Integer(), nullable=True),
            sa.Column("dogrulanmis_brut_kg", sa.Integer(), nullable=False),
            sa.Column("yuklenecegi_terminal", sa.String(200), nullable=True),
            sa.Column("yukleten_vergi_no", sa.String(20), nullable=True),
            sa.Column("yukleten_unvan", sa.String(200), nullable=True),
            sa.Column("operator_tc", sa.String(11), nullable=True),
            sa.Column("operator_ad", sa.String(100), nullable=True),
            sa.Column("arac_plaka", sa.String(50), nullable=False),
            sa.Column("arac_bos_kg", sa.Integer(), nullable=True),
            sa.Column("foto1_path", sa.String(300), nullable=True),
            sa.Column("foto2_path", sa.String(300), nullable=True),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("durum", sa.String(20), nullable=False, server_default="kesin"),
            sa.Column("olusturan_kullanici", sa.String(50), nullable=True),
            sa.Column("iptal_eden", sa.String(50), nullable=True),
            sa.Column("iptal_sebebi", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["kantar_firma_id"], ["kantar_firmalari.id"]),
            sa.ForeignKeyConstraint(["container_id"], ["containers.id"]),
            # NOT: dba_belge_no unique constraint, asagidaki unique index ile saglaniyor
            # (model'de unique=True + index=True secildigi icin alembic check
            # tek bir 'unique index' bekliyor — duplicate constraint olmasin)
        )
        op.create_index("ix_weighing_tickets_tenant_id", "weighing_tickets", ["tenant_id"])
        op.create_index("ix_weighing_tickets_dba_belge_no", "weighing_tickets", ["dba_belge_no"], unique=True)
        op.create_index("ix_weighing_tickets_tartim_tarihi", "weighing_tickets", ["tartim_tarihi"])
        op.create_index("ix_weighing_tickets_konteyner_no", "weighing_tickets", ["konteyner_no"])
        op.create_index("ix_weighing_tickets_arac_plaka", "weighing_tickets", ["arac_plaka"])
        op.create_index("ix_weighing_tickets_durum", "weighing_tickets", ["durum"])
        op.create_index("ix_weighing_tickets_kantar_firma_id", "weighing_tickets", ["kantar_firma_id"])
        op.create_index("ix_weighing_tickets_container_id", "weighing_tickets", ["container_id"])
        op.create_index("ix_weighing_tarih_durum", "weighing_tickets", ["tartim_tarihi", "durum"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if _has_table(insp, "weighing_tickets"):
        op.drop_table("weighing_tickets")
    if _has_table(insp, "kantar_firmalari"):
        op.drop_table("kantar_firmalari")
