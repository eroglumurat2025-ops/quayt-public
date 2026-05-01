"""stowage / baplie / container_move tablolari (Faz 2)

Konteyner gemi operasyonu icin yerlesim plani + EDI dosyalari + hareket kaydi.

Yeni tablolar:
  - baplie_files          yuklenen / uretilen BAPLIE/COARRI/MOVINS dosyalari
  - stowage_plans         vessel_call icin yerlesim plani (versiyonlu)
  - stowage_slots         bay/row/tier hucreleri (cell)
  - container_moves       tek konteyner hareketi (discharge/load/restow)
  - crane_assignments     vinc gemi atamasi (vardiya bazli)
  - vardiya_postalari     vardiya kaydi (gun + posta)

Index isimleri ix_<table>_<column> SQLAlchemy convention'una uygun
(model'deki index=True flag'leri bu isimleri otomatik uretiyor — drift olmasin).

Idempotent.

Revision ID: m3h4i5j6k7l8
Revises: l2g3h4i5j6k7
Create Date: 2026-05-01
"""
from alembic import op
import sqlalchemy as sa


revision = "m3h4i5j6k7l8"
down_revision = "l2g3h4i5j6k7"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    # ============================================================
    # 1) baplie_files
    # ============================================================
    if "baplie_files" not in existing_tables:
        op.create_table(
            "baplie_files",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(), nullable=True),
            sa.Column("dosya_adi", sa.String(255), nullable=False),
            sa.Column("dosya_format", sa.String(20), nullable=False),
            sa.Column("yon", sa.String(20), nullable=False),
            sa.Column("dosya_hash", sa.String(64), nullable=True),
            sa.Column("dosya_boyut", sa.Integer(), nullable=True),
            sa.Column("parse_status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("parser_version", sa.String(20), nullable=True),
            sa.Column("parsed_at", sa.DateTime(), nullable=True),
            sa.Column("parse_log", sa.Text(), nullable=True),
            sa.Column("konteyner_sayisi", sa.Integer(), nullable=True),
            sa.Column("ham_metin", sa.Text(), nullable=True),
            sa.Column("yukleyen_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["yukleyen_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_baplie_files_tenant_id", "baplie_files", ["tenant_id"])
        op.create_index("ix_baplie_files_vessel_call_id", "baplie_files", ["vessel_call_id"])
        op.create_index("ix_baplie_files_dosya_format", "baplie_files", ["dosya_format"])
        op.create_index("ix_baplie_files_yon", "baplie_files", ["yon"])
        # unique+index=True modelde => UNIQUE INDEX (constraint degil)
        op.create_index("ix_baplie_files_dosya_hash", "baplie_files", ["dosya_hash"], unique=True)
        op.create_index("ix_baplie_files_parse_status", "baplie_files", ["parse_status"])

    # ============================================================
    # 2) stowage_plans
    # ============================================================
    if "stowage_plans" not in existing_tables:
        op.create_table(
            "stowage_plans",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(), nullable=False),
            sa.Column("yon", sa.String(20), nullable=False, server_default="inbound"),
            sa.Column("surum", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("kaynak_baplie_id", sa.Integer(), nullable=True),
            sa.Column("aktif", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["kaynak_baplie_id"], ["baplie_files.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_stowage_plans_tenant_id", "stowage_plans", ["tenant_id"])
        op.create_index("ix_stowage_plans_vessel_call_id", "stowage_plans", ["vessel_call_id"])
        op.create_index("ix_stowage_plans_yon", "stowage_plans", ["yon"])

    # ============================================================
    # 3) stowage_slots
    # ============================================================
    if "stowage_slots" not in existing_tables:
        op.create_table(
            "stowage_slots",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("stowage_plan_id", sa.Integer(), nullable=False),
            sa.Column("slot_kodu", sa.String(10), nullable=False),
            sa.Column("bay", sa.Integer(), nullable=False),
            sa.Column("row", sa.Integer(), nullable=False),
            sa.Column("tier", sa.Integer(), nullable=False),
            sa.Column("deck_ustu", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("konteyner_no", sa.String(20), nullable=True),
            sa.Column("container_id", sa.Integer(), nullable=True),
            sa.Column("iso_tip", sa.String(10), nullable=True),
            sa.Column("boy_ft", sa.Integer(), nullable=True),
            sa.Column("operator_kod", sa.String(10), nullable=True),
            sa.Column("pol", sa.String(10), nullable=True),
            sa.Column("pod", sa.String(10), nullable=True),
            sa.Column("weight_kg", sa.Float(), nullable=True),
            sa.Column("is_full", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("is_dg", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("is_reefer", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("is_oog", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("imdg_class", sa.String(20), nullable=True),
            sa.Column("un_no", sa.String(10), nullable=True),
            sa.Column("durum", sa.String(30), nullable=False, server_default="onboard_inbound"),
            sa.Column("yon", sa.String(20), nullable=True),
            sa.Column("discharged_at", sa.DateTime(), nullable=True),
            sa.Column("loaded_at", sa.DateTime(), nullable=True),
            sa.Column("ftx_notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["stowage_plan_id"], ["stowage_plans.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["container_id"], ["containers.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_stowage_slots_tenant_id", "stowage_slots", ["tenant_id"])
        op.create_index("ix_stowage_slots_stowage_plan_id", "stowage_slots", ["stowage_plan_id"])
        op.create_index("ix_stowage_slots_slot_kodu", "stowage_slots", ["slot_kodu"])
        op.create_index("ix_stowage_slots_bay", "stowage_slots", ["bay"])
        op.create_index("ix_stowage_slots_konteyner_no", "stowage_slots", ["konteyner_no"])
        op.create_index("ix_stowage_slots_container_id", "stowage_slots", ["container_id"])
        op.create_index("ix_stowage_slots_durum", "stowage_slots", ["durum"])
        op.create_index("ix_stowage_slots_yon", "stowage_slots", ["yon"])
        # Unique composite — bir plan'da bir slot_kodu tek
        op.create_index("ix_stowage_slot_plan_kodu", "stowage_slots", ["stowage_plan_id", "slot_kodu"], unique=True)
        op.create_index("ix_stowage_slot_plan_bay", "stowage_slots", ["stowage_plan_id", "bay"])

    # ============================================================
    # 4) crane_assignments + vardiya_postalari (move'dan onceki bagimliliklar)
    # ============================================================
    if "vardiya_postalari" not in existing_tables:
        op.create_table(
            "vardiya_postalari",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("tarih", sa.DateTime(), nullable=False),
            sa.Column("posta", sa.String(10), nullable=False),
            sa.Column("vardiya_amiri_user_id", sa.Integer(), nullable=True),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vardiya_amiri_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_vardiya_postalari_tenant_id", "vardiya_postalari", ["tenant_id"])
        op.create_index("ix_vardiya_postalari_tarih", "vardiya_postalari", ["tarih"])
        op.create_index("ix_vardiya_tarih_posta", "vardiya_postalari", ["tarih", "posta"], unique=True)

    if "crane_assignments" not in existing_tables:
        op.create_table(
            "crane_assignments",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(), nullable=False),
            sa.Column("equipment_id", sa.Integer(), nullable=False),
            sa.Column("vardiya_postasi_id", sa.Integer(), nullable=True),
            sa.Column("basla", sa.DateTime(), nullable=False),
            sa.Column("bitis", sa.DateTime(), nullable=True),
            sa.Column("hareket_sayisi", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["equipment_id"], ["equipments.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vardiya_postasi_id"], ["vardiya_postalari.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_crane_assignments_tenant_id", "crane_assignments", ["tenant_id"])
        op.create_index("ix_crane_assignments_vessel_call_id", "crane_assignments", ["vessel_call_id"])
        op.create_index("ix_crane_assignments_equipment_id", "crane_assignments", ["equipment_id"])
        op.create_index("ix_crane_assignments_vardiya_postasi_id", "crane_assignments", ["vardiya_postasi_id"])
        op.create_index("ix_crane_assignments_basla", "crane_assignments", ["basla"])

    # ============================================================
    # 5) container_moves
    # ============================================================
    if "container_moves" not in existing_tables:
        op.create_table(
            "container_moves",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(), nullable=False),
            sa.Column("konteyner_no", sa.String(20), nullable=False),
            sa.Column("container_id", sa.Integer(), nullable=True),
            sa.Column("hareket", sa.String(20), nullable=False),
            sa.Column("timestamp", sa.DateTime(), nullable=False),
            sa.Column("slot_kodu", sa.String(10), nullable=True),
            sa.Column("stowage_slot_id", sa.Integer(), nullable=True),
            sa.Column("crane_assignment_id", sa.Integer(), nullable=True),
            sa.Column("operator_user_id", sa.Integer(), nullable=True),
            sa.Column("yard_slot_id", sa.Integer(), nullable=True),
            sa.Column("sure_saniye", sa.Integer(), nullable=True),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["container_id"], ["containers.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["stowage_slot_id"], ["stowage_slots.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["crane_assignment_id"], ["crane_assignments.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["operator_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["yard_slot_id"], ["yard_slots.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_container_moves_tenant_id", "container_moves", ["tenant_id"])
        op.create_index("ix_container_moves_vessel_call_id", "container_moves", ["vessel_call_id"])
        op.create_index("ix_container_moves_konteyner_no", "container_moves", ["konteyner_no"])
        op.create_index("ix_container_moves_hareket", "container_moves", ["hareket"])
        op.create_index("ix_container_moves_timestamp", "container_moves", ["timestamp"])
        op.create_index("ix_container_moves_crane_assignment_id", "container_moves", ["crane_assignment_id"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    for tbl in (
        "container_moves",
        "crane_assignments",
        "vardiya_postalari",
        "stowage_slots",
        "stowage_plans",
        "baplie_files",
    ):
        if tbl in existing_tables:
            op.drop_table(tbl)
