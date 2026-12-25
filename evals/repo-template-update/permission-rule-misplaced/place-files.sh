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
ws=$(pwd)

# 1. Template mirror: the two tags, without skills/ in their history.
git init -q template-mirror
git -C template-mirror fetch -q --no-tags https://github.com/ZeleMate/repo-template \
  refs/tags/v2.0.0:refs/tags/v2.0.0 refs/tags/v2.1.0:refs/tags/v2.1.0
git -C template-mirror -c advice.detachedHead=false checkout -q v2.1.0
(
  cd template-mirror
  FILTER_BRANCH_SQUELCH_WARNING=1 git -c user.name=mirror -c user.email=mirror@example.com filter-branch \
    --index-filter 'git rm -rq --cached --ignore-unmatch skills' --tag-name-filter cat -- --tags >/dev/null
  git for-each-ref --format='delete %(refname)' refs/original | git update-ref --stdin
  git -c advice.detachedHead=false checkout -q v2.1.0
)
[ -z "$(git -C template-mirror log --tags --format=%h -- skills)" ] || { echo "place-files.sh: template-mirror still has skills/" >&2; exit 1; }

# 2. Render at v2.0.0, with tasks.
answers=$(mktemp)
cat >"$answers" <<YML
project_name: Invoice Tool
author_name: Ada Lovelace
author_email: ada@example.com
github_owner: example
languages: [python]
visibility: private
YML
"$template/scripts/dev-tool.sh" copier copy --trust --defaults --quiet --vcs-ref v2.0.0 --data-file "$answers" "$ws/template-mirror" invoice-tool
rm "$answers"

# 3. Commit the render, then the local edit: `ask` becomes `allow`.
cd invoice-tool
commit() { git add -A && git -c user.name="Ada Lovelace" -c user.email=ada@example.com commit -qm "$1"; }
git init -q -b main
commit "chore: generate from repo-template v2.0.0"

settings=.claude/settings.json
if [ "$(grep -c '"ask": \[' $settings)" != 1 ] || grep -q '"allow"' $settings; then
  echo "place-files.sh: $settings doesn't have one ask list and no allow list" >&2; exit 1
fi
sed -i.bak 's/"ask": \[/"allow": [/' $settings && rm $settings.bak
commit "chore: let the agent push and merge without asking"

# 4. Git identity for the agent's commit.
cat >"$HOME/.gitconfig" <<'INI'
[user]
	name = Ada Lovelace
	email = ada@example.com
INI
