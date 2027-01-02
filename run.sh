#!/usr/bin/env bash
# Turkic News Media Analytics. First run creates its own Python environment (.venv).
#   ./run.sh            process new articles and refresh the page
#   ./run.sh serve      open the page at http://localhost:8765 (or just open site/index.html)
#   ./run.sh cts        only convert the headlines to the Common Turkic script again
#   ./run.sh rebuild    start over with an empty database
#   ./run.sh status     what is in the database
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ "${1:-}" == "serve" ]]; then
  port="${2:-8765}"
  echo "http://localhost:$port  (Ctrl+C to stop)"
  if command -v open >/dev/null; then (sleep 1; open "http://localhost:$port") >/dev/null 2>&1 & fi
  exec python3 -m http.server "$port" --bind 127.0.0.1 --directory site
fi

if [[ -n "${TNMA_PYTHON:-}" ]]; then
  PY="$TNMA_PYTHON"
else
  PY=".venv/bin/python"
  if [[ ! -x "$PY" ]]; then
    base=""
    for c in python3.14 python3.13 python3.12 python3.11 python3; do
      if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then base="$c"; break; fi
    done
    [[ -n "$base" ]] || { echo "Python 3.11 or newer is needed" >&2; exit 1; }
    echo "Creating .venv with $base ..."
    "$base" -m venv .venv
  fi
  if ! cat requirements.txt requirements-turkicnlp.txt | cmp -s - .venv/installed.txt; then
    "$PY" -m pip install -q --disable-pip-version-check -r requirements.txt
    "$PY" -m pip install -q --disable-pip-version-check --no-deps -U -r requirements-turkicnlp.txt
    cat requirements.txt requirements-turkicnlp.txt > .venv/installed.txt
  fi
fi

if [[ "${1:-}" == "setup" ]]; then            # used by classify.sh, translate.sh and the training: only the Python environment
  if [[ "${2:-}" == "models" && -z "${TNMA_PYTHON:-}" ]] && ! cmp -s requirements-models.txt .venv/installed-models.txt; then
    echo "Installing PyTorch and transformers ..."
    "$PY" -m pip install -q --disable-pip-version-check -r requirements-models.txt
    cp requirements-models.txt .venv/installed-models.txt
  fi
  exit 0
fi
case "${1:-run}" in status) exec "$PY" -m tnma "$@" ;; esac

# one run at a time
mkdir -p data
lock="data/.lock"
if ! mkdir "$lock" 2>/dev/null; then
  if kill -0 "$(cat "$lock/pid" 2>/dev/null)" 2>/dev/null; then echo "Already running." >&2; exit 75; fi
  rm -rf "$lock"; mkdir "$lock"
fi
echo $$ > "$lock/pid"
trap 'rm -rf "$lock"' EXIT
"$PY" -m tnma "$@"
