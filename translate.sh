#!/usr/bin/env bash
# English headlines: translates everything on the page that has no translation yet, on this computer.
# Languages NLLB-200 knows go to NLLB, all others to MADLAD-400. Can be stopped (Ctrl+C) and started again.
#   ./translate.sh                everything that is missing; the first time it downloads the models (4.4 GB)
#   ./translate.sh --minutes 60   stop after an hour
#   ./translate.sh --sample 20    20 headlines per language, to judge the quality: data/translation_sample.tsv
#   ./translate.sh --status       what is done, by language
#   ./translate.sh --redo kjh     forget the translations of one language
# Afterwards ./run.sh translates new headlines by itself.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

./run.sh setup
PY="${TNMA_PYTHON:-.venv/bin/python}"
if [[ -z "${TNMA_PYTHON:-}" ]] && ! cmp -s requirements-translate.txt .venv/installed-translate.txt; then
  echo "Installing the translation engine ..."
  "$PY" -m pip install -q --disable-pip-version-check -r requirements-translate.txt
  cp requirements-translate.txt .venv/installed-translate.txt
fi
case " $* " in *" --status "*|*" --write "*|*" -h "*|*" --help "*) exec "$PY" -m tnma.translate "$@" ;; esac

mkdir -p data
lock="data/.translate.lock"
if ! mkdir "$lock" 2>/dev/null; then
  if kill -0 "$(cat "$lock/pid" 2>/dev/null)" 2>/dev/null; then echo "Already translating (another ./translate.sh, or the step in run_all.sh). Try again later." >&2; exit 75; fi
  rm -rf "$lock"; mkdir "$lock"
fi
echo $$ > "$lock/pid"
trap 'rm -rf "$lock"' EXIT
awake=""; command -v caffeinate >/dev/null && awake="caffeinate -i"     # a Mac stays awake meanwhile
$awake "$PY" -m tnma.translate "$@"
