#!/usr/bin/env bash
# Create venv and install comparator-model in editable mode with dev extras.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

find_python() {
  local cmd
  for cmd in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$cmd" >/dev/null 2>&1 \
      && "$cmd" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
      printf '%s\n' "$cmd"
      return 0
    fi
  done
  return 1
}

PYTHON="$(find_python)" || {
  echo "ERROR: Python >= 3.10 is required (comparator-model pyproject.toml). Install python3.12 or newer." >&2
  exit 1
}

if [[ -d .venv ]] && ! .venv/bin/python -c \
  'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
  echo "Removing existing .venv (Python < 3.10); recreating with $PYTHON"
  rm -rf .venv
fi

"$PYTHON" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -U pip
pip install -e ".[dev]"
