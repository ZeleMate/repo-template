#!/usr/bin/env bash
# Check every action pinned by SHA in template/ and .github/: the SHA must be a commit, and a
# `# vX.Y.Z` comment must name a tag that resolves to that commit. An annotated tag's ref points
# at a tag object, whose SHA `uses:` can't run; resolve a tag with
#   gh api repos/<owner>/<repo>/commits/<tag> --jq .sha
# Needs an authenticated gh (GH_TOKEN in CI). Exit 1 on a bad pin, 2 if GitHub can't be read.
set -euo pipefail
cd "$(dirname "$0")/.."

gh api rate_limit --silent 2>/dev/null || { echo "check-action-pins: needs an authenticated gh" >&2; exit 2; }

# One line per distinct pin: owner/repo sha [comment]. Paths inside the repo (reusable workflows,
# subactions) collapse to the repo, because the SHA belongs to it.
pins=$(grep -rhoE 'uses: [A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(/[^@ ]*)?@[0-9a-f]{40}( +# *[^ ]+)?' template .github |
  sed -E 's/^uses: ([^/]+\/[^/@]+)[^@]*@([0-9a-f]{40}) *(# *([^ ]+))?$/\1 \2 \4/' | sort -u)
[[ -n "$pins" ]] || { echo "check-action-pins: no SHA-pinned actions found" >&2; exit 1; }

# gh api, with a 404/422 told apart from any other failure (which stops the check).
lookup() { # path jq -> prints the result, or "missing"
  local out
  if out=$(gh api "$1" --jq "$2" 2>&1); then echo "$out"
  elif [[ $out == *"(HTTP 404)"* || $out == *"(HTTP 422)"* ]]; then echo missing
  else echo "check-action-pins: gh api $1: $out" >&2; exit 2
  fi
}

bad=0
while read -r repo sha tag; do
  got=$(lookup "repos/$repo/git/commits/$sha" .sha) # a failed lookup stops here (set -e)
  if [[ $got != "$sha" ]]; then
    echo "$repo@$sha${tag:+  # $tag}: not a commit (a tag object's SHA, or gone). Use: gh api repos/$repo/commits/<tag> --jq .sha" >&2
    bad=1; continue
  fi
  # Only exact versions: a major tag like v1 moves, so its comment can't stay true.
  if [[ $tag =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    want=$(lookup "repos/$repo/commits/$tag" .sha)
    [[ $want == "$sha" ]] || { echo "$repo@$sha  # $tag: $tag is $want" >&2; bad=1; }
  fi
done <<<"$pins"

[[ $bad -eq 0 ]] || exit 1
echo "action pins are commits matching their version comments: $(wc -l <<<"$pins" | tr -d ' ') pins"
