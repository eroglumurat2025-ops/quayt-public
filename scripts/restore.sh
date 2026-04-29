#!/bin/bash
# Quayt - PostgreSQL Restore Script
#
# Kullanim:
#   ./restore.sh /opt/quayt/backups/quayt_20260429_030000.sql.gz
#
# DIKKAT: Bu mevcut DB'yi siler ve backup'tan geri yukler.
# Production'da kullanmadan once:
#   1. Backup'in dogru oldugunu dogrula
#   2. App'i durdur (docker compose stop app)
#   3. Restore et
#   4. App'i baslat (docker compose start app)

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Kullanim: $0 <backup-file.sql.gz>"
    echo
    echo "Mevcut backuplar:"
    ls -lh /opt/quayt/backups/quayt_*.sql.gz 2>/dev/null || echo "  (yok)"
    exit 1
fi

BACKUP_FILE="$1"
DB_CONTAINER="${DB_CONTAINER:-quayt_postgres}"
DB_NAME="${DB_NAME:-quayt}"
DB_USER="${DB_USER:-quayt_user}"

if [ ! -f "${BACKUP_FILE}" ]; then
    echo "ERROR: Backup dosyasi bulunamadi: ${BACKUP_FILE}"
    exit 1
fi

echo "============================================"
echo "DIKKAT: Bu islem mevcut DB'yi SILECEK"
echo "  Backup: ${BACKUP_FILE}"
echo "  DB:     ${DB_NAME}"
echo "============================================"
read -p "Devam etmek icin 'YES' yazin: " confirm
if [ "${confirm}" != "YES" ]; then
    echo "Iptal edildi"
    exit 1
fi

# App'i durdur (eger calisiyorsa)
echo "App durduruluyor..."
docker compose -f /opt/quayt/docker-compose.yml stop app || true

# DB'yi temizle ve yeniden olustur
echo "DB temizleniyor..."
docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d postgres -c "DROP DATABASE IF EXISTS ${DB_NAME};"
docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d postgres -c "CREATE DATABASE ${DB_NAME};"

# Backup'i restore et
echo "Restore baslatiliyor..."
gunzip -c "${BACKUP_FILE}" | docker exec -i "${DB_CONTAINER}" psql -U "${DB_USER}" -d "${DB_NAME}"

# App'i baslat
echo "App baslatiliyor..."
docker compose -f /opt/quayt/docker-compose.yml start app
sleep 5

# Health check
if curl -sf http://localhost:8000/health > /dev/null; then
    echo "OK — Restore tamamlandi, app saglikli"
else
    echo "WARN — App saglik kontrol basarisiz, log'lara bak"
    docker compose -f /opt/quayt/docker-compose.yml logs app --tail=30
fi
