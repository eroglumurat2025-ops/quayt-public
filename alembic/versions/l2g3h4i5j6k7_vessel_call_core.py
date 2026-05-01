"""vessel_call cekirdek tablolari + Manifesto/BerthAllocation/ArrivalRequest FK

VesselCall = bir geminin tek bir liman ugraginin parent kaydi. Tum
operasyonel kayitlar (manifest, yanasma, NOR, SOF) buna baglanir.

Yeni tablolar:
  - vessel_calls          (sefer master)
  - vessel_call_events    (durum/yasam dongusu log)
  - notice_of_readiness   (NOR — operasyon hazirlik bildirimi)
  - statement_of_facts    (SOF — sefer olay raporu)

Mevcut tablolara nullable FK eklenir:
  - manifestos.vessel_call_id
  - berth_allocations.vessel_call_id
  - arrival_requests.vessel_call_id

Idempotent.

Revision ID: l2g3h4i5j6k7
Revises: k1f2a3b4c5d6
Create Date: 2026-05-01
"""
from alembic import op
import sqlalchemy as sa


revision = "l2g3h4i5j6k7"
down_revision = "k1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    # ============================================================
    # 1) vessel_calls
    # ============================================================
    if "vessel_calls" not in existing_tables:
        op.create_table(
            "vessel_calls",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_id", sa.Integer(), nullable=False),
            sa.Column("tip", sa.String(20), nullable=False, server_default="container"),
            sa.Column("sefer_no", sa.String(50), nullable=True),
            sa.Column("voyage_no", sa.String(50), nullable=True),
            # Estimated
            sa.Column("eta", sa.DateTime(), nullable=True),
            sa.Column("etb", sa.DateTime(), nullable=True),
            sa.Column("etso", sa.DateTime(), nullable=True),
            sa.Column("etd", sa.DateTime(), nullable=True),
            # Actual
            sa.Column("ata", sa.DateTime(), nullable=True),
            sa.Column("atb", sa.DateTime(), nullable=True),
            sa.Column("atso", sa.DateTime(), nullable=True),
            sa.Column("atd", sa.DateTime(), nullable=True),
            # Acente / master
            sa.Column("agent_id", sa.Integer(), nullable=True),
            sa.Column("master_name", sa.String(150), nullable=True),
            # Voyage
            sa.Column("port_of_origin", sa.String(80), nullable=True),
            sa.Column("port_of_destination", sa.String(80), nullable=True),
            # Tonaj
            sa.Column("gross_tonnage", sa.Float(), nullable=True),
            sa.Column("deadweight", sa.Float(), nullable=True),
            sa.Column("arrival_draft_m", sa.Float(), nullable=True),
            sa.Column("departure_draft_m", sa.Float(), nullable=True),
            # State
            sa.Column("durum", sa.String(30), nullable=False, server_default="pre_arrival"),
            # Notes + audit
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("created_by", sa.Integer(), nullable=True),
            # FK'ler
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_id"], ["vessels.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["agent_id"], ["customers.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_vessel_calls_tenant_id", "vessel_calls", ["tenant_id"])
        op.create_index("ix_vessel_calls_vessel_id", "vessel_calls", ["vessel_id"])
        op.create_index("ix_vessel_calls_eta", "vessel_calls", ["eta"])
        op.create_index("ix_vessel_calls_durum", "vessel_calls", ["durum"])
        op.create_index("ix_vessel_calls_sefer_no", "vessel_calls", ["sefer_no"])
        op.create_index("ix_vessel_calls_agent_id", "vessel_calls", ["agent_id"])
        op.create_index("ix_vessel_calls_vessel_eta", "vessel_calls", ["vessel_id", "eta"])
        op.create_index("ix_vessel_calls_durum_eta", "vessel_calls", ["durum", "eta"])
        op.create_index("ix_vessel_calls_tip", "vessel_calls", ["tip"])

    # ============================================================
    # 2) vessel_call_events
    # ============================================================
    if "vessel_call_events" not in existing_tables:
        op.create_table(
            "vessel_call_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(), nullable=False),
            sa.Column("event_type", sa.String(40), nullable=False),
            sa.Column("from_durum", sa.String(30), nullable=True),
            sa.Column("to_durum", sa.String(30), nullable=True),
            sa.Column("timestamp", sa.DateTime(), nullable=False),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("berth_allocation_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["berth_allocation_id"], ["berth_allocations.id"], ondelete="SET NULL"),
        )
        # Composite — model __table_args__ ile birebir esleseceq
        op.create_index("ix_vc_event_call_time", "vessel_call_events", ["vessel_call_id", "timestamp"])
        # Scalar index'ler — SQLAlchemy convention 'ix_<table>_<column>'
        op.create_index("ix_vessel_call_events_vessel_call_id", "vessel_call_events", ["vessel_call_id"])
        op.create_index("ix_vessel_call_events_event_type", "vessel_call_events", ["event_type"])
        op.create_index("ix_vessel_call_events_tenant_id", "vessel_call_events", ["tenant_id"])
        op.create_index("ix_vessel_call_events_timestamp", "vessel_call_events", ["timestamp"])

    # ============================================================
    # 3) notice_of_readiness
    # ============================================================
    if "notice_of_readiness" not in existing_tables:
        op.create_table(
            "notice_of_readiness",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(), nullable=False),
            sa.Column("tendered_at", sa.DateTime(), nullable=False),
            sa.Column("tendered_by", sa.String(150), nullable=True),
            sa.Column("accepted_at", sa.DateTime(), nullable=True),
            sa.Column("accepted_by_user_id", sa.Integer(), nullable=True),
            sa.Column("rejected_at", sa.DateTime(), nullable=True),
            sa.Column("reject_reason", sa.Text(), nullable=True),
            sa.Column("dosya_path", sa.String(500), nullable=True),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_notice_of_readiness_vessel_call_id", "notice_of_readiness", ["vessel_call_id"])
        op.create_index("ix_notice_of_readiness_tenant_id", "notice_of_readiness", ["tenant_id"])
        op.create_index("ix_notice_of_readiness_tendered_at", "notice_of_readiness", ["tendered_at"])

    # ============================================================
    # 4) statement_of_facts
    # ============================================================
    if "statement_of_facts" not in existing_tables:
        op.create_table(
            "statement_of_facts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(), nullable=False),
            sa.Column("hazirlanan_tarih", sa.DateTime(), nullable=False),
            sa.Column("hazirlayan_user_id", sa.Integer(), nullable=True),
            sa.Column("olaylar", sa.JSON(), nullable=True),
            sa.Column("dosya_path", sa.String(500), nullable=True),
            sa.Column("muhurlu", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("muhur_tarihi", sa.DateTime(), nullable=True),
            sa.Column("notlar", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["vessel_call_id"], ["vessel_calls.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["hazirlayan_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_statement_of_facts_vessel_call_id", "statement_of_facts", ["vessel_call_id"])
        op.create_index("ix_statement_of_facts_tenant_id", "statement_of_facts", ["tenant_id"])

    # ============================================================
    # 5) Mevcut tablolara nullable vessel_call_id FK ekle
    # ============================================================
    def _has_column(table: str, col: str) -> bool:
        return table in existing_tables and col in {c["name"] for c in insp.get_columns(table)}

    if "manifestos" in existing_tables and not _has_column("manifestos", "vessel_call_id"):
        op.add_column(
            "manifestos",
            sa.Column("vessel_call_id", sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            "fk_manifestos_vessel_call",
            "manifestos", "vessel_calls",
            ["vessel_call_id"], ["id"],
            ondelete="SET NULL",
        )
        op.create_index("ix_manifestos_vessel_call_id", "manifestos", ["vessel_call_id"])

    if "berth_allocations" in existing_tables and not _has_column("berth_allocations", "vessel_call_id"):
        op.add_column(
            "berth_allocations",
            sa.Column("vessel_call_id", sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            "fk_berth_alloc_vessel_call",
            "berth_allocations", "vessel_calls",
            ["vessel_call_id"], ["id"],
            ondelete="SET NULL",
        )
        op.create_index("ix_berth_allocations_vessel_call_id", "berth_allocations", ["vessel_call_id"])

    if "arrival_requests" in existing_tables and not _has_column("arrival_requests", "vessel_call_id"):
        op.add_column(
            "arrival_requests",
            sa.Column("vessel_call_id", sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            "fk_arrival_req_vessel_call",
            "arrival_requests", "vessel_calls",
            ["vessel_call_id"], ["id"],
            ondelete="SET NULL",
        )
        op.create_index("ix_arrival_requests_vessel_call_id", "arrival_requests", ["vessel_call_id"])


def downgrade():
    """Geri alma — yeni tablolar ve FK'ler kaldirilir."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    def _has_column(table: str, col: str) -> bool:
        return table in existing_tables and col in {c["name"] for c in insp.get_columns(table)}

    # Once mevcut tablolardan FK + column kaldir
    if _has_column("arrival_requests", "vessel_call_id"):
        op.drop_index("ix_arrival_requests_vessel_call_id", table_name="arrival_requests")
        op.drop_constraint("fk_arrival_req_vessel_call", "arrival_requests", type_="foreignkey")
        op.drop_column("arrival_requests", "vessel_call_id")

    if _has_column("berth_allocations", "vessel_call_id"):
        op.drop_index("ix_berth_allocations_vessel_call_id", table_name="berth_allocations")
        op.drop_constraint("fk_berth_alloc_vessel_call", "berth_allocations", type_="foreignkey")
        op.drop_column("berth_allocations", "vessel_call_id")

    if _has_column("manifestos", "vessel_call_id"):
        op.drop_index("ix_manifestos_vessel_call_id", table_name="manifestos")
        op.drop_constraint("fk_manifestos_vessel_call", "manifestos", type_="foreignkey")
        op.drop_column("manifestos", "vessel_call_id")

    # Sonra yeni tablolar (CASCADE iliskileri ile birlikte gider)
    for tbl in ("statement_of_facts", "notice_of_readiness", "vessel_call_events", "vessel_calls"):
        if tbl in existing_tables:
            op.drop_table(tbl)
