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
# Optional Hindi data comes from an operator-verified Tesseract release file.
hindi_source="${CRITICALCARE_HINDI_TRAINEDDATA:-}"
hindi_sha256="${CRITICALCARE_HINDI_TRAINEDDATA_SHA256:-}"
if [[ -n "$hindi_source" || -n "$hindi_sha256" ]]; then
  if [[ -f "$hindi_source" && -s "$hindi_source" && "$hindi_sha256" =~ ^[a-f0-9]{64}$ ]]; then
    mkdir -p "$RUNTIME/tessdata"
    staging="$(mktemp -d "$RUNTIME/tessdata/hin-ocr.XXXXXX")"
    temporary="$staging/hin.traineddata"
    if head -c 6000001 < "$hindi_source" > "$temporary" &&
        [[ -s "$temporary" && "$(wc -c < "$temporary")" -le 6000000 &&
            "$(shasum -a 256 "$temporary" | cut -d ' ' -f 1)" == "$hindi_sha256" ]] &&
        "$ROOT/backend/.venv/bin/python" - "$staging" <<'PY'
import sys

import pymupdf

probe = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 64, 64), False)
probe.clear_with(255)
try:
    probe.pdfocr_tobytes(language="hin", tessdata=sys.argv[1])
except (RuntimeError, ValueError, pymupdf.mupdf.FzErrorLibrary):
    sys.exit("The OCR engine could not load the supplied Hindi data.")
PY
    then
      mv "$temporary" "$RUNTIME/tessdata/hin.traineddata"
      echo "Installed checksum-verified Hindi language data in $RUNTIME/tessdata and checked that OCR can load it."
      if [[ -n "${TESSDATA_PREFIX:-}" && "$TESSDATA_PREFIX" != "$RUNTIME/tessdata" &&
            -s "$TESSDATA_PREFIX/eng.traineddata" ]]; then
        echo "Set TESSDATA_PREFIX to $RUNTIME/tessdata to use this Hindi data alongside English."
      fi
    else
      rm -f "$temporary"
      echo "The optional Hindi OCR file exceeds 6 MB, did not match the supplied SHA-256, or could not be loaded." >&2
    fi
    rmdir "$staging"
  else
    echo "Supply a Tesseract hin.traineddata file of up to 6 MB and its independently verified SHA-256 for Hindi OCR." >&2
  fi
fi
if [[ -s "$RUNTIME/tessdata/hin.traineddata" && ! -s "$RUNTIME/tessdata/eng.traineddata" ]] ||
   [[ ! -s "${TESSDATA_PREFIX:-$RUNTIME/tessdata}/eng.traineddata" && ! -s "$RUNTIME/tessdata/eng.traineddata" &&
      ! -s /opt/homebrew/share/tessdata/eng.traineddata && ! -s /usr/local/share/tessdata/eng.traineddata ]]; then
  echo "Preparing English language data for local OCR"
  mkdir -p "$RUNTIME/tessdata"
  temporary="$(mktemp "$RUNTIME/tessdata/eng-ocr.XXXXXX")"
  if curl --silent --show-error --fail --proto '=https' --tlsv1.2 --max-time 20 --max-filesize 6000000 \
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
