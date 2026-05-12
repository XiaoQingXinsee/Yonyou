#!/usr/bin/env bash
# Prefer the skill venv so sqlparse / drivers match requirements.txt (avoids system python3).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
if [[ -x "${HERE}/.venv/bin/python" ]]; then
  exec "${HERE}/.venv/bin/python" "${HERE}/db_query.py" "$@"
fi
exec python3 "${HERE}/db_query.py" "$@"
