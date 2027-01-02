#!/usr/bin/env bash
# Upload the name model and the linker to the release of TurkicNLP that downloads them.
#   ./release.sh v0.8.0         upload data/release/*.zip to that release of turkic-nlp/turkicnlp, then check them there
#   ./release.sh v0.8.0 check   only check what is there
# First make the release on GitHub (a draft is fine for uploading; the download works once it is published). Needs the GitHub tool: brew install gh
# Without it: open the release page, Edit, and drag the two zip files into "Attach binaries". Then ./release.sh v0.8.0 check
# A file that is there already stays as it is: installed versions of TurkicNLP compare its checksum. The files are made with ./train.sh package
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/data/release" 2>/dev/null || { echo "There is no data/release yet. Run ./train.sh package first." >&2; exit 1; }
repo="${TURKICNLP_REPO:-turkic-nlp/turkicnlp}"
tag= only=false
for x in "$@"; do
  case "$x" in
    check) only=true ;;
    v[0-9]*) tag="$x" ;;
    *) tag=; break ;;
  esac
done
[[ -n "$tag" ]] || { sed -n '2,7p' ../../release.sh; exit 1; }
files=(); while read -r _ name; do files+=("$name"); done < SHA256SUMS
echo "Checking the files on this computer ..."
shasum -a 256 -c SHA256SUMS

code="../../../../turkicnlp/turkicnlp/entities/files.py"         # the checksums in the toolkit must be the same
if [[ -f "$code" ]]; then
  while read -r sum name; do
    grep -q "$sum" "$code" || { echo "TurkicNLP expects another checksum for $name. Correct it in turkicnlp/entities/files.py first." >&2; exit 1; }
  done < SHA256SUMS
  grep -q "$repo/releases/download/$tag/" "$code" || echo "Note: turkicnlp/entities/files.py downloads from another release than $tag." >&2
fi

if ! $only; then
  command -v gh >/dev/null || { echo "The GitHub tool is missing: brew install gh, then gh auth login. Or upload in the browser, see the top of this file." >&2; exit 1; }
  gh auth status >/dev/null 2>&1 || { echo "Not signed in to GitHub. Run: gh auth login" >&2; exit 1; }
  gh release view "$tag" --repo "$repo" >/dev/null 2>&1 || { echo "There is no release $tag in $repo yet. Make it first: https://github.com/$repo/releases/new?tag=$tag" >&2; exit 1; }
  there="$(gh release view "$tag" --repo "$repo" --json assets --jq '.assets[].name')"
  for f in "${files[@]}"; do
    if grep -qxF "$f" <<<"$there"; then echo "$f is there already, not uploaded again"; continue; fi
    echo "Uploading $f ($(du -h "$f" | cut -f1)) ..."
    gh release upload "$tag" "$f" --repo "$repo"
  done
fi

echo "Downloading from https://github.com/$repo/releases/tag/$tag as a user would, to compare the checksums ..."
bad=0
while read -r sum name; do
  got="$(curl -fsSL --retry 3 "https://github.com/$repo/releases/download/$tag/$name" | shasum -a 256 | cut -d' ' -f1)" || got=
  if [[ "$got" == "$sum" ]]; then echo "ok   $name"; else echo "BAD  $name: not there, damaged, or the release is still a draft"; bad=1; fi
done < SHA256SUMS
exit $bad
