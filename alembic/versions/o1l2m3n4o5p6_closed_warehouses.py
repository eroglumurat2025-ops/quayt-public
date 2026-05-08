"""closed_warehouses + warehouse_lots tablolari (Kapali Depo)

Yard'dan farkli, kapali bina + m² + kapasite + FIFO lot mantigi.

Revision ID: o1l2m3n4o5p6
Revises: n0k1l2m3n4o5
Create Date: 2026-05-09
"""
from alembic import op
import sqlalchemy as sa


revision = "o1l2m3n4o5p6"
down_revision = "n0k1l2m3n4o5"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # ============ closed_warehouses ============
    if "closed_warehouses" not in insp.get_table_names():
        op.create_table(
            "closed_warehouses",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer,
                      sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                      nullable=False, default=1),
            sa.Column("kod", sa.String(20), nullable=False),
            sa.Column("ad", sa.String(200), nullable=False),
            sa.Column("aciklama", sa.Text, nullable=True),
            sa.Column("en_m", sa.Float, nullable=False),
            sa.Column("boy_m", sa.Float, nullable=False),
            sa.Column("yukseklik_m", sa.Float, nullable=True),
            sa.Column("alan_m2", sa.Float, nullable=False),
            sa.Column("hacim_m3", sa.Float, nullable=True),
            sa.Column("kapasite", sa.Float, nullable=True),
            sa.Column("kapasite_birimi", sa.String(20), nullable=True),
            sa.Column("tip", sa.String(30), default="genel", nullable=False),
            sa.Column("lokasyon", sa.String(200), nullable=True),
            sa.Column("rıhtım_yakinlik_m", sa.Float, nullable=True),
            sa.Column("aktif", sa.Boolean, default=True, nullable=False),
            sa.Column("durum", sa.String(20), default="bos", nullable=False),
            sa.Column("notlar", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
            sa.Column("created_by_user_id", sa.Integer,
                      sa.ForeignKey("users.id", ondelete="SET NULL"),
                      nullable=True),
        )
        op.create_index("ix_closed_warehouses_tenant_id", "closed_warehouses", ["tenant_id"])
        op.create_index("ix_closed_warehouses_kod", "closed_warehouses", ["kod"])
        op.create_index("ix_closed_warehouses_tip", "closed_warehouses", ["tip"])
        op.create_index("ix_closed_warehouses_aktif", "closed_warehouses", ["aktif"])
        op.create_index("ix_closed_warehouses_durum", "closed_warehouses", ["durum"])
        op.create_index("ix_closed_warehouses_created_by_user_id", "closed_warehouses", ["created_by_user_id"])
        op.create_unique_constraint("uq_warehouse_tenant_kod", "closed_warehouses", ["tenant_id", "kod"])
        op.create_index("ix_warehouse_tenant_aktif", "closed_warehouses", ["tenant_id", "aktif"])

    # ============ warehouse_lots ============
    if "warehouse_lots" not in insp.get_table_names():
        op.create_table(
            "warehouse_lots",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer,
                      sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                      nullable=False, default=1),
            sa.Column("warehouse_id", sa.Integer,
                      sa.ForeignKey("closed_warehouses.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("lot_no", sa.String(50), nullable=False),
            sa.Column("yuk_cinsi", sa.String(150), nullable=False),
            sa.Column("paketleme_tipi", sa.String(150), nullable=True),
            sa.Column("miktar", sa.Float, nullable=False),
            sa.Column("miktar_birimi", sa.String(20), default="palet", nullable=False),
            sa.Column("customer_id", sa.Integer,
                      sa.ForeignKey("customers.id", ondelete="SET NULL"),
                      nullable=True),
            sa.Column("bl_no", sa.String(50), nullable=True),
            sa.Column("giris_tarihi", sa.DateTime, nullable=False),
            sa.Column("cikis_tarihi", sa.DateTime, nullable=True),
            sa.Column("durum", sa.String(20), default="depoda", nullable=False),
            sa.Column("kalan_miktar", sa.Float, nullable=True),
            sa.Column("notlar", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("created_by_user_id", sa.Integer,
                      sa.ForeignKey("users.id", ondelete="SET NULL"),
                      nullable=True),
        )
        op.create_index("ix_warehouse_lots_tenant_id", "warehouse_lots", ["tenant_id"])
        op.create_index("ix_warehouse_lots_warehouse_id", "warehouse_lots", ["warehouse_id"])
        op.create_index("ix_warehouse_lots_lot_no", "warehouse_lots", ["lot_no"])
        op.create_index("ix_warehouse_lots_customer_id", "warehouse_lots", ["customer_id"])
        op.create_index("ix_warehouse_lots_bl_no", "warehouse_lots", ["bl_no"])
        op.create_index("ix_warehouse_lots_giris_tarihi", "warehouse_lots", ["giris_tarihi"])
        op.create_index("ix_warehouse_lots_cikis_tarihi", "warehouse_lots", ["cikis_tarihi"])
        op.create_index("ix_warehouse_lots_durum", "warehouse_lots", ["durum"])
        op.create_index("ix_warehouse_lots_created_by_user_id", "warehouse_lots", ["created_by_user_id"])
        op.create_index("ix_lot_warehouse_durum", "warehouse_lots", ["warehouse_id", "durum"])
        op.create_index("ix_lot_customer_giris", "warehouse_lots", ["customer_id", "giris_tarihi"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "warehouse_lots" in insp.get_table_names():
        op.drop_table("warehouse_lots")
    if "closed_warehouses" in insp.get_table_names():
        op.drop_table("closed_warehouses")
