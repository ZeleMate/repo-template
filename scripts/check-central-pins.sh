#!/usr/bin/env bash
# Check that every call to the central workflow repo in the template pins one SHA and one tag comment.
# The central repo is whichever one the template's `uses: <owner>/<repo>/.github/workflows/...` lines
# name (ZeleMate/workflows here, a fork's own copy in a fork), and every call must name the same one.
#   check-central-pins.sh          # exit 1 if the pins disagree or are malformed
#   check-central-pins.sh --sha    # print the pinned SHA
#   check-central-pins.sh --tag    # print the pinned tag
#   check-central-pins.sh --repo   # print the central repo, owner/name
set -euo pipefail
cd "$(dirname "$0")/.."

exec python3 skills/repo-template-maintain/scripts/action_pins.py central "$@"
