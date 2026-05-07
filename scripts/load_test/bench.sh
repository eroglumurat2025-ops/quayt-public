#!/bin/bash
# Quayt — Yuk Testi Wrapper (Faz 15.1)
#
# k6 load testlerini hazir parametrelerle calistirir.
#
# Kullanim:
#   ./bench.sh smoke                          # 30sn quick check (5 VU)
#   ./bench.sh dashboard                      # 2 dk wallboard (50 VU)
#   ./bench.sh stress                         # 7 dk stress (10->500 VU)
#   ./bench.sh smoke https://staging.tos.quayt.io
#   ./bench.sh dashboard --user admin --pass admin

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCENARIO="${1:-smoke}"
shift || true

# Default values
BASE_URL="${BASE_URL:-http://localhost:8000}"
K6_USER="${K6_USER:-admin}"
K6_PASS="${K6_PASS:-admin}"

# Parse opsiyonel BASE_URL (1. parametre URL ise)
if [ "${1:-}" ] && [[ "${1:-}" == http* ]]; then
    BASE_URL="$1"
    shift
fi

# Diger opsiyonlar
while [ "${1:-}" ]; do
    case "$1" in
        --user) K6_USER="$2"; shift 2 ;;
        --pass) K6_PASS="$2"; shift 2 ;;
        *) echo "Bilinmeyen arg: $1"; exit 2 ;;
    esac
done

# k6 var mi?
if ! command -v k6 >/dev/null 2>&1; then
    echo "ERROR: k6 yuklenmemis. Kurulum:"
    echo "  Linux:   sudo apt install k6 (https://k6.io/docs/get-started/installation)"
    echo "  Mac:     brew install k6"
    echo "  Windows: choco install k6 (veya scoop)"
    echo "  Docker:  docker run -i --rm grafana/k6 run - < scripts/load_test/${SCENARIO}.js"
    exit 1
fi

# Senaryo dosyasi var mi?
SCENARIO_FILE="${SCRIPT_DIR}/${SCENARIO}.js"
if [ ! -f "${SCENARIO_FILE}" ]; then
    echo "ERROR: Senaryo bulunamadi: ${SCENARIO_FILE}"
    echo "Kullanilabilir senaryolar:"
    ls "${SCRIPT_DIR}"/*.js 2>/dev/null | sed 's|^|  |' || true
    exit 1
fi

echo "============================================================"
echo "Quayt Yuk Testi — ${SCENARIO}"
echo "  Hedef:    ${BASE_URL}"
echo "  Kullanici: ${K6_USER}"
echo "  Senaryo:  ${SCENARIO_FILE}"
echo "============================================================"

# Calistir
k6 run \
    -e BASE_URL="${BASE_URL}" \
    -e K6_USER="${K6_USER}" \
    -e K6_PASS="${K6_PASS}" \
    --summary-trend-stats="avg,min,med,p(95),p(99),max" \
    "${SCENARIO_FILE}"
