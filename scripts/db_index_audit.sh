#!/bin/bash
# Quayt - DB Index Audit
#
# Calisirma:
#   ./scripts/db_index_audit.sh
#
# Cikti:
#   1. Hot query'ler (en cok cagrilan, en uzun suren)
#   2. Eksik index uyarilari (sequential scan)
#   3. Kullanilmayan index'ler (yer kaplayan, fayda etmeyen)
#   4. Tablo boyutlari + index boyutlari
#
# Production'da haftada bir calistir, log al.

set -euo pipefail

DB_CONTAINER="${DB_CONTAINER:-quayt_postgres}"
DB_NAME="${DB_NAME:-quayt}"
DB_USER="${DB_USER:-quayt_user}"

# Kontainer veya host modu — DB_HOST_MODE=1 ise direkt psql
if [ "${DB_HOST_MODE:-0}" = "1" ]; then
    PSQL="psql -U ${DB_USER} -d ${DB_NAME}"
else
    PSQL="docker exec -i ${DB_CONTAINER} psql -U ${DB_USER} -d ${DB_NAME}"
fi

echo "=========================================="
echo "Quayt — DB Index Audit"
echo "Tarih: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "DB: ${DB_NAME}"
echo "=========================================="

echo
echo "## 1. pg_stat_statements aktif mi?"
${PSQL} -c "SELECT * FROM pg_extension WHERE extname='pg_stat_statements';" || \
    echo "UYARI: pg_stat_statements yuklenmemis. shared_preload_libraries='pg_stat_statements' ekle + DB restart."

echo
echo "## 2. Top 20 hot query (mean_exec_time)"
${PSQL} -P pager=off <<'SQL'
SELECT
    LEFT(query, 100) AS query,
    calls,
    ROUND(mean_exec_time::numeric, 2) AS avg_ms,
    ROUND(total_exec_time::numeric, 2) AS total_ms,
    ROUND((100 * total_exec_time / NULLIF(SUM(total_exec_time) OVER (), 0))::numeric, 2) AS pct
FROM pg_stat_statements
WHERE query NOT ILIKE '%pg_stat_statements%'
  AND query NOT ILIKE 'SET%'
  AND query NOT ILIKE 'SHOW%'
ORDER BY mean_exec_time DESC
LIMIT 20;
SQL

echo
echo "## 3. Sequential scan (eksik index olabilir) — 1M+ row olan tablolar"
${PSQL} -P pager=off <<'SQL'
SELECT
    schemaname,
    relname,
    seq_scan,
    seq_tup_read,
    idx_scan,
    n_live_tup,
    ROUND(100.0 * seq_scan / NULLIF(seq_scan + idx_scan, 0), 1) AS seq_pct
FROM pg_stat_user_tables
WHERE n_live_tup > 1000
  AND seq_scan > 0
ORDER BY seq_tup_read DESC
LIMIT 20;
SQL

echo
echo "## 4. Kullanilmayan index'ler (idx_scan=0, yer kaplar)"
${PSQL} -P pager=off <<'SQL'
SELECT
    schemaname,
    relname AS table_name,
    indexrelname AS index_name,
    pg_size_pretty(pg_relation_size(indexrelid)) AS size,
    idx_scan
FROM pg_stat_user_indexes
WHERE idx_scan = 0
  AND indexrelname NOT LIKE '%_pkey'
  AND indexrelname NOT LIKE '%_key'
ORDER BY pg_relation_size(indexrelid) DESC
LIMIT 20;
SQL

echo
echo "## 5. En buyuk 20 tablo (bloat tespit icin)"
${PSQL} -P pager=off <<'SQL'
SELECT
    relname AS table_name,
    pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
    pg_size_pretty(pg_relation_size(relid)) AS table_size,
    pg_size_pretty(pg_total_relation_size(relid) - pg_relation_size(relid)) AS index_size,
    n_live_tup AS rows,
    n_dead_tup AS dead_rows,
    ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 1) AS dead_pct
FROM pg_stat_user_tables
ORDER BY pg_total_relation_size(relid) DESC
LIMIT 20;
SQL

echo
echo "## 6. Slow query patterns — vessel_calls, container_moves, calculations icin EXPLAIN"

declare -a HOT_QUERIES=(
    "SELECT * FROM vessel_calls WHERE durum IN ('alongside','working','anchored') ORDER BY eta DESC LIMIT 50"
    "SELECT COUNT(*) FROM container_moves WHERE vessel_call_id = 1 AND hareket = 'discharge'"
    "SELECT * FROM calculations WHERE customer_id = 1 AND durum = 'taslak' ORDER BY created_at DESC"
    "SELECT * FROM event_logs WHERE zaman >= NOW() - INTERVAL '24 hours' ORDER BY zaman DESC LIMIT 100"
    "SELECT * FROM containers WHERE konteyner_no LIKE 'TCLU%' AND durum = 'dolu'"
    "SELECT * FROM cfs_requests WHERE durum IN ('acik','onaylandi','operasyonda') ORDER BY talep_tarihi DESC"
    "SELECT * FROM service_requests WHERE odeme_durumu = 'beklemede' AND durum != 'iptal'"
    "SELECT * FROM work_orders WHERE durum IN ('acildi','atandi','basladi','duraklatildi','tamamlandi') LIMIT 100"
    "SELECT * FROM invoices WHERE musteri_id = 1 AND durum = 'kesinlesmis' ORDER BY tarih DESC"
    "SELECT c.*, ci.* FROM calculations c JOIN calculation_items ci ON ci.calculation_id = c.id WHERE c.vessel_call_id = 1"
)

for q in "${HOT_QUERIES[@]}"; do
    echo
    echo "----- Query: ${q:0:80}..."
    ${PSQL} -P pager=off -c "EXPLAIN (ANALYZE false, BUFFERS, FORMAT TEXT) ${q};" 2>/dev/null || \
        echo "(query basarisiz — tablo bos veya kolon ismi degismis olabilir)"
done

echo
echo "=========================================="
echo "Audit tamamlandi."
echo
echo "Aksiyonlar:"
echo "  1. seq_pct > 50% olan tablolarda eksik index ekle"
echo "  2. idx_scan=0 + size buyuk index'leri DROP et"
echo "  3. dead_pct > 20% olan tablolari VACUUM ANALYZE"
echo "  4. mean_exec_time > 100ms olan query'leri optimize et"
echo "=========================================="
