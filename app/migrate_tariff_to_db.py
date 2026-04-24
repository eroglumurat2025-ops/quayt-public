"""
One-time migration: Python tariff files -> SQLite database.
Run this ONCE to populate tariff_rates table from rates_2024.py and rates_2025.py.
"""

import sys
from datetime import date

from app.database import SessionLocal, init_db
from app.models import TariffYear, TariffRate
from app.tariff.yearly import rates_2024, rates_2025


def _to_json(value):
    """Convert a value to JSON-serializable format."""
    if isinstance(value, (int, float, str, bool)):
        return {"value": value}
    if isinstance(value, dict):
        return dict(value)
    return {"value": str(value)}


def migrate_year(db, yil: int, module):
    """Migrate one year's worth of tariff data from module to DB."""
    print(f"\n{'='*60}")
    print(f"MIGRATING YEAR {yil}")
    print(f"{'='*60}")

    # Upsert TariffYear metadata
    existing = db.query(TariffYear).filter(TariffYear.yil == yil).first()
    if existing:
        print(f"  [SKIP] TariffYear {yil} already exists")
        ty = existing
    else:
        tanim = getattr(module, "TANIM", {})
        ty = TariffYear(
            yil=yil,
            genelge=tanim.get("genelge"),
            baslangic=tanim.get("baslangic") if isinstance(tanim.get("baslangic"), date) else None,
            bitis=tanim.get("bitis") if isinstance(tanim.get("bitis"), date) else None,
            liman=tanim.get("liman"),
            aktif=1,
        )
        db.add(ty)
        db.flush()
        print(f"  [+] Created TariffYear {yil}")

    # Categories to migrate
    categories = [
        "KONTEYNER_YB", "ACENTE_CEKICI", "KONTEYNER_ARDIYE",
        "KONTEYNER_ARDIYE_MUAFIYET", "GK_ARDIYE", "GK_ARDIYE_MUAFIYET",
        "DK_ARDIYE", "DK_ARDIYE_MUAFIYET", "PK_ARDIYE",
        "TERMINAL", "BARINMA", "PALAMAR", "GEMI",
        "ATIK", "KONT_ATIK", "SHIFTING", "ELLECLEME",
    ]

    # Scalars (single values)
    scalars = [
        ("GK_YB_ESAS", "Genel Kargo Yuk/Bos Esas"),
        ("GK_KABO", "Genel Kargo Kabotaj"),
        ("DK_YB_ESAS", "Dokme Kargo Yuk/Bos Esas"),
        ("DK_KABO", "Dokme Kargo Kabotaj"),
        ("PK_YB_ESAS", "Proje Kargo Yuk/Bos Esas"),
        ("REEFER_ELEKTRIK", "Reefer Elektrik Baglanti"),
        ("OOG_EK_ORAN", "OOG Ek Orani (%)"),
        ("ISPS_YOLCU", "ISPS Yolcu"),
        ("YOLCU_GIRIS", "Yolcu Giris"),
        ("YOLCU_CIKIS", "Yolcu Cikis"),
    ]

    total_added = 0
    total_skipped = 0

    # --- Dict categories ---
    for cat_name in categories:
        cat_data = getattr(module, cat_name, None)
        if not isinstance(cat_data, dict):
            continue

        for sira, (kod, val) in enumerate(cat_data.items()):
            existing_rate = db.query(TariffRate).filter(
                TariffRate.yil == yil,
                TariffRate.kategori == cat_name,
                TariffRate.kod == kod,
            ).first()

            if existing_rate:
                total_skipped += 1
                continue

            rate = TariffRate(
                yil=yil,
                kategori=cat_name,
                kod=kod,
                ad=str(kod),
                deger=_to_json(val),
                sira=sira,
            )
            db.add(rate)
            total_added += 1

        print(f"  [{cat_name}] migrated")

    # --- Scalar values ---
    for kod, ad in scalars:
        val = getattr(module, kod, None)
        if val is None:
            continue

        existing_rate = db.query(TariffRate).filter(
            TariffRate.yil == yil,
            TariffRate.kategori == "SCALAR",
            TariffRate.kod == kod,
        ).first()

        if existing_rate:
            total_skipped += 1
            continue

        rate = TariffRate(
            yil=yil,
            kategori="SCALAR",
            kod=kod,
            ad=ad,
            deger={"value": val},
            sira=0,
        )
        db.add(rate)
        total_added += 1

    db.commit()
    print(f"\n  SUMMARY: {total_added} added, {total_skipped} skipped (already existed)")


def main():
    print("Initializing database...")
    init_db()

    db = SessionLocal()
    try:
        migrate_year(db, 2024, rates_2024)
        migrate_year(db, 2025, rates_2025)

        total = db.query(TariffRate).count()
        print(f"\n{'='*60}")
        print(f"DONE! Total tariff_rates in DB: {total}")
        print(f"{'='*60}")
    except Exception as e:
        db.rollback()
        print(f"\nERROR: {e}")
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()