#!/bin/bash
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
source "$(dirname "$0")/scripts/local.sh"
if [[ "$#" -gt 1 || ("$#" == 1 && "$1" != --cancel) ]]; then
  echo "Usage: ./reset_collected.command [--cancel]" >&2
  exit 2
fi
take_service_lock
find_postgres
cd "$ROOT/backend"
if [[ "${1:-}" == --cancel ]]; then
  .venv/bin/python -m critical_app.reset_data cancel
  exit
fi
start_database
.venv/bin/python -m critical_app.reset_data prepare
for service in web backend worker; do
  pid_file="$RUNTIME/$service.pid"
  [[ -f "$pid_file" ]] || continue
  pid="$(cat "$pid_file")"
  if owned_process "$pid" "$service"; then
    kill -TERM "$pid"
    for ((attempt=0; attempt<180; attempt++)); do
      owned_process "$pid" "$service" || break
      sleep 0.25
    done
    if owned_process "$pid" "$service"; then
      echo "Waiting for $service to finish. Rerun this command to resume." >&2
      exit 1
    fi
  fi
  rm -f "$pid_file"
done
for service in backend worker; do
  if [[ "$service" == worker ]]; then signature=critical_app.scans_worker; else signature=critical_app.main:app; fi
  for pid in $(pgrep -f "$signature" || true); do
    if owned_process "$pid" "$service"; then
      echo "An additional project $service process is active. Stop it and rerun this command to resume." >&2
      exit 1
    fi
  done
done
.venv/bin/python -m critical_app.reset_data run
echo "Run start.command to reopen CriticalCare."
