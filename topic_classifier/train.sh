#!/usr/bin/env bash
# Train the topic model on this computer, from https://huggingface.co/datasets/turkicnlp/turkic-news-topics
#   ./train.sh data                          download the dataset and rebuild its texts from the Wayback Machine; stop and start again at any time
#   ./train.sh bench                         how long training takes here
#   ./train.sh model                         train mmBERT base; Ctrl-C saves and stops, the same command goes on
#   ./train.sh results                       all scores (--languages for each language)
#   ./train.sh package topic-model-v0.2.0    the file for a release, and the table for the page
# More settings are passed on, for example: ./train.sh model --batch 8   or   ./train.sh data --limit 50
# Uses the Python environment of the page (../.venv). Do not train both mmBERT models (here and in ../ner_linker) at the same time.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
what="${1:-}"; [[ $# -gt 0 ]] && shift
case "$what" in data|bench|model|results|package) ;; *) sed -n '2,9p' "$0"; exit 1 ;; esac
../run.sh setup models
PY="${TNMA_PYTHON:-$(cd .. && pwd)/.venv/bin/python}"
export TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1
command -v caffeinate >/dev/null 2>&1 && caffeinate -i -w $$ &     # no sleep meanwhile; keep the lid open

case "$what" in
  data)
    "$PY" -c 'import huggingface_hub as h; h.snapshot_download("turkicnlp/turkic-news-topics", repo_type="dataset", local_dir="data/turkic-news-topics")'
    root="$(cd .. && pwd)"; mkdir -p "$root/data"; cd data/turkic-news-topics
    exec "$PY" download_articles.py --cache "$root/data/wayback_cache.sqlite" "$@" ;;      # one cache for both datasets, they share articles
  bench) exec "$PY" train.py --bench "$@" ;;
  results) exec "$PY" results.py "$@" ;;
  package) exec "$PY" package.py "$@" ;;
esac
# Out of GPU memory (exit code 75): start again from the last checkpoint, at most 20 times.
n=0
while :; do
  code=0; "$PY" train.py "$@" || code=$?
  [[ $code == 75 && $n -lt 20 ]] || exit $code
  n=$((n + 1)); echo "Starting again (from the last checkpoint if there is one) in 20 seconds (Ctrl-C to stop) ..."; sleep 20
done
