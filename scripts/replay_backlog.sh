#!/bin/bash
# Use the private cluster selected by local.sh. Do not start or migrate it here.
set -euo pipefail
source "$(dirname "$0")/local.sh"
ensure_no_pending_reset
take_service_lock
find_postgres
if ! "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
  echo "Start the already verified private database first, without the regular worker." >&2
  exit 1
fi
if [[ -f "$RUNTIME/worker.pid" ]] && owned_process "$(cat "$RUNTIME/worker.pid")" worker; then
  echo "Stop the normal worker and allow its request leases to settle before measuring a bounded replay." >&2
  exit 1
fi
cd "$ROOT/backend"
exec_cmd=(.venv/bin/python -m critical_app.backlog_replay "$@")
"${exec_cmd[@]}"
