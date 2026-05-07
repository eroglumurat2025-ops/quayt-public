#!/bin/bash
# Quayt — Apply Update (Faz 16)
#
# Admin onayi sonrasi backend tetikler. Bekleyen guncellemeyi uygular:
#   1. Maintenance modu acilir (kullanicilar bakim sayfasini gorur)
#   2. git checkout (yeni commit)
#   3. docker compose up -d --build (yeni image build + restart)
#   4. alembic upgrade head (migration varsa)
#   5. health check
#   6. Maintenance kapanir
#   7. UPDATE_PENDING.json silinir, APPLY_STATUS success'e doner
#
# Hata durumunda:
#   - Status "failed" yazilir
#   - Maintenance acik kalir (admin'in kontrol etmesi icin)
#   - Admin manuel: rollback veya retry yapabilir
#
# Kullanim:
#   /opt/quayt/scripts/apply-update.sh
#
# Background calisir, ekrandan log dosyasi:
#   /var/log/quayt-apply.log

set -uo pipefail
# NOT: -e degil — manuel hata yakalamak icin

REPO_DIR="${QUAYT_REPO_DIR:-/opt/quayt}"
PENDING_FILE="${QUAYT_PENDING_UPDATE_FILE:-/var/lib/quayt/UPDATE_PENDING.json}"
STATUS_FILE="${QUAYT_APPLY_STATUS_FILE:-/var/lib/quayt/APPLY_STATUS.json}"
MAINTENANCE_FILE="${QUAYT_MAINTENANCE_FILE:-/var/lib/quayt/MAINTENANCE}"
LOG_FILE="${QUAYT_APPLY_LOG:-/var/log/quayt-apply.log}"

# Tum cikti log'a
exec >> "${LOG_FILE}" 2>&1

log() { echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] $*"; }

write_status() {
    local status="$1"
    local message="${2:-}"
    mkdir -p "$(dirname "${STATUS_FILE}")"
    cat > "${STATUS_FILE}" <<EOF
{
    "status": "${status}",
    "message": $(printf '%s' "${message}" | python3 -c 'import sys,json;print(json.dumps(sys.stdin.read().strip()))'),
    "timestamp": "$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
}
EOF
}

write_maintenance() {
    local reason="${1:-Sistem guncellemesi yapiliyor}"
    local eta="${2:-30}"
    mkdir -p "$(dirname "${MAINTENANCE_FILE}")"
    cat > "${MAINTENANCE_FILE}" <<EOF
{
    "start": "$(date -u +"%Y-%m-%dT%H:%M:%SZ")",
    "reason": "${reason}",
    "eta_seconds": ${eta},
    "triggered_by": "apply-update"
}
EOF
}

# === Pending kontrol ===
if [ ! -f "${PENDING_FILE}" ]; then
    log "ERROR: Bekleyen guncelleme yok"
    write_status "failed" "Bekleyen guncelleme dosyasi bulunamadi"
    exit 1
fi

TARGET_SHA=$(python3 -c "import json; print(json.load(open('${PENDING_FILE}'))['commit_sha'])")
HAS_MIGRATION=$(python3 -c "import json; print(json.load(open('${PENDING_FILE}'))['has_migration'])")
HAS_REQS=$(python3 -c "import json; print(json.load(open('${PENDING_FILE}'))['has_requirements_change'])")

log "============================================"
log "Apply Update — ${TARGET_SHA:0:8}"
log "  has_migration: ${HAS_MIGRATION}"
log "  has_reqs:      ${HAS_REQS}"
log "============================================"

# Tahmini sure: base 15s + (migration ise +10s) + (reqs ise +20s)
ETA=15
if [ "${HAS_MIGRATION}" = "True" ] || [ "${HAS_MIGRATION}" = "true" ]; then ETA=$((ETA + 10)); fi
if [ "${HAS_REQS}" = "True" ] || [ "${HAS_REQS}" = "true" ]; then ETA=$((ETA + 20)); fi

# === 1. Maintenance ac ===
log "Maintenance modu aciliyor (eta=${ETA}s)..."
write_maintenance "Yeni surum yukleniyor (${TARGET_SHA:0:8})" "${ETA}"
write_status "applying" "Maintenance acildi, deploy basliyor"

# === 2. Git checkout ===
cd "${REPO_DIR}"
log "git fetch + checkout ${TARGET_SHA:0:8}..."
if ! git fetch origin && git checkout "${TARGET_SHA}"; then
    log "ERROR: git checkout basarisiz"
    write_status "failed" "git checkout basarisiz — manuel mudahale gerekli"
    # Maintenance acik birakiliyor — admin gerekirse manuel kapatabilir
    exit 2
fi

# === 3. Docker compose build + up ===
log "docker compose build + up -d..."
if ! docker compose build app 2>&1 | tail -20; then
    log "ERROR: docker build basarisiz"
    write_status "failed" "Docker build basarisiz"
    exit 3
fi

if ! docker compose up -d app 2>&1 | tail -10; then
    log "ERROR: docker compose up basarisiz"
    write_status "failed" "Docker up basarisiz"
    exit 4
fi

# Container saglikli olana kadar bekle
log "App container hazirligini bekliyoruz..."
for i in {1..30}; do
    if docker compose exec -T app python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)" 2>/dev/null; then
        log "App ayakta (${i} saniye sonra)"
        break
    fi
    if [ "${i}" -eq 30 ]; then
        log "ERROR: App 30 saniyede ayaga kalkmadi"
        write_status "failed" "App health check zaman asimi"
        exit 5
    fi
    sleep 1
done

# === 4. Alembic migration (varsa) ===
if [ "${HAS_MIGRATION}" = "True" ] || [ "${HAS_MIGRATION}" = "true" ]; then
    log "alembic upgrade head..."
    write_status "migrating" "Migration uygulaniyor"
    if ! docker compose exec -T app python -m app.cli alembic_upgrade 2>&1 | tail -20; then
        log "ERROR: alembic upgrade basarisiz"
        write_status "failed" "Migration basarisiz — manuel rollback gerekebilir"
        exit 6
    fi
    log "Migration tamamlandi"
fi

# === 5. Caddy reload (yeni container IP icin) ===
log "Caddy reload..."
docker compose restart caddy 2>/dev/null || log "WARN: Caddy yok ya da restart gerekmedi"
sleep 2

# === 6. Smoke test ===
log "Smoke test..."
if ! docker compose exec -T app python -c "import urllib.request, sys; r=urllib.request.urlopen('http://localhost:8000/health', timeout=5); sys.exit(0 if r.status==200 else 1)" 2>&1; then
    log "ERROR: Smoke test basarisiz"
    write_status "failed" "Smoke test basarisiz"
    exit 7
fi

# === 7. Cron auto-install (yeni script'ler varsa) ===
if [ -x "${REPO_DIR}/scripts/install-cron.sh" ]; then
    log "install-cron.sh idempotent calistiriliyor..."
    bash "${REPO_DIR}/scripts/install-cron.sh" 2>&1 | tail -5 || log "WARN: install-cron failed (non-critical)"
fi

# === 8. Maintenance kapa + pending temizle ===
log "Maintenance kapatiliyor..."
rm -f "${MAINTENANCE_FILE}"
rm -f "${PENDING_FILE}"

write_status "success" "Guncelleme basarili — ${TARGET_SHA:0:8} aktif"
log "============================================"
log "DEPLOY OK — ${TARGET_SHA:0:8} canlida"
log "============================================"

exit 0
