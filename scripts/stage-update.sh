#!/bin/bash
# Quayt — Stage Update (Faz 16)
#
# CI tarafindan SSH ile production'a baglanip cagirilir. Yeni surumu hazirlar
# AMA UYGULAMAZ. Admin UI'dan onaylanmasi beklenir.
#
# Akis:
#   1. git fetch (yeni commit'leri al, ama branch'i degistirme)
#   2. Yeni commit info'yu UPDATE_PENDING.json'a yaz
#   3. (Opsiyonel) docker build -t quayt:next .
#   4. Migration kontrol — yeni migration var mi?
#
# Kullanim (production'da):
#   /opt/quayt/scripts/stage-update.sh
#
# Manuel test:
#   QUAYT_REPO_DIR=. ./scripts/stage-update.sh

set -euo pipefail

REPO_DIR="${QUAYT_REPO_DIR:-/opt/quayt}"
PENDING_FILE="${QUAYT_PENDING_UPDATE_FILE:-/var/lib/quayt/UPDATE_PENDING.json}"
TARGET_BRANCH="${QUAYT_BRANCH:-main}"

log() { echo "[$(date -u +"%Y-%m-%dT%H:%M:%SZ")] $*"; }

# === 1. Repo fetch ===
cd "${REPO_DIR}"
log "git fetch origin ${TARGET_BRANCH}..."
git fetch origin "${TARGET_BRANCH}"

# === 2. Mevcut vs hedef commit ===
CURRENT_SHA=$(git rev-parse HEAD)
TARGET_SHA=$(git rev-parse "origin/${TARGET_BRANCH}")

if [ "${CURRENT_SHA}" = "${TARGET_SHA}" ]; then
    log "Yeni commit yok — pending file silindi (varsa)"
    rm -f "${PENDING_FILE}"
    exit 0
fi

log "Mevcut: ${CURRENT_SHA:0:8}  Hedef: ${TARGET_SHA:0:8}"

# === 3. Commit metadata ===
COMMIT_MSG=$(git log -1 --pretty=%B "${TARGET_SHA}" | head -1)
COMMIT_AUTHOR=$(git log -1 --pretty=%an "${TARGET_SHA}")
COMMIT_DATE=$(git log -1 --pretty=%cI "${TARGET_SHA}")
COMMITS_AHEAD=$(git rev-list --count "${CURRENT_SHA}..${TARGET_SHA}")
FILES_CHANGED=$(git diff --name-only "${CURRENT_SHA}..${TARGET_SHA}" | wc -l)
HAS_MIGRATION="false"
if git diff --name-only "${CURRENT_SHA}..${TARGET_SHA}" | grep -q "^alembic/versions/"; then
    HAS_MIGRATION="true"
fi
HAS_REQUIREMENTS="false"
if git diff --name-only "${CURRENT_SHA}..${TARGET_SHA}" | grep -q "^requirements.txt"; then
    HAS_REQUIREMENTS="true"
fi

# === 4. UPDATE_PENDING.json yaz ===
mkdir -p "$(dirname "${PENDING_FILE}")"
cat > "${PENDING_FILE}" <<EOF
{
    "current_sha": "${CURRENT_SHA}",
    "commit_sha": "${TARGET_SHA}",
    "commit_message": $(printf '%s' "${COMMIT_MSG}" | python3 -c 'import sys,json;print(json.dumps(sys.stdin.read().strip()))'),
    "commit_author": $(printf '%s' "${COMMIT_AUTHOR}" | python3 -c 'import sys,json;print(json.dumps(sys.stdin.read().strip()))'),
    "commit_date": "${COMMIT_DATE}",
    "commits_ahead": ${COMMITS_AHEAD},
    "files_changed": ${FILES_CHANGED},
    "has_migration": ${HAS_MIGRATION},
    "has_requirements_change": ${HAS_REQUIREMENTS},
    "staged_at": "$(date -u +"%Y-%m-%dT%H:%M:%SZ")",
    "branch": "${TARGET_BRANCH}"
}
EOF

log "UPDATE_PENDING.json yazildi: ${PENDING_FILE}"
log "Bekleyen guncelleme:"
log "  Commit:    ${TARGET_SHA:0:8} - ${COMMIT_MSG}"
log "  Author:    ${COMMIT_AUTHOR}"
log "  Commits:   ${COMMITS_AHEAD} ahead"
log "  Files:     ${FILES_CHANGED} changed"
log "  Migration: ${HAS_MIGRATION}"
log "  Reqs:      ${HAS_REQUIREMENTS}"
log "  -> Admin UI'da bildirim gorunecek. Onayla -> apply-update.sh tetikler"

exit 0
