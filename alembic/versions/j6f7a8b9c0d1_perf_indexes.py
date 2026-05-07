"""Faz 15.2 — Performance index'leri (FK + hot filter)

`scripts/db_index_audit.py` raporundan cikan eksikler:
  - 28 FK kolonu indexsiz (P1) — JOIN performansi
  - 8 hot filter kolonu indexsiz (P2) — WHERE/ORDER perf

Migration tum index'leri idempotent olarak ekler. Her index icin:
  - Tablo + kolon var mi kontrol
  - Index zaten var mi kontrol
  - Yoksa olustur

PostgreSQL: CONCURRENTLY kullanilmiyor cunku Alembic transaction icinde,
ama tablolar genelde kucuk + offline migration. Production'da daha buyuk
table icin manuel CREATE INDEX CONCURRENTLY tercih edilebilir.

Revision ID: j6f7a8b9c0d1
Revises: i5e6f7a8b9c0
Create Date: 2026-05-08
"""
from alembic import op
import sqlalchemy as sa


revision = "j6f7a8b9c0d1"
down_revision = "i5e6f7a8b9c0"
branch_labels = None
depends_on = None


# (index_name, table_name, [columns]) — idempotent eklenecek
INDEXES = [
    # ============ P1: FK kolonu indexsiz (28) ============
    ("ix_baplie_files_yukleyen_user_id", "baplie_files", ["yukleyen_user_id"]),
    ("ix_cfs_containers_container_id", "cfs_containers", ["container_id"]),
    ("ix_container_events_hesap_id", "container_events", ["hesap_id"]),
    ("ix_container_moves_container_id", "container_moves", ["container_id"]),
    ("ix_container_moves_stowage_slot_id", "container_moves", ["stowage_slot_id"]),
    ("ix_container_moves_operator_user_id", "container_moves", ["operator_user_id"]),
    ("ix_container_moves_yard_slot_id", "container_moves", ["yard_slot_id"]),
    ("ix_invoice_items_calculation_item_id", "invoice_items", ["calculation_item_id"]),
    ("ix_load_list_atandigi_slot_id", "load_list", ["atandigi_slot_id"]),
    ("ix_notice_of_readiness_accepted_by_user_id", "notice_of_readiness", ["accepted_by_user_id"]),
    ("ix_paketleme_tipleri_created_by_user_id", "paketleme_tipleri", ["created_by_user_id"]),
    ("ix_posta_bekleme_cfs_container_id", "posta_bekleme", ["cfs_container_id"]),
    ("ix_posta_bekleme_puantor_user_id", "posta_bekleme", ["puantor_user_id"]),
    ("ix_service_change_logs_service_id", "service_change_logs", ["service_id"]),
    ("ix_service_change_logs_rate_id", "service_change_logs", ["rate_id"]),
    ("ix_service_rates_service_id", "service_rates", ["service_id"]),
    ("ix_services_category_id", "services", ["category_id"]),
    ("ix_statement_of_facts_hazirlayan_user_id", "statement_of_facts", ["hazirlayan_user_id"]),
    ("ix_stowage_plans_kaynak_baplie_id", "stowage_plans", ["kaynak_baplie_id"]),
    ("ix_vardiya_postalari_vardiya_amiri_user_id", "vardiya_postalari", ["vardiya_amiri_user_id"]),
    ("ix_vessel_call_events_user_id", "vessel_call_events", ["user_id"]),
    ("ix_vessel_call_events_berth_allocation_id", "vessel_call_events", ["berth_allocation_id"]),
    ("ix_vessel_calls_created_by", "vessel_calls", ["created_by"]),
    ("ix_vessel_services_invoice_id", "vessel_services", ["invoice_id"]),
    ("ix_vessel_services_created_by_user_id", "vessel_services", ["created_by_user_id"]),
    ("ix_work_orders_onaylayan_user_id", "work_orders", ["onaylayan_user_id"]),
    ("ix_work_orders_created_by_user_id", "work_orders", ["created_by_user_id"]),
    ("ix_yuk_cinsleri_created_by_user_id", "yuk_cinsleri", ["created_by_user_id"]),

    # ============ P2: Hot filter kolonu indexsiz (5) ============
    # NOT: kaldirilan 3 madde (calculation_items.konteyner_no,
    # manifestos.vessel_id, page_visits.user_id) modelde mevcut
    # kolonlar degil — audit script'inde stale referans temizlendi.
    ("ix_calculation_items_kaynak_id", "calculation_items", ["kaynak_id"]),
    ("ix_calculation_items_kaynak_tip", "calculation_items", ["kaynak_tip"]),
    ("ix_container_events_zaman", "container_events", ["zaman"]),
    ("ix_containers_durum", "containers", ["durum"]),
    ("ix_stowage_plans_aktif", "stowage_plans", ["aktif"]),
]


def _exists(insp, table_name: str, index_name: str) -> bool:
    if table_name not in insp.get_table_names():
        return False
    return any(ix["name"] == index_name for ix in insp.get_indexes(table_name))


def _has_columns(insp, table_name: str, columns: list) -> bool:
    if table_name not in insp.get_table_names():
        return False
    cols = {c["name"] for c in insp.get_columns(table_name)}
    return all(col in cols for col in columns)


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    for index_name, table_name, columns in INDEXES:
        if not _has_columns(insp, table_name, columns):
            # Tablo veya kolon yoksa atla (silinmis olabilir)
            continue
        if _exists(insp, table_name, index_name):
            continue
        try:
            op.create_index(index_name, table_name, columns)
        except Exception:
            # Race condition / paralel migration — devam et
            pass


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # Ters sirada drop
    for index_name, table_name, columns in reversed(INDEXES):
        if not _exists(insp, table_name, index_name):
            continue
        try:
            op.drop_index(index_name, table_name=table_name)
        except Exception:
            pass
