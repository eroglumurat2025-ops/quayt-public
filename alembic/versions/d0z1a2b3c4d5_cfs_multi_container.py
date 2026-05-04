"""cfs_containers — Multi-konteyner CFS yapisi (Sprint 16 Faz II)

User feedback: "1 BL'de 10 konteyner ic dolum yapacak. 1. konteyner
dolduruldu muhurlendi -> durum sekmesi acilabilir olsun, detaylar
gorunsun."

Mevcut yapi tek konteynerlik. Yeni yapi: 1 CfsRequest = N CfsContainer.
Her container'in kendi durumu, muhuru, agirligi, fotosu, tally kayitlari.

Yeni tablolar:
  - cfs_containers (CFS altindaki konteynerler, sira_no'lu)

Yeni alanlar:
  - tally_records.cfs_container_id (tally konteyner satirina bagli)

Idempotent.

Revision ID: d0z1a2b3c4d5
Revises: c9x0y1z2a3b4
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "d0z1a2b3c4d5"
down_revision = "c9x0y1z2a3b4"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    table_names = set(insp.get_table_names())

    # 1) cfs_containers tablosu
    if "cfs_containers" not in table_names:
        op.create_table(
            "cfs_containers",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False, server_default="1"),
            sa.Column("cfs_request_id", sa.Integer(), sa.ForeignKey("cfs_requests.id", ondelete="CASCADE"), nullable=False),
            # Yard'da var olan konteynere link (opsiyonel)
            sa.Column("container_id", sa.Integer(), sa.ForeignKey("containers.id", ondelete="SET NULL"), nullable=True),
            sa.Column("sira_no", sa.Integer(), nullable=False, server_default="1"),
            # Konteyner kimligi
            sa.Column("konteyner_no", sa.String(20), nullable=True),
            sa.Column("konteyner_tipi", sa.String(10), nullable=True),  # '20' / '40' / '45'
            sa.Column("iso_kod", sa.String(10), nullable=True),  # 22G1, 42G1, 45R1
            # Durum: bekliyor | dolduruluyor | tamam | hata
            sa.Column("durum", sa.String(20), nullable=False, server_default="bekliyor"),
            # Muhur numaralari (acente / liman / gumruk)
            sa.Column("muhur_no_acente", sa.String(50), nullable=True),
            sa.Column("muhur_no_liman", sa.String(50), nullable=True),
            sa.Column("muhur_no_gumruk", sa.String(50), nullable=True),
            # Tartim ve sayim
            sa.Column("brut_kg", sa.Float(), nullable=True),
            sa.Column("net_kg", sa.Float(), nullable=True),
            sa.Column("paket_sayisi", sa.Integer(), nullable=True),
            # Operasyon zamanlari
            sa.Column("baslangic_at", sa.DateTime(), nullable=True),
            sa.Column("bitis_at", sa.DateTime(), nullable=True),
            # Multi-upload + esnek detay
            sa.Column("foto_urls", sa.JSON(), nullable=True),
            sa.Column("belge_urls", sa.JSON(), nullable=True),
            sa.Column("detay", sa.JSON(), nullable=True),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        # SQLAlchemy convention: ix_<table>_<column> (index=True default)
        op.create_index("ix_cfs_containers_cfs_request_id", "cfs_containers", ["cfs_request_id"])
        op.create_index("ix_cfs_containers_konteyner_no", "cfs_containers", ["konteyner_no"])
        op.create_index("ix_cfs_containers_durum", "cfs_containers", ["durum"])
        op.create_index("ix_cfs_containers_tenant_id", "cfs_containers", ["tenant_id"])
        # CFS icinde sira_no benzersiz — UniqueConstraint (index degil)
        op.create_unique_constraint(
            "ux_cfsc_cfs_sira", "cfs_containers", ["cfs_request_id", "sira_no"]
        )

    # 2) tally_records.cfs_container_id
    if "tally_records" in table_names:
        cols = {c["name"] for c in insp.get_columns("tally_records")}
        if "cfs_container_id" not in cols:
            op.add_column(
                "tally_records",
                sa.Column(
                    "cfs_container_id", sa.Integer(),
                    sa.ForeignKey("cfs_containers.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            )
            # SQLAlchemy convention: ix_tally_records_cfs_container_id
            op.create_index(
                "ix_tally_records_cfs_container_id", "tally_records",
                ["cfs_container_id"]
            )


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    table_names = set(insp.get_table_names())

    if "tally_records" in table_names:
        cols = {c["name"] for c in insp.get_columns("tally_records")}
        if "cfs_container_id" in cols:
            try:
                op.drop_index("ix_tally_records_cfs_container_id", table_name="tally_records")
            except Exception:
                pass
            op.drop_column("tally_records", "cfs_container_id")

    if "cfs_containers" in table_names:
        try:
            op.drop_constraint("ux_cfsc_cfs_sira", "cfs_containers", type_="unique")
        except Exception:
            pass
        for ix in ("ix_cfs_containers_tenant_id", "ix_cfs_containers_durum",
                   "ix_cfs_containers_konteyner_no", "ix_cfs_containers_cfs_request_id"):
            try:
                op.drop_index(ix, table_name="cfs_containers")
            except Exception:
                pass
        op.drop_table("cfs_containers")
