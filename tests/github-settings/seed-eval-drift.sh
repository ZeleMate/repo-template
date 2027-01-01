#!/usr/bin/env bash
# Seed a copy of tests/github-settings/recorded/compliant with the four edits used by the
# audit-finds-drift skill eval case and its offline check in scripts/test-github-settings.sh.
#   seed-eval-drift.sh <dst-dir>
set -euo pipefail

dst=${1:?usage: seed-eval-drift.sh <dst-dir>}
dst="${dst%/}"
[[ -n "$dst" ]] || { echo "seed-eval-drift.sh: refusing to write to /" >&2; exit 1; }
[[ ! -e "$dst" ]] || { echo "seed-eval-drift.sh: destination already exists: $dst" >&2; exit 1; }

dir="$(cd "$(dirname "$0")" && pwd)"
recorded="$dir/recorded/compliant"
[[ -d "$recorded" ]] || { echo "seed-eval-drift.sh: missing $recorded" >&2; exit 1; }

mkdir -p "$(dirname "$dst")"
cp -R "$recorded" "$dst"

edit() {
  local target="$dst/$1"
  jq "$2" "$target.json" >"$target.tmp" && mv "$target.tmp" "$target.json"
}

edit repos/example/demo-app '.allow_merge_commit = true'
edit repos/example/demo-app/rulesets/4101 \
  '.rules |= map(if .type == "required_status_checks" then .parameters.required_status_checks |= map(select(.context != "ci-ok")) else . end)'
edit repos/example/demo-app/actions/secrets \
  '.secrets |= map(select(.name != "RELEASE_PLEASE_TOKEN")) | .total_count = (.secrets | length)'
rm -f "$dst/repos/example/demo-app/code-scanning/default-setup.json"
printf '403\n' >"$dst/repos/example/demo-app/code-scanning/default-setup.status"
