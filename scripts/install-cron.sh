#!/bin/bash
# Quayt — Cron Setup (Faz 15.4)
#
# Production'da idempotent calisir, cron job'larini kurar:
#   - Daily backup (03:00 UTC)
#   - Weekly restore drill (Pazar 04:00 UTC)
#   - Log rotation
#
# Manuel: ssh root@... && /opt/quayt/scripts/install-cron.sh
# Otomatik: deploy step'inden cagrilir (CI -> SSH after git pull)
#
# Idempotent — kaç kez calistirilirsa calistirilsin sonuc ayni.

set -euo pipefail

CRON_SRC="/opt/quayt/scripts/cron-quayt"
CRON_DST="/etc/cron.d/quayt"
SCRIPTS_DIR="/opt/quayt/scripts"

log() { echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] $*"; }

# === 1. Script'lere executable izin ===
chmod +x "${SCRIPTS_DIR}/backup.sh"
chmod +x "${SCRIPTS_DIR}/restore.sh"
chmod +x "${SCRIPTS_DIR}/restore_test.sh"
chmod +x "${SCRIPTS_DIR}/apply-watcher.sh" 2>/dev/null || true
chmod +x "${SCRIPTS_DIR}/apply-update.sh" 2>/dev/null || true
chmod +x "${SCRIPTS_DIR}/stage-update.sh" 2>/dev/null || true
log "Script'ler executable olarak isaretlendi"

# === 2. Cron config'i yerlestir ===
if [ ! -f "${CRON_SRC}" ]; then
    log "ERROR: ${CRON_SRC} bulunamadi (git pull yapildi mi?)"
    exit 1
fi

# Mevcut ile fark var mi?
if [ -f "${CRON_DST}" ] && cmp -s "${CRON_SRC}" "${CRON_DST}"; then
    log "Cron config guncel (${CRON_DST})"
else
    cp "${CRON_SRC}" "${CRON_DST}"
    chmod 0644 "${CRON_DST}"
    chown root:root "${CRON_DST}"
    log "Cron config guncellendi: ${CRON_DST}"
fi

# === 3. Cron servisi calisiyor mu? ===
if systemctl is-active --quiet cron 2>/dev/null; then
    log "cron servisi aktif"
elif systemctl is-active --quiet crond 2>/dev/null; then
    log "crond servisi aktif"
else
    log "WARN: cron/crond servisi calismiyor — baslatiliyor"
    systemctl start cron 2>/dev/null || systemctl start crond 2>/dev/null || true
fi

# === 4. Log dosyalari + dizini ===
mkdir -p /var/log
touch /var/log/quayt-backup.log
touch /var/log/quayt-restore-test.log
chmod 0644 /var/log/quayt-*.log

# === 5. Backup dizini hazirligi ===
mkdir -p /opt/quayt/backups
chmod 0750 /opt/quayt/backups

# === 6. Faz 16 — State dizini (UPDATE_PENDING + APPLY_STATUS + MAINTENANCE) ===
# Host ile container ortak yer (docker-compose.yml bind mount).
mkdir -p /var/lib/quayt
chmod 0755 /var/lib/quayt

log "OK — Cron setup tamamlandi"
log "Aktif kurallar:"
grep -v "^#" "${CRON_DST}" | grep -v "^$" | sed 's/^/  /'
