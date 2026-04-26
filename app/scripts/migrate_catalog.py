"""
Quayt - Tarife Kataloğunu SQLite'tan PostgreSQL'e taşıma scripti.

TAŞINIR:
    - service_categories
    - services
    - service_rates

TAŞINMAZ:
    - customers, customer_tariffs (sıfırdan eklenecek)
    - calculations, calculation_items (test verileri, gerek yok)
    - manifests, bls, containers (yeni manifestolar yüklenecek)
    - vessels, service_change_logs

Kullanım:
    cd C:\\Projects\\quayt
    venv\\Scripts\\activate
    python scripts\\migrate_catalog.py

Güvenlik:
    - SQLite dosyasını DEĞİŞTİRMEZ (sadece okur).
    - PostgreSQL hedef tablolarını TEMİZLEYİP yeniden yazar.
    - Hata olursa PostgreSQL transaction rollback yapar (bütün hepsi geri alınır).
    - Onay sorusu sorar, "evet" yazmadan başlamaz.
"""

import sqlite3
import sys
from pathlib import Path

# Project root yoluna ekle ki app.config import edilebilsin
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import create_engine, text
from app.config import settings


SQLITE_PATH = PROJECT_ROOT / "quayt.db"

# Taşıma sırası ÖNEMLİ — foreign key'ler için bu sırayla:
TABLES_IN_ORDER = [
    "service_categories",
    "services",
    "service_rates",
]


def main():
    # 1. Ön kontroller
    print("=" * 60)
    print("Quayt Tarife Kataloğu Taşıma")
    print("=" * 60)

    if not SQLITE_PATH.exists():
        print(f"HATA: SQLite dosyası bulunamadı: {SQLITE_PATH}")
        sys.exit(1)

    if not settings.DATABASE_URL.startswith("postgresql"):
        print(f"HATA: DATABASE_URL PostgreSQL değil: {settings.DATABASE_URL}")
        print("       .env dosyasını kontrol et")
        sys.exit(1)

    print(f"Kaynak (SQLite): {SQLITE_PATH}")
    print(f"Hedef (Postgres): {settings.DATABASE_URL.split('@')[1]}")
    print()

    # 2. Bağlantılar
    sqlite_conn = sqlite3.connect(str(SQLITE_PATH))
    sqlite_conn.row_factory = sqlite3.Row
    pg_engine = create_engine(settings.DATABASE_URL)

    # 3. Önizleme — neyi taşıyacağız?
    print("Taşınacak veri:")
    counts = {}
    for tbl in TABLES_IN_ORDER:
        cnt = sqlite_conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        counts[tbl] = cnt
        print(f"  {tbl}: {cnt} satır")
    print()

    # PostgreSQL hedef durumu
    print("Hedef PostgreSQL şu anda:")
    with pg_engine.connect() as pg:
        for tbl in TABLES_IN_ORDER:
            cnt = pg.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar()
            print(f"  {tbl}: {cnt} satır {'(silinecek)' if cnt > 0 else ''}")
    print()

    # 4. Onay
    answer = input("Devam edelim mi? [evet/hayir]: ").strip().lower()
    if answer not in ("evet", "e", "yes", "y"):
        print("İptal edildi.")
        return

    # 5. Taşıma — tek transaction içinde
    print()
    print("Taşıma başlıyor...")

    with pg_engine.begin() as pg:  # transaction; hata olursa rollback
        # 5a. Önce hedef tabloları temizle (foreign key sırası: tersten sil)
        for tbl in reversed(TABLES_IN_ORDER):
            pg.execute(text(f"DELETE FROM {tbl}"))
            print(f"  [TEMIZ] {tbl}")

        # 5b. Tabloları sırasıyla doldur
        for tbl in TABLES_IN_ORDER:
            rows = sqlite_conn.execute(f"SELECT * FROM {tbl}").fetchall()
            if not rows:
                print(f"  [BOS]   {tbl} (atlandı)")
                continue

            # Sütun isimlerini ilk satırdan al
            col_names = list(rows[0].keys())
            cols_csv = ", ".join(col_names)
            placeholders = ", ".join(f":{c}" for c in col_names)
            # SQLAlchemy/SQLite tablo tipini sorgulayıp hangi sütunlar
            # PostgreSQL tarafında BOOLEAN ve JSON olduğunu öğreniyoruz —
            # bu sayede 0/1 -> True/False ve string-JSON -> dict dönüşümü
            # otomatik olur. Aksi halde psycopg2 "DatatypeMismatch" der.
            from sqlalchemy import inspect as sa_inspect
            insp = sa_inspect(pg_engine)
            pg_cols = {c["name"]: str(c["type"]).upper() for c in insp.get_columns(tbl)}
            bool_cols = {n for n, t in pg_cols.items() if "BOOL" in t}
            json_cols = {n for n, t in pg_cols.items() if "JSON" in t}

            insert_sql = text(f"INSERT INTO {tbl} ({cols_csv}) VALUES ({placeholders})")

            import json as _json
            for row in rows:
                d = dict(row)
                # Boolean: SQLite 0/1 -> Python True/False
                for bc in bool_cols:
                    if bc in d and d[bc] is not None:
                        d[bc] = bool(d[bc])
                # JSON: SQLite genelde string saklar; psycopg2 dict'i JSON'a
                # otomatik çevirmediği için biz JSON string olarak veriyoruz.
                # PostgreSQL "json" kolonu string accept eder.
                for jc in json_cols:
                    val = d.get(jc)
                    if val is None:
                        continue
                    if isinstance(val, (dict, list)):
                        d[jc] = _json.dumps(val)
                    elif isinstance(val, str):
                        # SQLite'tan string olarak geldi, doğru JSON mu kontrol et
                        try:
                            _json.loads(val)
                            # geçerli JSON string, dokunma
                        except (ValueError, TypeError):
                            pass
                pg.execute(insert_sql, d)

            print(f"  [OK]    {tbl}: {len(rows)} satır taşındı")

        # 5c. PostgreSQL sequence'lerini güncelle (id auto-increment için)
        # SQLite'ta zaten ID'ler dolu olduğundan PostgreSQL bilemez "next ID nedir"
        # Bu yüzden her tablo için sequence'i max(id)+1 yapmamız gerekiyor.
        for tbl in TABLES_IN_ORDER:
            seq_name = f"{tbl}_id_seq"
            try:
                pg.execute(text(
                    f"SELECT setval('{seq_name}', COALESCE((SELECT MAX(id) FROM {tbl}), 1))"
                ))
                print(f"  [SEQ]   {tbl}: id_seq güncellendi")
            except Exception as e:
                print(f"  [WARN]  {tbl}: sequence güncellenemedi: {e}")

    print()
    print("Taşıma TAMAM.")

    # 6. Doğrulama
    print()
    print("Sonuç:")
    with pg_engine.connect() as pg:
        for tbl in TABLES_IN_ORDER:
            cnt = pg.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar()
            expected = counts[tbl]
            status = "OK" if cnt == expected else "FARK!"
            print(f"  {tbl}: {cnt}/{expected}  [{status}]")

    sqlite_conn.close()
    print()
    print("Bitti. Quayt'ı PostgreSQL ile çalıştırabilirsiniz.")


if __name__ == "__main__":
    main()
