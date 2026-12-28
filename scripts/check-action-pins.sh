#!/usr/bin/env bash
# Check every action pinned by SHA in template/ and .github/: the SHA must be a commit, and a
# `# vX.Y.Z` comment must name a tag that resolves to that commit. An annotated tag's ref points
# at a tag object, whose SHA `uses:` can't run; resolve a tag with
#   gh api repos/<owner>/<repo>/commits/<tag> --jq .sha
# Needs an authenticated gh (GH_TOKEN in CI). Exit 1 on a bad pin, 2 if GitHub can't be read.
set -euo pipefail
cd "$(dirname "$0")/.."

exec python3 skills/repo-template-maintain/scripts/action_pins.py check-actions
