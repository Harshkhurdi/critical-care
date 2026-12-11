#!/bin/bash
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
source "$(dirname "$0")/scripts/local.sh"
if [[ "$#" != 1 && "$#" != 3 ]] || [[ "$#" == 3 && "$2" != --sha256 ]]; then
  echo "Usage: ./restore_backup.sh /absolute/path/to/backup [--sha256 independently-saved-checksum]" >&2
  exit 2
fi
case "$1" in /*) backup_path="$1";; *) backup_path="$PWD/$1";; esac
shift
take_service_lock
find_postgres
start_database
(cd "$ROOT/backend" && .venv/bin/python -m critical_app.recover "$backup_path" "$@")
