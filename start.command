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
web_dir="$ROOT/web"
web_build="$web_dir/$WEB_BUILD_DIR"
build_id="$web_build/BUILD_ID"
if [[ -L "$web_dir" || -L "$web_build" || -L "$build_id" ]] ||
   [[ "$WEB_BUILD_DIR" == .next-ports/* && -L "$web_dir/.next-ports" ]]; then
  echo "The local web build must be stored directly in this workspace." >&2
  exit 1
fi
rebuild=false
if [[ ! -s "$build_id" ]]; then
  rebuild=true
else
  for input in app public next.config.ts package.json package-lock.json proxy.ts tsconfig.json; do
    [[ -e "$web_dir/$input" ]] || continue
    newer="$(find "$web_dir/$input" -type f -newer "$build_id" -print -quit)"
    if [[ -n "$newer" ]]; then
      rebuild=true
      break
    fi
  done
fi
if "$rebuild"; then
  web_pid_file="$RUNTIME/web.pid"
  if [[ -f "$web_pid_file" ]] && owned_process "$(cat "$web_pid_file")" web; then
    web_pid="$(cat "$web_pid_file")"
    kill -TERM "$web_pid"
    for ((attempt=0; attempt<100; attempt++)); do
      owned_process "$web_pid" web || break
      sleep 0.25
    done
    if owned_process "$web_pid" web; then
      echo "The local web service is still shutting down. Try startup again once it exits." >&2
      exit 1
    fi
  fi
  # local.sh derives this directory from two validated loopback ports.
  rm -rf -- "$web_build"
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
wait_for_http "$WEB_URL/backend/overview/summary"
wait_for_http "$WEB_URL/backend/scans/latest"
echo "CriticalCare is running at $WEB_URL"
