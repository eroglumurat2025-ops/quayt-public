"""service_requests.vardiya + posta_bekleme tablosu (Sprint 16 Faz III)

User feedback: "Talep girislerinde acente ve 3.sahis hizmet vardiya
secimi: 1.vardiya 08-16, 2.vardiya 16-24. Puantor bu saatlere gore
posta bekleme baslatacak ve bitirecek. Dakikalar toplanacak, tam saate
yuvarlanacak ve tahakkuka yansiyacak."

Yeni alanlar:
  - service_requests.vardiya  String(1)  # '1' veya '2'

Yeni tablo:
  - posta_bekleme — operasyon sirasinda ortaya cikan bekleme kayitlari
    (yagmur, ekipman ariza, gumruk evrak, vs.)

Idempotent.

Revision ID: e1a2b3c4d5e6
Revises: d0z1a2b3c4d5
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "e1a2b3c4d5e6"
down_revision = "d0z1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    table_names = set(insp.get_table_names())

    # 1) service_requests.vardiya
    if "service_requests" in table_names:
        cols = {c["name"] for c in insp.get_columns("service_requests")}
        if "vardiya" not in cols:
            op.add_column(
                "service_requests",
                sa.Column("vardiya", sa.String(1), nullable=True),
            )

    # 2) posta_bekleme tablosu
    if "posta_bekleme" not in table_names:
        op.create_table(
            "posta_bekleme",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(),
                      sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
                      nullable=False, server_default="1"),
            # Parent: CFS request (zorunlu) ve opsiyonel CFS container satiri
            sa.Column("cfs_request_id", sa.Integer(),
                      sa.ForeignKey("cfs_requests.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("cfs_container_id", sa.Integer(),
                      sa.ForeignKey("cfs_containers.id", ondelete="SET NULL"),
                      nullable=True),
            # Puantor (kayit eden)
            sa.Column("puantor_user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="SET NULL"),
                      nullable=True),
            # Vardiya snapshot (talepteki vardiya — 1 veya 2)
            sa.Column("vardiya", sa.String(1), nullable=True),
            # Bekleme sebebi (zorunlu — yagmur / ariza / evrak / gumruk / vs.)
            sa.Column("sebep", sa.Text(), nullable=False),
            # Zaman damgalari
            sa.Column("baslangic_at", sa.DateTime(), nullable=False),
            sa.Column("bitis_at", sa.DateTime(), nullable=True),
            # Hesaplanan dakika (bitis_at set olunca otomatik)
            sa.Column("dakika", sa.Integer(), nullable=True),
            # Durum: devam_ediyor | tamamlandi
            sa.Column("durum", sa.String(20), nullable=False, server_default="devam_ediyor"),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_posta_bekleme_cfs_request_id", "posta_bekleme", ["cfs_request_id"])
        op.create_index("ix_posta_bekleme_durum", "posta_bekleme", ["durum"])
        op.create_index("ix_posta_bekleme_tenant_id", "posta_bekleme", ["tenant_id"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    table_names = set(insp.get_table_names())

    if "posta_bekleme" in table_names:
        for ix in ("ix_posta_bekleme_tenant_id", "ix_posta_bekleme_durum",
                   "ix_posta_bekleme_cfs_request_id"):
            try:
                op.drop_index(ix, table_name="posta_bekleme")
            except Exception:
                pass
        op.drop_table("posta_bekleme")

    if "service_requests" in table_names:
        cols = {c["name"] for c in insp.get_columns("service_requests")}
        if "vardiya" in cols:
            op.drop_column("service_requests", "vardiya")
