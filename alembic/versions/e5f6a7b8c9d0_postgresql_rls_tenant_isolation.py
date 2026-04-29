"""postgresql row-level security for tenant isolation

Belt-and-suspenders multi-tenant koruma:
  - ORM event listener (app/database.py): Python kontrol
  - PostgreSQL RLS (bu migration): DB kontrol — ham SQL bypass'i bile yakalanir

Kullanim:
  Application baglantisi her transaction basinda set'liyor:
    SET LOCAL app.current_tenant_id = '<id>';

  RLS policy bu degeri okuyup row'lari filtreler.
  Tenant context yoksa (CLI/migration) BYPASS ROLE kullanilir.

Production rollout:
  - Migration policy'leri olusturur
  - app/database.py SET LOCAL'i transaction basinda yapar (sonraki sprint)
  - Mevcut event listener calismaya devam eder (catch-all)

NOT: Migration superuser gerektirir. PostgreSQL'de quayt_user superuser
degilse 'postgres' role'unu kullanir.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa


revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


# Tenant_id sutunu olan tablolar — RLS policy uygulanacak
TENANT_TABLES = [
    "users",
    "customers",
    "calculations",
    "containers",
    "invoices",
    "payments",
    "manifestos",
    "bls",
    "yard_blocks",
    "gate_events",
    "berths",
    "berth_allocations",
    "equipments",
    "service_categories",
    "services",
    "vessels",
    "arrival_requests",
    "cfs_requests",
    "liquid_tanks",
    "liquid_operations",
    "service_requests",
    "tally_records",
    "event_logs",
]


def upgrade():
    """RLS aktiflestir + tenant filter policy ekle."""
    for table in TENANT_TABLES:
        # 1. RLS aktiflestir
        op.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')

        # 2. FORCE — table owner bile bypass etmesin (DDL hariç)
        op.execute(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')

        # 3. Tenant filter policy
        # current_setting('app.current_tenant_id', true) yumusak okuma:
        #   - Set degilse NULL doner, hata vermez
        #   - NULL ise hicbir row gosterme (USING false)
        op.execute(f'''
            CREATE POLICY {table}_tenant_isolation ON {table}
            FOR ALL
            USING (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::int
                OR current_setting('app.bypass_rls', true) = 'on'
            )
            WITH CHECK (
                tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::int
                OR current_setting('app.bypass_rls', true) = 'on'
            )
        ''')

    # bypass_rls flag'i: CLI, migration, admin operations icin.
    # Application connection'i SET LOCAL app.current_tenant_id ile filter alir.
    # Migration/CLI: SET LOCAL app.bypass_rls = 'on' ile bypass.


def downgrade():
    for table in reversed(TENANT_TABLES):
        op.execute(f'DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}')
        op.execute(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
