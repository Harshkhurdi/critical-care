#!/bin/bash
# Normal macOS Terminal entry point; never migrate a production cluster unless
# THIS invocation completes the full pinned isolated gate and build.
set -euo pipefail
umask 077
usage() {
  cat >&2 <<'USAGE'
Usage: bash scripts/finalize_release.sh BACKUP.tar.gz EXPECTED_SHA256
       bash scripts/finalize_release.sh BACKUP.tar.gz EXPECTED_SHA256 --apply-production --control-sha256 SHA256
Use independently recorded lowercase SHA-256 values for the archive and stopped pg_control.
Apply runs replay with original/manual/verification/attachment limits 24/48/24/48 and 600 seconds.
USAGE
  exit 2
}
[[ $# == 2 || $# == 5 ]] || usage
[[ -f "$1" && -r "$1" && "$2" =~ ^[a-f0-9]{64}$ ]] || usage
archive="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
checksum="$2"
apply=false
if [[ $# == 5 ]]; then
  [[ "$3" == --apply-production && "$4" == --control-sha256 && "$5" =~ ^[a-f0-9]{64}$ ]] || usage
  control_sha="$5"
  apply=true
fi
source "$(dirname "$0")/local.sh"
ensure_no_pending_reset
find_postgres
cd "$ROOT"
# Both modes build the selected web artifact and may provision OCR/lint
# dependencies. Serialize these with normal setup/start/stop before any writes.
take_service_lock
ensure_no_pending_reset
for service in web backend worker; do
  pidfile="$RUNTIME/$service.pid"
  if [[ -f "$pidfile" ]] && owned_process "$(cat "$pidfile")" "$service"; then
    echo "Stop the normal application before verifying or applying the release." >&2
    exit 1
  fi
done
EVIDENCE="$(mktemp -d "$RUNTIME/release-final.XXXXXX")"
echo "Release evidence: $EVIDENCE"
# Check inputs are unchanged across the long isolated gate and build. Exclude
# ignored runtime/generated files; include every tracked or new source file.
tree_digest() {
  "$ROOT/backend/.venv/bin/python" - <<'PY'
from hashlib import sha256, file_digest
from pathlib import Path
import subprocess
paths = subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z"]).split(b"\0")
digest = sha256()
for name in sorted(set(paths) - {b""}):
    p = Path(name.decode("utf-8"))
    if p.is_file():
        digest.update(name + b"\0")
        with p.open("rb") as f:
            digest.update(file_digest(f, "sha256").digest())
    elif not p.exists():
        digest.update(name + b"\0deleted\0")
print(digest.hexdigest())
PY
}
# Hindi is optional but explicitly requested for this release. The pinned
# commit installer does not alter the database and fails closed on any error.
if [[ ! -s "$RUNTIME/tessdata/hin.traineddata" ]]; then
  if ! "$ROOT/backend/.venv/bin/python" "$ROOT/scripts/install_hindi_ocr.py" 2>&1 | tee "$EVIDENCE/hindi-ocr.log"; then
    echo "Hindi data remains unavailable; English OCR remains available." >&2
  fi
fi
tree_digest > "$EVIDENCE/source-before.sha256"
node --check "$ROOT/backend/critical_app/adapters/browser_session.cjs"
node --test "$ROOT/backend/tests/test_assisted_transport.cjs" 2>&1 | tee "$EVIDENCE/assisted-transport.log"
bash "$ROOT/scripts/verify_resilience.sh" "$archive" "$checksum" 2>&1 | tee "$EVIDENCE/isolated.log"
(cd "$ROOT/backend" && uv run --locked --group lint ruff check critical_app) 2>&1 | tee "$EVIDENCE/backend-lint.log"
(cd "$ROOT/web" && npm run lint && npm run typecheck && npm run build) 2>&1 | tee "$EVIDENCE/frontend-build.log"
tree_digest > "$EVIDENCE/source-after.sha256"
diff -u "$EVIDENCE/source-before.sha256" "$EVIDENCE/source-after.sha256"
if ! "$apply"; then
  echo "Isolated gate and lint/build passed; production remains untouched."
  exit 0
fi

# Keep the service mutex through production migration and bounded replay. Do not
# run against a moving or different physical cluster than the pinned backup.
ensure_no_pending_reset
[[ -f "$PGDATA/PG_VERSION" && "$(cat "$PGDATA/PG_VERSION")" == 18 ]] || { echo "Missing private PostgreSQL 18 cluster." >&2; exit 1; }
if "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
  echo "Stop the private production PostgreSQL cluster before this upgrade." >&2
  exit 1
fi
"$PG_BIN/pg_controldata" "$PGDATA" > "$EVIDENCE/production-before-control.log"
grep -Eq '^Database cluster state:[[:space:]]+shut down$' "$EVIDENCE/production-before-control.log"
grep -Eq '^Database system identifier:[[:space:]]+7711345238207421435$' "$EVIDENCE/production-before-control.log"
if ! grep -Fxq "Restored pg_control SHA-256: $control_sha" "$EVIDENCE/isolated.log" ||
   [[ "$(shasum -a 256 "$PGDATA/global/pg_control" | cut -d' ' -f1)" != "$control_sha" ]]; then
  echo "Expected pg_control must match both the isolated backup and stopped production. No migration performed." >&2
  exit 1
fi
"$PG_BIN/pg_checksums" --check -D "$PGDATA" | tee "$EVIDENCE/production-checksums-before.log"
tree_digest > "$EVIDENCE/source-before-apply.sha256"
diff -u "$EVIDENCE/source-before.sha256" "$EVIDENCE/source-before-apply.sha256"
start_database
dbquery() {
  "$PG_BIN/psql" -X -qAt -v ON_ERROR_STOP=1 -d criticalcare -c "$1"
}
[[ "$(dbquery 'SHOW data_directory')" == "$PGDATA" &&
   "$(dbquery 'SELECT version_num FROM alembic_version')" == 0047_regional_listing_steps ]] || {
  echo "Expected the private 0047 database. No migration performed." >&2
  exit 1
}
(
  cd "$ROOT/backend"
  .venv/bin/python - <<'PYQUIET'
from critical_app.backlog_replay import check_quiescent
from critical_app.database import database_engine
from critical_app.readiness import migration_heads
if migration_heads() != {"0048_gte_deadline_precedence"}:
    raise SystemExit("Unexpected migration head")
with database_engine().begin() as conn:
    check_quiescent(conn)
PYQUIET
)
fingerprint() {
  for table in tenders source_observations scan_pages document_files tender_documents; do
    printf '%s ' "$table"
    "$PG_BIN/psql" -X -qAt -v ON_ERROR_STOP=1 -d criticalcare \
      -c "SELECT to_jsonb(t)::text FROM $table t ORDER BY to_jsonb(t)::text" | shasum -a 256 | cut -d' ' -f1
  done
}
fingerprint > "$EVIDENCE/production-before.sha256"
migrate_database 2>&1 | tee "$EVIDENCE/production-migration.log"
[[ "$(dbquery 'SELECT version_num FROM alembic_version')" == 0048_gte_deadline_precedence ]]
fingerprint > "$EVIDENCE/production-after.sha256"
diff -u "$EVIDENCE/production-before.sha256" "$EVIDENCE/production-after.sha256"
# No normal scan worker is running yet. Use only existing reviewed verification
# and OCR queues, with a cap on work claims and a soft elapsed-time budget.
(
  cd "$ROOT/backend"
  .venv/bin/python -m critical_app.backlog_replay --run --original-limit 24 --manual-limit 48 \
    --verification-limit 24 --attachment-limit 48 --seconds 600
) | tee "$EVIDENCE/backlog-replay.json"
if [[ "$(cat "$RUNTIME/service.pidlock" 2>/dev/null)" == "$$" ]]; then
  rm -f "$RUNTIME/service.pidlock"
fi
trap - EXIT
"$ROOT/start.command" --no-open 2>&1 | tee "$EVIDENCE/startup.log"
# /health returns HTTP 200 with diagnostic states even when components are
# unavailable. Require actual local data, worker and OCR readiness; portal
# holds are allowed to remain and are reported rather than circumvented.
ready=false
for ((attempt=0; attempt<30; attempt++)); do
  if curl --noproxy '*' --fail --silent --show-error --max-time 4 "$API_URL/health" > "$EVIDENCE/health.json" &&
    "$ROOT/backend/.venv/bin/python" - "$EVIDENCE/health.json" <<'PYHEALTH'
import json
import sys
with open(sys.argv[1]) as stream:
    health = json.load(stream)
ocr = next((check for check in health.get("checks", []) if check.get("name") == "Local OCR"), {})
sys.exit(0 if health.get("data_available") is True and health.get("worker_readiness") == "ready"
         and ocr.get("status") == "ready" else 1)
PYHEALTH
  then
    ready=true
    break
  fi
  sleep 2
done
cat "$EVIDENCE/health.json"
if ! "$ready"; then
  echo "A local required component is not ready; inspect the health evidence." >&2
  exit 1
fi
(
  cd "$ROOT/web"
  CRITICALCARE_LIVE_SCAN=0 PLAYWRIGHT_BROWSERS_PATH=../.runtime/playwright npx playwright test
) 2>&1 | tee "$EVIDENCE/playwright.log"
echo "Release evidence: $EVIDENCE"
echo "Review source-specific live access results separately; a publisher hold is never cleared by this script."
