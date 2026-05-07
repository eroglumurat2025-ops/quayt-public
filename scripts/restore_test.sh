#!/bin/bash
# Quayt - Restore Drill (Faz 15.4)
#
# Backup gercekten geri yuklenebilir mi? Soruyu cevaplar:
# en son backup'i gecici DB'ye restore eder, tablo sayisini dogrular,
# sonra gecici DB'yi siler.
#
# Production DB'ye DOKUNMAZ — read-only test.
#
# Cron: haftada bir kez Pazar 04:00 UTC
#   0 4 * * 0 root /opt/quayt/scripts/restore_test.sh \
#       >> /var/log/quayt-restore-test.log 2>&1
#
# Exit codes:
#   0 = OK
#   1 = backup yok / bulunamadi
#   2 = restore basarisiz
#   3 = restore sonrasi tablo sayisi sanity fail

set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/opt/quayt/backups}"
DB_CONTAINER="${DB_CONTAINER:-quayt_postgres}"
DB_USER="${DB_USER:-quayt_user}"
TEST_DB="quayt_restore_test"
MIN_TABLE_COUNT=30

log() {
    echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] $*"
}

cleanup() {
    log "Cleanup: gecici DB siliniyor (${TEST_DB})"
    docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d postgres \
        -c "DROP DATABASE IF EXISTS ${TEST_DB};" 2>/dev/null || true
}
trap cleanup EXIT

# === En son backup'i bul ===
LATEST=$(ls -t "${BACKUP_DIR}"/quayt_*.sql.gz 2>/dev/null | head -1 || true)
if [ -z "${LATEST}" ]; then
    log "ERROR: ${BACKUP_DIR} altinda hic backup bulunamadi"
    exit 1
fi
log "Test edilecek backup: ${LATEST}"

# === Gecici DB olustur ===
log "Gecici DB olusturuluyor: ${TEST_DB}"
docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d postgres \
    -c "DROP DATABASE IF EXISTS ${TEST_DB};"
docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d postgres \
    -c "CREATE DATABASE ${TEST_DB};"

# === Restore et ===
log "Restore baslatiliyor..."
START=$(date +%s)
if ! gunzip -c "${LATEST}" | docker exec -i "${DB_CONTAINER}" \
        psql -U "${DB_USER}" -d "${TEST_DB}" -q -v ON_ERROR_STOP=1 > /dev/null 2>&1; then
    log "ERROR: Restore basarisiz oldu"
    exit 2
fi
DURATION=$(( $(date +%s) - START ))
log "Restore ${DURATION} saniyede tamamlandi"

# === Sanity check: tablo sayisi ===
TABLE_COUNT=$(docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d "${TEST_DB}" \
    -tAc "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public';")
TABLE_COUNT=$(echo "${TABLE_COUNT}" | tr -d '[:space:]')

if [ "${TABLE_COUNT}" -lt "${MIN_TABLE_COUNT}" ]; then
    log "ERROR: Sadece ${TABLE_COUNT} tablo restore edildi (beklenen: ${MIN_TABLE_COUNT}+)"
    exit 3
fi

log "Tablo sayisi: ${TABLE_COUNT}"

# === Bonus: kritik tablolarda kayit sayisi ===
for TBL in users tenants vessel_calls containers; do
    COUNT=$(docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d "${TEST_DB}" \
        -tAc "SELECT COUNT(*) FROM ${TBL};" 2>/dev/null | tr -d '[:space:]' || echo "?")
    log "  ${TBL}: ${COUNT} kayit"
done

# === Status file ===
STATUS_FILE="${BACKUP_DIR}/.last_restore_test"
echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") ${LATEST} OK ${TABLE_COUNT}tbl ${DURATION}s" > "${STATUS_FILE}"

log "OK — Restore drill basarili"
