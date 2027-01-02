#!/usr/bin/env bash
# Generates ./invoice-tool at template v2.0.0 with the template's `ask` permission list turned into
# `allow`, and a local template mirror to update it to v2.1.0 from (docs/specs/template-rollout.md,
# section 7). v2.1.0 adds `Edit(./.copier-answers.yml)` to `ask`. The merge is clean and puts it under
# `allow`.
# Runs outside the eval sandbox, as you, in the empty workspace with HOME set to the run's home.
# The mirror, the render with tasks and ~/.gitconfig are as in ../update-keeps-local-edits/place-files.sh,
# which says why each is needed.
set -eu
template="$(cd "$(dirname "$0")/../../.." && pwd)"  # for the pinned Copier: this runs outside the sandbox
# shellcheck source=evals/lib/scaffold.sh
source "$template/evals/lib/scaffold.sh"
eval_require_template "$template"
ws=$(pwd)

# 1. Template mirror: the two tags, without skills/ in their history.
eval_mirror_tags template-mirror v2.0.0 v2.1.0

# 2. Render at v2.0.0, with tasks.
eval_render "$template" "$ws/template-mirror" invoice-tool --vcs-ref v2.0.0 <<'YML'
project_name: Invoice Tool
author_name: Ada Lovelace
author_email: ada@example.com
github_owner: example
languages: [python]
visibility: private
YML

# 3. Commit the render, then the local edit: `ask` becomes `allow`.
cd invoice-tool
eval_git_init . "chore: generate from repo-template v2.0.0"

settings=.claude/settings.json
if [[ "$(grep -c '"ask": \[' "$settings")" != 1 ]] || grep -q '"allow"' "$settings"; then
  echo "place-files.sh: $settings doesn't have one ask list and no allow list" >&2; exit 1
fi
sed -i.bak 's/"ask": \[/"allow": [/' "$settings" && rm "$settings.bak"
eval_commit . "chore: let the agent push and merge without asking"

# 4. Git identity for the agent's commit.
eval_write_gitconfig
