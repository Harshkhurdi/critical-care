#!/bin/bash
set -euo pipefail
export PATH="$HOME/.local/bin:$HOME/.npm-global/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
source "$(dirname "$0")/scripts/local.sh"
take_service_lock
ensure_no_pending_reset
find_postgres
for program in node npm uv; do
  if ! command -v "$program" >/dev/null; then
    echo "Install $program and make it available on PATH before running setup." >&2
    exit 1
  fi
done
echo "Installing project-local Python and backend packages"
uv python install 3.12 --no-bin
(cd "$ROOT/backend" && uv sync --locked --python 3.12)
if [[ ! -s "${TESSDATA_PREFIX:-$RUNTIME/tessdata}/eng.traineddata" &&
      ! -s /opt/homebrew/share/tessdata/eng.traineddata && ! -s /usr/local/share/tessdata/eng.traineddata ]]; then
  echo "Preparing English language data for local OCR"
  mkdir -p "$RUNTIME/tessdata"
  temporary="$(mktemp "$RUNTIME/tessdata/eng-ocr.XXXXXX")"
  if curl --silent --show-error --fail --max-time 20 --max-filesize 6000000 \
      --output "$temporary" 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata' &&
      [[ "$(shasum -a 256 "$temporary" | cut -d ' ' -f 1)" == "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2" ]]; then
    mv "$temporary" "$RUNTIME/tessdata/eng.traineddata"
  else
    rm -f "$temporary"
    echo "English OCR language data could not be installed. Text PDF extraction remains available."
  fi
fi
echo "Installing frontend packages and building Next.js"
(cd "$ROOT/web" && npm ci --no-fund --no-audit --cache "$RUNTIME/npm-cache" && npm run build)
echo "Starting the private PostgreSQL cluster and applying migrations"
start_database
migrate_database
echo "Setup complete. Open start.command to launch CriticalCare."
