#!/usr/bin/env bash
# Run the working plugin against real tags, before any update can repair the generated repo.
set -euo pipefail
TEMPLATE=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$(mktemp -d)}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
# shellcheck source=tests/template/generate.sh
source "$TEMPLATE/tests/template/generate.sh"

# Never substitute HEAD's central tools for a released template's pin.
verify_release() (
  local dir=$1
  unset CENTRAL_DIR
  if [[ -n ${RELEASE_CENTRAL_DIR:-} ]]; then
    CENTRAL_DIR=$(cd "$RELEASE_CENTRAL_DIR" && pwd)
    grep -qF "/repo-lint.yml@$(git -C "$CENTRAL_DIR" rev-parse HEAD) " "$OUT/$dir/.github/workflows/ci.yml" ||
      { echo "RELEASE_CENTRAL_DIR does not match $dir's pin" >&2; exit 1; }
    export CENTRAL_DIR
  fi
  bash "$TEMPLATE/skills/repo-new/scripts/verify-generated.sh" "$OUT/$dir"
)

upgrade() (
  cd "$OUT/$1"
  git add -A
  git -c user.name=test -c user.email=test@example.com commit -qm "Generated at $2 with local changes"
  update_generated "$1"
  # The source records the actual revision, not the literal string HEAD. Copier renders uncommitted
  # changes from a temporary commit that isn't in this repo, so then only the old tag can be ruled out.
  local revision actual
  revision=$(sed -n 's/^_commit: *//p' .copier-answers.yml)
  if actual=$(git -C "$TEMPLATE" rev-parse --verify --quiet "${revision}^{commit}"); then
    [[ "$actual" = "$(git -C "$TEMPLATE" rev-parse HEAD)" ]] || { echo "unexpected revision: $revision"; exit 1; }
  elif [[ -z $(git -C "$TEMPLATE" status --porcelain) ]]; then
    echo "unknown revision: $revision"; exit 1
  else
    echo "    note: rendered with uncommitted changes, as $revision"
  fi
  git add -A
  git diff --cached --check
)

tags=$(git -C "$TEMPLATE" tag --merged HEAD --sort=-v:refname | sed -nE '/^v[0-9]+\.[0-9]+\.[0-9]+$/p')
latest=$(sed -n '1p' <<<"$tags")
previous=$(sed -n '2p' <<<"$tags")
if [[ -z "$latest" ]]; then
  echo "SKIP release compatibility: no reachable tags (fetch tags in a shallow clone)"
  exit 0
fi
echo "==> Current verifier on $latest, with a managed language"
REF=$latest gen latest -d languages='[python]' -d agentic=false
verify_release latest
if [[ -n "$previous" ]]; then
  echo "==> Current verifier on $previous, with a baseline repo"
  REF=$previous gen previous -d languages='[]' -d agentic=false
  verify_release previous
fi

echo "==> Upgrade $latest with local edits"
echo '# Repo-owned CI' >>"$OUT/latest/.github/workflows/ci-local.yml"
echo 'Local notes' >"$OUT/latest/NOTES.md"
printf '\nLocally maintained overview\n' >>"$OUT/latest/README.md"
upgrade latest "$latest"
git -C "$OUT/latest" diff --exit-code HEAD -- .github/workflows/ci-local.yml NOTES.md
grep -qxF "Locally maintained overview" "$OUT/latest/README.md"

# v0.5.0 predates repo_name and extra_ecosystems. Keep this fixed even as the two tags above move.
if git -C "$TEMPLATE" show-ref --verify --quiet refs/tags/v0.5.0; then
  echo "==> Upgrade a pre-baseline answer file from v0.5.0"
  REF=v0.5.0 gen legacy -d languages='[python]' -d package_name=original_pkg -d agentic=false
  if grep -Eq '^(repo_name|extra_ecosystems):' "$OUT/legacy/.copier-answers.yml"; then exit 1; fi
  upgrade legacy v0.5.0
  grep -qx 'repo_name: demo-app' "$OUT/legacy/.copier-answers.yml"
  grep -qxF 'extra_ecosystems: []' "$OUT/legacy/.copier-answers.yml"
  grep -qx 'package_name: original_pkg' "$OUT/legacy/.copier-answers.yml"
  test -f "$OUT/legacy/.github/workflows/ci-local.yml"
else
  echo "SKIP legacy answer migration: no v0.5.0 tag"
fi
echo "ALL COMPATIBILITY CHECKS PASSED"
