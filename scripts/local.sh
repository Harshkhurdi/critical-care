#!/bin/bash
# Shared configuration for the app's private macOS services.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
RUNTIME="$ROOT/.runtime"
for private_path in "$RUNTIME" "$RUNTIME/postgres" "$RUNTIME/pg-socket"; do
  if [[ -L "$private_path" ]]; then
    echo "CriticalCare needs a private runtime and PostgreSQL path in this workspace. Remove the symbolic link at $private_path before starting." >&2
    return 1 2>/dev/null || exit 1
  fi
done
export CRITICALCARE_RUNTIME_DIR="$RUNTIME"
if [[ -z "${TESSDATA_PREFIX:-}" && -s "$RUNTIME/tessdata/eng.traineddata" ]]; then
  export TESSDATA_PREFIX="$RUNTIME/tessdata"
fi
SOCKET_DIR="$RUNTIME/pg-socket"
PGDATA="$RUNTIME/postgres"
PG_LOG_OPTIONS="-c logging_collector=on -c log_directory=../postgres-logs -c log_filename=postgresql-%Y-%m-%d_%H%M%S.log -c log_rotation_age=1d -c log_rotation_size=16MB"
export UV_CACHE_DIR="$RUNTIME/uv-cache"
export UV_PYTHON_INSTALL_DIR="$RUNTIME/python"
unset PGHOSTADDR PGSERVICE
export PGHOST="$SOCKET_DIR" PGPORT=55432 PGUSER=criticalcare
export DATABASE_URL=postgresql+psycopg:///criticalcare
export NEXT_TELEMETRY_DISABLED=1
configured_web_port=3000
configured_api_port=8765
if [[ -f "$RUNTIME/loopback-ports" ]]; then
  port_pair="$(cat "$RUNTIME/loopback-ports")"
  if [[ ! "$port_pair" =~ ^([1-9][0-9]{0,4})[[:blank:]]+([1-9][0-9]{0,4})$ ]]; then
    echo "The local port file must contain two port numbers on one line." >&2
    exit 1
  fi
  configured_web_port="${BASH_REMATCH[1]}"
  configured_api_port="${BASH_REMATCH[2]}"
fi
export CRITICALCARE_WEB_PORT="${CRITICALCARE_WEB_PORT:-$configured_web_port}"
export CRITICALCARE_API_PORT="${CRITICALCARE_API_PORT:-$configured_api_port}"
for port in "$CRITICALCARE_WEB_PORT" "$CRITICALCARE_API_PORT"; do
  if [[ ! "$port" =~ ^[1-9][0-9]{0,4}$ ]] || (( port > 65535 )); then
    echo "Select local ports between 1 and 65535." >&2
    exit 1
  fi
done
if [[ "$CRITICALCARE_WEB_PORT" == "$CRITICALCARE_API_PORT" ]]; then
  echo "The local dashboard and API need different ports." >&2
  exit 1
fi
WEB_URL="http://127.0.0.1:$CRITICALCARE_WEB_PORT"
API_URL="http://127.0.0.1:$CRITICALCARE_API_PORT"
WEB_BUILD_DIR=".next"
if [[ "$CRITICALCARE_WEB_PORT" != 3000 || "$CRITICALCARE_API_PORT" != 8765 ]]; then
  WEB_BUILD_DIR=".next-ports/$CRITICALCARE_WEB_PORT-$CRITICALCARE_API_PORT"
fi

find_postgres() {
  local candidate
  for candidate in "${CRITICALCARE_PG_BIN:-}" /opt/homebrew/opt/postgresql@18/bin /usr/local/opt/postgresql@18/bin "$(dirname "$(command -v pg_ctl || true)")"; do
    if [[ -n "$candidate" && -x "$candidate/pg_ctl" ]] && "$candidate/pg_ctl" --version | grep -Eq 'PostgreSQL\) 18\.'; then
      PG_BIN="$(cd "$candidate" && pwd -P)"
      export CRITICALCARE_PG_BIN="$PG_BIN"
      return
    fi
  done
  echo "PostgreSQL 18 tools are required. Install with brew install postgresql@18 or set CRITICALCARE_PG_BIN." >&2
  return 1
}

start_database() {
  umask 077
  mkdir -p "$SOCKET_DIR"
  chmod 700 "$SOCKET_DIR"
  if [[ ! -f "$PGDATA/PG_VERSION" ]]; then
    LC_ALL="${LC_ALL:-C}" "$PG_BIN/initdb" -D "$PGDATA" --username="$PGUSER" --auth-local=trust --auth-host=scram-sha-256 --encoding=UTF8 --locale=C
  fi
  if ! "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
    mkdir -p "$RUNTIME/postgres-logs"
    if [[ -L "$RUNTIME/postgres-logs" ]]; then
      echo "The PostgreSQL log directory cannot be a symbolic link." >&2
      return 1
    fi
    "$ROOT/backend/.venv/bin/python" "$ROOT/backend/critical_app/service_logs.py" \
      --archive-postgres-startup "$RUNTIME/postgres.log"
    LC_ALL="${LC_ALL:-C}" "$PG_BIN/pg_ctl" -D "$PGDATA" -l "$RUNTIME/postgres.log" \
      -o "-h '' -p $PGPORT -k '$SOCKET_DIR' -c unix_socket_permissions=0700 $PG_LOG_OPTIONS" -w start
  fi
  if [[ "$("$PG_BIN/psql" -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = 'criticalcare'")" != "1" ]]; then
    "$PG_BIN/createdb" criticalcare
  fi
}

migrate_database() {
  (cd "$ROOT/backend" && .venv/bin/alembic upgrade head)
  "$ROOT/backend/.venv/bin/python" "$ROOT/scripts/source_catalog.py"
}

owned_process() {
  local pid="$1" service_dir="$2" command cwd
  [[ "$pid" =~ ^[1-9][0-9]*$ ]] && kill -0 "$pid" 2>/dev/null || return 1
  command="$(ps -p "$pid" -o command=)"
  case "$service_dir" in
    backend) [[ "$command" == *uvicorn*critical_app.main:app* ]] || return 1 ;;
    web) [[ "$command" == *next-server* || "$command" == *next/dist/bin/next*start* ]] || return 1 ;;
    worker)
      [[ "$command" == *" -m critical_app.scans_worker"* ]] || return 1
      service_dir=backend
      ;;
    *) return 1 ;;
  esac
  cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')"
  [[ "$cwd" == "$ROOT/$service_dir" ]]
}

start_service() {
  local service="$1" port="$2" pid_file="$RUNTIME/$1.pid" service_dir="$1"
  shift 2
  if [[ -f "$pid_file" ]] && owned_process "$(cat "$pid_file")" "$service"; then
    return
  fi
  if [[ -n "$port" ]] && lsof -nP -iTCP:"$port" -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo "Port $port is already occupied. Free the port before starting $service." >&2
    return 1
  fi
  if [[ "$service" == worker ]]; then
    service_dir=backend
  fi
  (
    cd "$ROOT/$service_dir"
    "$ROOT/backend/.venv/bin/python" "$ROOT/scripts/spawn_local.py" \
      "$pid_file" "$RUNTIME/$service.log" "$@"
  )
}

wait_for_http() {
  local url="$1" attempt
  for ((attempt=0; attempt<40; attempt++)); do
    if curl --noproxy '*' --max-time 2 --fail --silent "$url" >/dev/null; then
      return
    fi
    sleep 0.5
  done
  echo "Timed out waiting for $url. Logs are in $RUNTIME." >&2
  return 1
}

take_service_lock() {
  mkdir -p "$RUNTIME"
  if ! /usr/bin/shlock -p "$$" -f "$RUNTIME/service.pidlock"; then
    echo "An application setup, startup, or shutdown is already in progress." >&2
    return 1
  fi
  trap 'if [[ "$(cat "$RUNTIME/service.pidlock" 2>/dev/null)" == "$$" ]]; then rm -f "$RUNTIME/service.pidlock"; fi' EXIT
}

ensure_no_pending_reset() {
  if [[ -e "$RUNTIME/reset-progress.json" ]]; then
    echo "A collected-data reset was interrupted. Reopen reset_collected.command before starting the app." >&2
    return 1
  fi
}
