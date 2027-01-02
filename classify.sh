#!/usr/bin/env bash
# Topics, names and the embeddings for the stories: reads every article that the current models have not read yet, on this computer, then
# refreshes the page. Can be stopped (Ctrl+C) and started again. The first time it installs PyTorch and downloads the models (topics 570 MB,
# names 770 MB, embeddings 1.9 GB).
#   ./classify.sh                everything that is missing, the days on the page first
#   ./classify.sh --minutes 30   stop after half an hour
#   ./classify.sh --status       what is done
# Afterwards ./run.sh reads new articles by itself.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

./run.sh setup models
PY="${TNMA_PYTHON:-.venv/bin/python}"
export TOKENIZERS_PARALLELISM=false
case " $* " in *" --status "*|*" -h "*|*" --help "*) exec "$PY" -m tnma classify "$@" ;; esac
command -v caffeinate >/dev/null 2>&1 && caffeinate -i -w $$ &          # a Mac stays awake meanwhile
"$PY" -m tnma classify "$@"
./run.sh
