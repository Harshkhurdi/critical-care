#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/scripts/local.sh"
take_service_lock
for service in web backend worker; do
  pid_file="$RUNTIME/$service.pid"
  if [[ ! -f "$pid_file" ]]; then
    continue
  fi
  pid="$(cat "$pid_file")"
  if owned_process "$pid" "$service"; then
    kill -TERM "$pid"
    for ((attempt=0; attempt<100; attempt++)); do
      owned_process "$pid" "$service" || break
      sleep 0.25
    done
    if owned_process "$pid" "$service"; then
      echo "$service is still shutting down. Run stop.command again once it exits." >&2
      exit 1
    fi
  fi
  rm -f "$pid_file"
done
if [[ -f "$PGDATA/PG_VERSION" ]]; then
  find_postgres
  if "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
    "$PG_BIN/pg_ctl" -D "$PGDATA" -m fast -w stop
  fi
fi
echo "CriticalCare services stopped."
