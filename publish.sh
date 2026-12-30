#!/usr/bin/env bash
# Publish site/ to GitHub Pages: replaces the gh-pages branch of the repository
# named in config.yaml (publish: repository) with the current page.
#   ./publish.sh          publish now
#   ./publish.sh --auto   used by run_all.sh: never asks for a password, and skips
#                         if the last upload was less than min_minutes ago
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

setting() { sed -n "/^publish:/,/^[^ #]/s/^  $1: *[\"']\{0,1\}\([^\"' #]*\).*/\1/p" config.yaml | head -1; }
repo="$(setting repository)"
min="$(setting min_minutes)"; min="${min:-30}"
auto=false; [[ "${1:-}" == "--auto" ]] && auto=true

if [[ -z "$repo" ]]; then
  echo "Publishing is off (no repository under 'publish:' in config.yaml)."; exit 0
fi
[[ "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || { echo "repository must look like owner/name, not: $repo" >&2; exit 1; }
remote="${TNMA_REMOTE:-git@github.com:$repo.git}"
[[ -s site/index.html && -s site/data/meta.js && -s site/data/stories.js ]] || { echo "No page to publish yet. Run ./run.sh first." >&2; exit 1; }

# the headlines in the Common Turkic script must belong to the page data: make them if they are missing or older
made() { [[ -f "site/data/$1.js" ]] && head -c 200 "site/data/$1.js" | LC_ALL=C sed -n 's/.*"generated":"\([^"]*\)".*/\1/p'; }
stamp="data/.last_publish"
if $auto; then
  # fail instead of waiting for input nobody will type
  export GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=20"
  if [[ -f "$stamp" && -n "$(find "$stamp" -mmin "-$min")" ]]; then
    echo "Skipped: published less than $min minutes ago."; exit 0
  fi
fi

if [[ "$(made cts)" != "$(made meta)" ]]; then
  echo "Converting headlines to the Common Turkic script ..."
  ./run.sh cts || echo "Conversion failed, publishing without it." >&2
fi

name="$(git config user.name || true)"; email="$(git config user.email || true)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
g() { git -C "$tmp" -c commit.gpgsign=false -c user.name="${name:-Media analytics}" -c user.email="${email:-noreply@example.org}" "$@"; }

g init -q
g symbolic-ref HEAD refs/heads/gh-pages
if ! found="$(g ls-remote "$remote" refs/heads/gh-pages 2>&1)"; then
  echo "$found" >&2
  echo "Cannot reach $repo. Does the repository exist, and does 'ssh -T git@github.com' work without a password?" >&2
  exit 1
fi
# the upload overwrites the branch, so make sure it holds this page and nothing else
if [[ -n "$found" ]]; then
  g fetch -q --depth 1 "$remote" gh-pages
  if ! g cat-file -e FETCH_HEAD:data/meta.js 2>/dev/null; then
    echo "Stopped: the gh-pages branch of $repo contains something other than this page." >&2; exit 1
  fi
fi

mkdir "$tmp/data"
cp site/*.html site/*.css site/*.js "$tmp/"
[[ -d site/fonts ]] && cp -R site/fonts "$tmp/"
cp site/data/*.js "$tmp/data/"
touch "$tmp/.nojekyll"          # plain files, no Jekyll build
g add -A
g commit -q -m "Update $(date '+%Y-%m-%d %H:%M')"
g push -q -f "$remote" gh-pages
mkdir -p data; date > "$stamp"
echo "Published: https://${repo%%/*}.github.io/${repo#*/}/  (live in a minute or two)"
