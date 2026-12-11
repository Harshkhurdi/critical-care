#!/bin/bash
set -euo pipefail
# Finder may start the script with a minimal PATH.
export PATH="$HOME/.local/bin:$HOME/.npm-global/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
source "$(dirname "$0")/scripts/local.sh"
ensure_no_pending_reset
if [[ ! -x "$ROOT/backend/.venv/bin/uvicorn" || ! -f "$ROOT/web/node_modules/next/dist/bin/next" ]]; then
  "$ROOT/setup_mac.sh"
fi
take_service_lock
ensure_no_pending_reset
if [[ ! -s "$ROOT/web/$WEB_BUILD_DIR/BUILD_ID" ]]; then
  (cd "$ROOT/web" && npm run build)
fi
echo "Starting the local web and API so readiness can be displayed"
start_service web "$CRITICALCARE_WEB_PORT" node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port "$CRITICALCARE_WEB_PORT"
start_service backend "$CRITICALCARE_API_PORT" .venv/bin/uvicorn critical_app.main:app --host 127.0.0.1 --port "$CRITICALCARE_API_PORT"
wait_for_http "$WEB_URL/"
if [[ "${1:-}" != --no-open ]]; then
  open "$WEB_URL"
fi
wait_for_http "$API_URL/health"
find_postgres
echo "Checking PostgreSQL and application migrations"
start_database
migrate_database
echo "Starting the background scan worker"
start_service worker "" .venv/bin/python -m critical_app.scans_worker
wait_for_http "$WEB_URL/backend/overview"
wait_for_http "$WEB_URL/backend/scans/latest"
echo "CriticalCare is running at $WEB_URL"
