#!/bin/bash
# Quayt - PostgreSQL Backup Script
#
# Production'da cron ile her gece calisir:
#   0 3 * * * /opt/quayt/scripts/backup.sh >> /var/log/quayt-backup.log 2>&1
#
# Backup hedefleri:
#   1. Lokal: /opt/quayt/backups/ (son 7 gun)
#   2. Uzak (S3/B2): aylik retention, 1 yil
#
# Restore: ./restore.sh <backup-file>

set -euo pipefail

# === Config ===
BACKUP_DIR="${BACKUP_DIR:-/opt/quayt/backups}"
DB_CONTAINER="${DB_CONTAINER:-quayt_postgres}"
DB_NAME="${DB_NAME:-quayt}"
DB_USER="${DB_USER:-quayt_user}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"

# Uzak backup (opsiyonel) — env'de S3_BUCKET veya B2_BUCKET tanimliysa
S3_BUCKET="${S3_BUCKET:-}"
B2_BUCKET="${B2_BUCKET:-}"

# === Hazirlik ===
TIMESTAMP=$(date -u +"%Y%m%d_%H%M%S")
BACKUP_FILE="${BACKUP_DIR}/quayt_${TIMESTAMP}.sql.gz"

mkdir -p "${BACKUP_DIR}"

echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] Backup baslatiliyor: ${BACKUP_FILE}"

# === pg_dump (custom format + gzip) ===
docker exec "${DB_CONTAINER}" pg_dump \
    -U "${DB_USER}" \
    -d "${DB_NAME}" \
    --no-owner --no-acl \
    --format=plain \
    | gzip -9 > "${BACKUP_FILE}"

# Boyut kontrol — bos backup hata
SIZE=$(stat -c%s "${BACKUP_FILE}")
if [ "${SIZE}" -lt 1024 ]; then
    echo "ERROR: Backup cok kucuk (${SIZE} byte) — bir sorun olabilir"
    exit 1
fi

# Insan dostu boyut
SIZE_HUMAN=$(du -h "${BACKUP_FILE}" | cut -f1)
echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] Backup tamamlandi: ${SIZE_HUMAN}"

# === Eski backup'lari sil (lokal retention) ===
find "${BACKUP_DIR}" -name "quayt_*.sql.gz" -mtime +${RETENTION_DAYS} -delete
echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] ${RETENTION_DAYS} gun oncesi backup'lar temizlendi"

# === Uzak yukleme (opsiyonel) ===
if [ -n "${S3_BUCKET}" ]; then
    if command -v aws >/dev/null 2>&1; then
        aws s3 cp "${BACKUP_FILE}" "s3://${S3_BUCKET}/quayt/${TIMESTAMP}.sql.gz" \
            --storage-class STANDARD_IA
        echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] S3 upload: s3://${S3_BUCKET}/quayt/${TIMESTAMP}.sql.gz"
    else
        echo "WARN: S3_BUCKET set but 'aws' CLI yok"
    fi
fi

if [ -n "${B2_BUCKET}" ]; then
    if command -v rclone >/dev/null 2>&1; then
        rclone copy "${BACKUP_FILE}" "b2:${B2_BUCKET}/quayt/" --no-traverse
        echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] B2 upload: b2:${B2_BUCKET}/quayt/"
    fi
fi

# === Saglik ozeti ===
LOCAL_COUNT=$(find "${BACKUP_DIR}" -name "quayt_*.sql.gz" | wc -l)
echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] OK — toplam ${LOCAL_COUNT} lokal backup mevcut"
