"""container_interchanges tablosu (EIR — Equipment Interchange Receipt)

Gate'ten gecisen konteynerin fiziksel durumunu, muhur durumunu, hasar
bolgelerini kaydeder. GateEvent ile 1-to-1.

Idempotent.

Revision ID: k1f2a3b4c5d6
Revises: j0e1f2a3b4c5
Create Date: 2026-04-30
"""
from alembic import op
import sqlalchemy as sa


revision = "k1f2a3b4c5d6"
down_revision = "j0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "container_interchanges" in insp.get_table_names():
        return  # zaten var

    op.create_table(
        "container_interchanges",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
        # gate_event_id unique-ligi asagidaki ix_..._gate_event_id (unique=True)
        # ile saglaniyor; Column.unique kullanilirsa duplicate constraint olur
        # ve alembic check drift verir.
        sa.Column("gate_event_id", sa.Integer(), nullable=False),
        sa.Column("konteyner_no", sa.String(20), nullable=False),
        sa.Column("muhur_var", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("muhur_no", sa.String(40), nullable=True),
        sa.Column("muhur_durumu", sa.String(20), nullable=False, server_default="yok"),
        sa.Column("on_hasarli", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("on_aciklama", sa.Text(), nullable=True),
        sa.Column("arka_hasarli", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("arka_aciklama", sa.Text(), nullable=True),
        sa.Column("sol_hasarli", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("sol_aciklama", sa.Text(), nullable=True),
        sa.Column("sag_hasarli", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("sag_aciklama", sa.Text(), nullable=True),
        sa.Column("ust_hasarli", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("ust_aciklama", sa.Text(), nullable=True),
        sa.Column("alt_hasarli", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("alt_aciklama", sa.Text(), nullable=True),
        sa.Column("ic_temiz", sa.Boolean(), nullable=True),
        sa.Column("ic_aciklama", sa.Text(), nullable=True),
        sa.Column("genel_durum", sa.String(20), nullable=False, server_default="A_temiz"),
        sa.Column("foto_paths", sa.JSON(), nullable=True),
        sa.Column("notlar", sa.Text(), nullable=True),
        sa.Column("olusturan_kullanici", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["gate_event_id"], ["gate_events.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_container_interchanges_tenant_id", "container_interchanges", ["tenant_id"])
    op.create_index("ix_container_interchanges_gate_event_id", "container_interchanges", ["gate_event_id"], unique=True)
    op.create_index("ix_container_interchanges_konteyner_no", "container_interchanges", ["konteyner_no"])
    op.create_index("ix_container_interchanges_muhur_durumu", "container_interchanges", ["muhur_durumu"])
    op.create_index("ix_container_interchanges_genel_durum", "container_interchanges", ["genel_durum"])
    op.create_index("ix_interchange_genel_durum", "container_interchanges", ["genel_durum"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "container_interchanges" in insp.get_table_names():
        op.drop_table("container_interchanges")
