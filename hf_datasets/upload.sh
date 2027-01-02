#!/usr/bin/env bash
# Upload both datasets to Hugging Face: turkicnlp/turkic-ner and turkicnlp/turkic-news-topics
#   ./upload.sh                 upload what is in out/
#   ./upload.sh --refresh       first add the newest snapshot links and count again (a minute)
#   ./upload.sh turkic-ner      only this one
# Needs the Hugging Face tool and a key with write access: pip install huggingface_hub, then: hf auth login
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
refresh=false sets=()
for x in "$@"; do
  case "$x" in
    --refresh) refresh=true ;;
    turkic-ner|turkic-news-topics) sets+=("$x") ;;
    *) sed -n '2,6p' "$0"; exit 1 ;;
  esac
done
[[ ${#sets[@]} -gt 0 ]] || sets=(turkic-ner turkic-news-topics)
hf="$(command -v hf || true)"
[[ -n "$hf" ]] || hf=../../turkicnlp/venv/bin/hf
[[ -x "$hf" ]] || { echo "The Hugging Face tool is missing: pip install huggingface_hub" >&2; exit 1; }
"$hf" auth whoami >/dev/null 2>&1 || { echo "Not signed in to Hugging Face. Run: $hf auth login" >&2; exit 1; }
if $refresh; then
  for d in turkic-ner turkic-news-topics; do
    [[ -s "out/$d/data/train.jsonl.gz" ]] || "$hf" download "turkicnlp/$d" --repo-type dataset --local-dir "out/$d"
  done
  PY=../.venv/bin/python; [[ -x "$PY" ]] || PY=python3
  "$PY" refresh.py
fi
for d in "${sets[@]}"; do
  [[ -s "out/$d/README.md" && -s "out/$d/data/train.jsonl.gz" ]] || { echo "out/$d is not complete. Run: ./upload.sh --refresh" >&2; exit 1; }
  echo "Uploading $d ..."
  "$hf" upload "turkicnlp/$d" "out/$d" . --repo-type dataset --commit-message "Update of $(date +%Y-%m-%d)"
  echo "https://huggingface.co/datasets/turkicnlp/$d"
done
