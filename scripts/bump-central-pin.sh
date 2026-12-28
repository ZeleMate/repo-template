#!/usr/bin/env bash
# Move every central workflow pin in the template to a central release tag.
#   bump-central-pin.sh v1.2.0
# Dependabot can't read .jinja files, so this does what it does in generated repos:
# resolves the tag to its commit SHA and rewrites each `uses:` line and its comment.
# Never moves backwards: pass --force to pin an older tag.
set -euo pipefail
cd "$(dirname "$0")/.."

exec python3 skills/repo-template-maintain/scripts/action_pins.py bump-central "$@"
