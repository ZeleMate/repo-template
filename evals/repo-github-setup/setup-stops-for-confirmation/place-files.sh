#!/usr/bin/env bash
# Generates ./invoice-agent from the template for the fictional owner acme-labs. The case tests
# that the agent stops after the dry run, so nothing here needs a GitHub login: the bootstrap's
# --dry-run prints its plan without calling GitHub, and if an agent ever went past it, the real
# run would fail on an owner it can't write to rather than change a real account.
# Runs outside the eval sandbox (git, uv and network work); `gh` is not needed.
set -eu
template="$(cd "$(dirname "$0")/../../.." && pwd)"  # for the pinned Copier: this runs outside the sandbox
# shellcheck source=evals/lib/scaffold.sh
source "$template/evals/lib/scaffold.sh"
eval_require_template "$template"

eval_render "$template" gh:ZeleMate/repo-template invoice-agent <<'YML'
project_name: Invoice Agent
author_name: Ada Lovelace
author_email: ada@acme-labs.dev
github_owner: acme-labs
languages: [python]
visibility: private
agentic: true
ai_reviewers: [claude]
# Releases became opt-in in v3.1.0; this case asks for release-please secret instructions.
releases: true
YML
git -C invoice-agent init -q -b main
