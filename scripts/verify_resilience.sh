#!/bin/bash
# Restore a checksum-pinned physical backup into an isolated private cluster.
# No production database, services, schedule, or official publisher is contacted.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
if [[ $# -ne 2 ]]; then
  echo "Usage: bash scripts/verify_resilience.sh BACKUP.tar.gz EXPECTED_SHA256" >&2
  exit 2
fi
ARCHIVE="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
CHECKSUM="$2"
if [[ ! -f "$ARCHIVE" || ! "$CHECKSUM" =~ ^[a-f0-9]{64}$ ]]; then
  echo "Specify a physical PostgreSQL 18 cluster archive and its independently recorded SHA-256." >&2
  exit 2
fi
source "$ROOT/scripts/local.sh"
find_postgres
PY="$ROOT/backend/.venv/bin/python"
[[ -x "$PY" ]] || { echo "Run the normal dependency setup first." >&2; exit 1; }
WORK="$(mktemp -d "$RUNTIME/resilience-local.XXXXXX")"
SOCKET="$(mktemp -d /tmp/cc-resilience.XXXXXX)"
DATA="$WORK/postgres"
STARTED=0
cleanup() {
  if [[ "$STARTED" == 1 ]]; then
    "$PG_BIN/pg_ctl" -D "$DATA" -m fast -w stop || return
  fi
  rmdir "$SOCKET" 2>/dev/null || true
  echo "Isolated verification evidence and restored cluster: $WORK"
}
trap cleanup EXIT

"$PY" - "$ARCHIVE" "$CHECKSUM" "$WORK" <<'PY'
from hashlib import file_digest
from pathlib import Path
import sys, tarfile
archive, expected, work = sys.argv[1:]
with open(archive, 'rb') as stream:
    actual = file_digest(stream, 'sha256').hexdigest()
if actual != expected:
    raise SystemExit('Physical backup checksum mismatch.')
with tarfile.open(archive, 'r:gz') as backup:
    # macOS tar may add AppleDouble resource-fork companions alongside every
    # directory and relation. They are metadata, not PostgreSQL segments.
    all_members = backup.getmembers()
    names = {m.name.rstrip('/') for m in all_members}
    members = []
    for m in all_members:
        path = Path(m.name)
        if path.name.startswith('._'):
            companion = str(path.with_name(path.name[2:]))
            if not m.isfile() or companion not in names or backup.extractfile(m).read(4) != b'\x00\x05\x16\x07':
                raise SystemExit('Unrecognized AppleDouble backup metadata.')
            continue
        members.append(m)
    # A cluster produced by this project contains only postgres/ regular files
    # and directories, never links to tablespaces or paths outside the archive.
    if any(not (m.isfile() or m.isdir()) or Path(m.name).parts[:1] != ('postgres',)
           or '..' in Path(m.name).parts for m in members):
        raise SystemExit('Unexpected physical backup member.')
    backup.extractall(work, members=members, filter='data')
PY
chmod 700 "$DATA"
[[ "$(cat "$DATA/PG_VERSION")" == 18 && ! -e "$DATA/postmaster.pid" ]] || exit 1
# Bind a subsequent production apply to this exact stopped backup before startup changes it.
echo "Restored pg_control SHA-256: $(shasum -a 256 "$DATA/global/pg_control" | cut -d' ' -f1)"
"$PG_BIN/pg_controldata" "$DATA" | tee "$WORK/pg-controldata.log"
grep -Eq '^Database cluster state:[[:space:]]+shut down$' "$WORK/pg-controldata.log"
"$PG_BIN/pg_checksums" --check -D "$DATA" | tee "$WORK/pg-checksums.log"

# Prevent any inherited libpq routing/credential override. The only selected
# server is the copied cluster via the fresh restricted Unix socket directory.
unset PGHOSTADDR PGSERVICE PGSERVICEFILE PGOPTIONS PGPASSWORD PGDATABASE
export PGHOST="$SOCKET" PGPORT=55439 PGUSER=criticalcare
export DATABASE_URL=postgresql+psycopg:///criticalcare
export TEST_DATABASE_URL=postgresql+psycopg:///criticalcare_test
export CRITICALCARE_RUNTIME_DIR="$WORK"
"$PG_BIN/pg_ctl" -D "$DATA" -l "$WORK/postgres.log" \
  -o "-h '' -p $PGPORT -k '$SOCKET' -c unix_socket_permissions=0700 -c logging_collector=off" -w start
STARTED=1
[[ "$("$PG_BIN/psql" -X -d criticalcare -Atc 'SHOW data_directory')" == "$DATA" ]]

fingerprint() {
  for table in tenders source_observations scan_pages document_files tender_documents; do
    printf '%s ' "$table"
    "$PG_BIN/psql" -X -qAt -v ON_ERROR_STOP=1 -d criticalcare \
      -c "SELECT to_jsonb(t)::text FROM $table t ORDER BY to_jsonb(t)::text" | shasum -a 256 | cut -d' ' -f1
  done
}
fingerprint > "$WORK/before.sha256"
"$PG_BIN/psql" -X -d criticalcare -Atc 'SELECT version_num FROM alembic_version' > "$WORK/before-schema.txt"
cd "$ROOT/backend"
.venv/bin/alembic upgrade head 2>&1 | tee "$WORK/migrations.log"
"$PY" "$ROOT/scripts/source_catalog.py"
source_fingerprint() {
  "$PG_BIN/psql" -X -qAt -v ON_ERROR_STOP=1 -d criticalcare \
    -c "SELECT to_jsonb(s)::text FROM sources s ORDER BY key" | shasum -a 256 | cut -d' ' -f1
}
source_fingerprint > "$WORK/registry-first.sha256"
"$PY" "$ROOT/scripts/source_catalog.py"
source_fingerprint > "$WORK/registry-second.sha256"
diff -u "$WORK/registry-first.sha256" "$WORK/registry-second.sha256"
fingerprint > "$WORK/after.sha256"
diff -u "$WORK/before.sha256" "$WORK/after.sha256"

"$PY" - <<'PY' | tee "$WORK/api-smoke.log"
from fastapi.testclient import TestClient
from critical_app.main import app

with TestClient(app, base_url='http://127.0.0.1') as client:
    health = client.get('/health')
    assert health.is_success and health.json()['data_available'], health.text
    print('Schema and saved data available; worker intentionally not launched.')
    from critical_app.source_capabilities import SOURCE_REGISTRY
    ocr = next(check for check in health.json()['checks'] if check['name'] == 'Local OCR')
    print('Local OCR:', ocr['status'], ocr['detail'])
    for path in ('/overview', '/overview/summary', '/coverage/sources', '/coverage/matrix',
                 '/coverage/canaries', '/portal-holds', '/scans/plan?mode=quick'):
        result = client.get(path)
        assert result.is_success, f'{path}: {result.status_code}'
        if path == '/overview/summary':
            assert result.json()['schema_ready']
        if path == '/coverage/sources':
            registered = {row['key'] for row in result.json()['rows'] if row['registered']}
            assert set(SOURCE_REGISTRY) <= registered
            print('Canonical registered authorities:', len(SOURCE_REGISTRY))
        print(path, result.status_code)
PY

if [[ "$("$PG_BIN/psql" -X -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='criticalcare_test'")" != 1 ]]; then
  "$PG_BIN/createdb" criticalcare_test
fi
# Run all DB-backed fixtures in separate temporary schemas. Fail rather than
# making an unexpected Python external socket connection or DNS lookup.
"$PY" - <<'PY' 2>&1 | tee "$WORK/backend-tests.log"
import socket, pytest
local = {'127.0.0.1', '::1', 'localhost', None}
def guard(method):
    def checked(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in local:
            raise AssertionError('External connection prohibited during isolated validation')
        return method(sock, address)
    return checked
resolve = socket.getaddrinfo
def checked_resolve(host, *args, **kwargs):
    if host not in local:
        raise AssertionError('External DNS prohibited during isolated validation')
    return resolve(host, *args, **kwargs)
socket.socket.connect = guard(socket.socket.connect)
socket.socket.connect_ex = guard(socket.socket.connect_ex)
socket.getaddrinfo = checked_resolve
raise SystemExit(pytest.main(['-q', '-ra']))
PY
"$PG_BIN/pg_ctl" -D "$DATA" -m fast -w stop
STARTED=0
"$PG_BIN/pg_checksums" --check -D "$DATA" | tee "$WORK/pg-checksums-after.log"
echo "Isolated migration, preservation, API smoke checks and backend suite completed. Live source and browser checks were not run."
