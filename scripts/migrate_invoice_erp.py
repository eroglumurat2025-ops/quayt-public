"""
Migration: Faz 2A.3 - Invoice tablosuna ERP entegrasyon alanlari ekle.

Ekler:
- erp_durum (VARCHAR 20, default 'beklemede')
- erp_fatura_no (VARCHAR 100)
- erp_gonderim_tarihi (TIMESTAMP)
- erp_referans (VARCHAR 100)
- erp_yanit (TEXT)
- ix_invoices_erp_durum (index)

Calistirma:
    python -m scripts.migrate_invoice_erp

Idempotent (IF NOT EXISTS), yeniden calistirilabilir.
"""

from app.database import engine
from sqlalchemy import text


STATEMENTS = [
    "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_durum VARCHAR(20) NOT NULL DEFAULT 'beklemede'",
    "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_fatura_no VARCHAR(100)",
    "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_gonderim_tarihi TIMESTAMP WITHOUT TIME ZONE",
    "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_referans VARCHAR(100)",
    "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS erp_yanit TEXT",
    "CREATE INDEX IF NOT EXISTS ix_invoices_erp_durum ON invoices (erp_durum)",
]


def run():
    with engine.begin() as conn:
        for s in STATEMENTS:
            print(f"-> {s}")
            conn.execute(text(s))
    print("Migration tamamlandi.")


if __name__ == "__main__":
    run()
