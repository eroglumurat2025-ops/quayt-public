#!/bin/bash
# Quayt — Apply Watcher (Faz 16)
#
# Host'ta her 30 saniyede bir cron tarafindan calistirilir.
# Backend container icinde APPLY_TRIGGER dosyasi yazinca, host'tan apply
# baslatir (container docker compose komutlari calistiramayacagi icin
# host'tan tetiklemek gerekiyor).
#
# Akis:
#   1. /var/lib/quayt/APPLY_TRIGGER var mi?
#   2. Var ise: dosyayi sil + apply-update.sh calistir
#   3. Yok ise: skip
#
# Cron:
#   */1 * * * * root /opt/quayt/scripts/apply-watcher.sh \
#       >> /var/log/quayt-apply-watcher.log 2>&1

set -uo pipefail

TRIGGER_FILE="${QUAYT_APPLY_TRIGGER_FILE:-/var/lib/quayt/APPLY_TRIGGER}"
APPLY_SCRIPT="${QUAYT_APPLY_SCRIPT:-/opt/quayt/scripts/apply-update.sh}"

if [ ! -f "${TRIGGER_FILE}" ]; then
    # Trigger yok, skip
    exit 0
fi

echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] APPLY_TRIGGER tespit edildi"

# Trigger metadata
if [ -s "${TRIGGER_FILE}" ]; then
    echo "Trigger detay: $(cat "${TRIGGER_FILE}")"
fi

# Trigger dosyasini hemen sil (race condition kontrol)
rm -f "${TRIGGER_FILE}"

if [ ! -x "${APPLY_SCRIPT}" ]; then
    echo "ERROR: Apply script yok veya executable degil: ${APPLY_SCRIPT}"
    # Status'u failed yap
    cat > "${QUAYT_APPLY_STATUS_FILE:-/var/lib/quayt/APPLY_STATUS.json}" <<EOF
{
    "status": "failed",
    "message": "Apply script bulunamadi veya executable degil",
    "timestamp": "$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
}
EOF
    exit 1
fi

echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] apply-update.sh tetikleniyor..."
bash "${APPLY_SCRIPT}"
EXIT_CODE=$?
echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] apply-update.sh exit code: ${EXIT_CODE}"

exit ${EXIT_CODE}
