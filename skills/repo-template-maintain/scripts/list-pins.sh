#!/usr/bin/env bash
# Report every pinned third-party version in the template, with the latest upstream release next to it.
#   list-pins.sh [template-root]
# Read-only. Needs python3, git, and gh (authenticated, for GitHub release lookups).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "${1:-.}" && pwd)" || exit 2
exec python3 "$HERE/action_pins.py" report "$ROOT"
