#!/usr/bin/env bash
# Shared entry point for repo-new, repo-adopt, repo-template-update and test-template.sh.
#   verify-generated.sh [repo-dir]
#   CENTRAL_DIR=<local central workflow repo> skips the fetch of the pinned commit.
# Exit 0 on success, 1 on failed checks, 2 when the answers file is missing.
set -euo pipefail

# -u: each result appears as it is known, so a caller that times out still sees what ran.
exec uvx --no-build --quiet --from pyyaml==6.0.4 python -Iu "$(dirname "$0")/verify_generated.py" "$@"
