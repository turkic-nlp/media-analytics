#!/usr/bin/env bash
# Train the name model and the linker on this computer, from https://huggingface.co/datasets/turkicnlp/turkic-ner
#   ./train.sh data             download the dataset and rebuild its texts from the Wayback Machine; stop and start again at any time
#   ./train.sh linker           the linker, about two minutes
#   ./train.sh bench            how long training the name model takes here
#   ./train.sh names            the name model (mmBERT base); Ctrl-C saves and stops, the same command goes on
#   ./train.sh together         both on the test articles
#   ./train.sh results          all scores (--languages for each language)
#   ./train.sh package 0.2.0    the two files for a release of TurkicNLP, then ./release.sh
# More settings are passed on, for example: ./train.sh names --batch 8   or   ./train.sh data --limit 50
# Uses the Python environment of the page (../.venv). Do not train both mmBERT models (here and in ../topic_classifier) at the same time.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
what="${1:-}"; [[ $# -gt 0 ]] && shift
case "$what" in data|linker|bench|names|together|results|package) ;; *) sed -n '2,11p' "$0"; exit 1 ;; esac
../run.sh setup models
PY="${TNMA_PYTHON:-$(cd .. && pwd)/.venv/bin/python}"
export TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1
command -v caffeinate >/dev/null 2>&1 && caffeinate -i -w $$ &     # no sleep meanwhile; keep the lid open

case "$what" in
  data)
    "$PY" -c 'import huggingface_hub as h; h.snapshot_download("turkicnlp/turkic-ner", repo_type="dataset", local_dir="data/turkic-ner")'
    root="$(cd .. && pwd)"; mkdir -p "$root/data"; cd data/turkic-ner
    exec "$PY" download_articles.py --cache "$root/data/wayback_cache.sqlite" "$@" ;;      # one cache for both datasets, they share articles
  linker) exec "$PY" train_linker.py "$@" ;;
  bench) exec "$PY" train_names.py --bench "$@" ;;
  together) exec "$PY" train_linker.py --together "${1:-data/models/mmbert-base}" ;;
  results) exec "$PY" scores.py "$@" ;;
  package) exec "$PY" package.py "$@" ;;
esac
for n in 8 4 2 1; do
  code=0
  "$PY" train_names.py --at-once "$n" "$@" || code=$?
  [[ $code -eq 75 ]] || exit $code
  echo "Going on from the last saved step with fewer texts in the GPU at once ..."
  sleep 5
done
echo "The GPU memory is not enough. Close other programs and start again; what is saved stays." >&2
exit 1
