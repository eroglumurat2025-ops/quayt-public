"""load_list tablosu — COPRAR/yuklenecek konteyner listesi (Plan'dan ayri)

User feedback: 'BAPLIE siliyorum yine de liste kaliyor, calisma tamamen
basarisiz. Dogru kurguyu yapalim.'

Mimari sorun: Mevcut sistemde COPRAR yuklemesi placeholder StowageSlot
(bay>=900) olusturuyordu — bu kavramsal olarak yanlis (Load List ≠ Plan).

Yeni mimari:
  - StowagePlan = sadece bay/row/tier grid yapisi
  - StowageSlot = gercek slot pozisyonu (bay<900)
  - LoadList = yuklenecek konteyner listesi (bagimsiz, plan'da degil)

Migration:
  1. load_list tablosu olustur
  2. Mevcut bay>=900 placeholder slot'lari load_list'e tasi (data preserve)
  3. bay>=900 placeholder slotlari sil

Idempotent.

Revision ID: g3c4d5e6f7a8
Revises: f2b3c4d5e6f7
Create Date: 2026-05-04
"""
from alembic import op
import sqlalchemy as sa


revision = "g3c4d5e6f7a8"
down_revision = "f2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    table_names = set(insp.get_table_names())

    # 1) load_list tablosu
    if "load_list" not in table_names:
        op.create_table(
            "load_list",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.Integer(),
                      sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
                      nullable=False, server_default="1"),
            sa.Column("vessel_call_id", sa.Integer(),
                      sa.ForeignKey("vessel_calls.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("kaynak_baplie_id", sa.Integer(),
                      sa.ForeignKey("baplie_files.id", ondelete="CASCADE"),
                      nullable=True),
            # Konteyner kimligi
            sa.Column("konteyner_no", sa.String(20), nullable=True),
            sa.Column("iso_tip", sa.String(10), nullable=True),
            sa.Column("boy_ft", sa.Integer(), nullable=True),
            sa.Column("operator_kod", sa.String(10), nullable=True),
            sa.Column("booking_no", sa.String(50), nullable=True),
            # Lokasyon
            sa.Column("pol", sa.String(10), nullable=True),
            sa.Column("pod", sa.String(10), nullable=True),
            sa.Column("place_of_delivery", sa.String(10), nullable=True),
            # Yuk bilgileri
            sa.Column("weight_kg", sa.Float(), nullable=True),
            sa.Column("is_full", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_dg", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_reefer", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_oog", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("imdg_class", sa.String(20), nullable=True),
            sa.Column("un_no", sa.String(10), nullable=True),
            sa.Column("ftx_notlar", sa.Text(), nullable=True),
            # Durum: bekliyor (yuklenmemis) / atandi (slot'a yerlesti) / yuklendi (gemiye yuklendi)
            sa.Column("durum", sa.String(20), nullable=False, server_default="bekliyor"),
            # Atandigi slot (varsa)
            sa.Column("atandigi_slot_id", sa.Integer(),
                      sa.ForeignKey("stowage_slots.id", ondelete="SET NULL"),
                      nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_load_list_vessel_call_id", "load_list", ["vessel_call_id"])
        op.create_index("ix_load_list_durum", "load_list", ["durum"])
        op.create_index("ix_load_list_pod", "load_list", ["pod"])
        op.create_index("ix_load_list_konteyner_no", "load_list", ["konteyner_no"])
        op.create_index("ix_load_list_tenant_id", "load_list", ["tenant_id"])
        op.create_index("ix_load_list_kaynak_baplie_id", "load_list", ["kaynak_baplie_id"])

    # 2) Mevcut bay >= 900 placeholder slot'lari load_list'e tasi
    if "stowage_slots" in table_names and "load_list" in set(insp.get_table_names()):
        # Tasima: stowage_slots WHERE bay >= 900 -> load_list
        bind.execute(sa.text("""
            INSERT INTO load_list (
                tenant_id, vessel_call_id, kaynak_baplie_id,
                konteyner_no, iso_tip, boy_ft, operator_kod,
                pol, pod, weight_kg,
                is_full, is_dg, is_reefer, is_oog,
                imdg_class, un_no, ftx_notlar,
                durum, created_at, updated_at
            )
            SELECT
                ss.tenant_id, sp.vessel_call_id, sp.kaynak_baplie_id,
                ss.konteyner_no, ss.iso_tip, ss.boy_ft, ss.operator_kod,
                ss.pol, ss.pod, ss.weight_kg,
                ss.is_full, ss.is_dg, ss.is_reefer, ss.is_oog,
                ss.imdg_class, ss.un_no, ss.ftx_notlar,
                'bekliyor', NOW(), NOW()
            FROM stowage_slots ss
            JOIN stowage_plans sp ON sp.id = ss.stowage_plan_id
            WHERE ss.bay >= 900
              AND ss.konteyner_no IS NOT NULL
        """))

        # Placeholder slot'lari sil
        bind.execute(sa.text("DELETE FROM stowage_slots WHERE bay >= 900"))


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "load_list" in set(insp.get_table_names()):
        for ix in (
            "ix_load_list_kaynak_baplie_id",
            "ix_load_list_tenant_id",
            "ix_load_list_konteyner_no",
            "ix_load_list_pod",
            "ix_load_list_durum",
            "ix_load_list_vessel_call_id",
        ):
            try: op.drop_index(ix, table_name="load_list")
            except Exception: pass
        op.drop_table("load_list")
