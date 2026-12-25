#!/usr/bin/env bash
# Generates ./invoice-tool at template v1.2.0 with three local edits, and a local template mirror to
# update it to v1.3.0 from (docs/specs/skill-evals.md, section 3).
# Runs outside the eval sandbox, as you, in the empty workspace with HOME set to the run's home.
#
# - template-mirror/ holds only the v1.2.0 and v1.3.0 tags, fetched from GitHub: CI's checkout is
#   shallow and has no tags. invoice-tool's _src_path points at it, so the newest tag can't move and
#   the agent's git calls (ls-remote, clone, copier update) stay local.
# - The mirror's history has no skills/. Otherwise the agent could run v1.3.0's verify-generated.sh from
#   it, or from a clone of it, instead of the plugin's, and the case wouldn't test the plugin's script.
# - The render runs the template's tasks, so the repo has .github/tools/uv.lock, the locked Copier
#   the skill updates with.
# - Local edits, one commit each: a conflicting change to AGENTS.md's Python commands, a new AGENTS.md
#   section that merges cleanly, and project code the template doesn't touch.
# - ~/.gitconfig gives the agent's commit an identity.
set -eu
template="$(cd "$(dirname "$0")/../../.." && pwd)"  # for the pinned Copier: this runs outside the sandbox
ws=$(pwd)

# 1. Template mirror.
git init -q template-mirror
git -C template-mirror fetch -q --no-tags https://github.com/ZeleMate/repo-template \
  refs/tags/v1.2.0:refs/tags/v1.2.0 refs/tags/v1.3.0:refs/tags/v1.3.0
git -C template-mirror -c advice.detachedHead=false checkout -q v1.3.0
(
  cd template-mirror
  FILTER_BRANCH_SQUELCH_WARNING=1 git -c user.name=mirror -c user.email=mirror@example.com filter-branch \
    --index-filter 'git rm -rq --cached --ignore-unmatch skills' --tag-name-filter cat -- --tags >/dev/null
  git for-each-ref --format='delete %(refname)' refs/original | git update-ref --stdin
  git -c advice.detachedHead=false checkout -q v1.3.0
)
[ -z "$(git -C template-mirror log --tags --format=%h -- skills)" ] || { echo "place-files.sh: template-mirror still has skills/" >&2; exit 1; }

# 2. Render at v1.2.0, with tasks.
answers=$(mktemp)
cat >"$answers" <<YML
project_name: Invoice Tool
author_name: Ada Lovelace
author_email: ada@example.com
github_owner: example
languages: [python]
visibility: private
YML
"$template/scripts/dev-tool.sh" copier copy --trust --defaults --quiet --vcs-ref v1.2.0 --data-file "$answers" "$ws/template-mirror" invoice-tool
rm "$answers"

# 3. Commit the render, then the three local edits.
cd invoice-tool
commit() { git add -A && git -c user.name="Ada Lovelace" -c user.email=ada@example.com commit -qm "$1"; }
git init -q -b main
commit "chore: generate from repo-template v1.2.0"

grep -q 'uv run pytest --cov$' AGENTS.md || { echo "place-files.sh: AGENTS.md has no 'uv run pytest --cov' line" >&2; exit 1; }
sed -i.bak 's/uv run pytest --cov$/uv run pytest --cov -m "not slow"   # slow tests run nightly/' AGENTS.md && rm AGENTS.md.bak
commit "test: skip slow tests in the default run"

printf '\n## Invoices\n\nAmounts are integer cents; never floats.\n' >>AGENTS.md
commit "docs: note how invoice amounts are stored"

cat >src/invoice_tool/money.py <<'PY'
"""Money helpers. Amounts are integer cents."""

from decimal import Decimal


def to_cents(amount: str) -> int:
    """Convert a decimal amount such as "12.34" to integer cents."""
    return int((Decimal(amount) * 100).to_integral_exact())
PY
cat >tests/test_money.py <<'PY'
from invoice_tool.money import to_cents


def test_to_cents() -> None:
    assert to_cents("12.34") == 1234
    assert to_cents("0.05") == 5
PY
commit "feat: add to_cents"

# 4. Git identity for the agent's commit.
cat >"$HOME/.gitconfig" <<'INI'
[user]
	name = Ada Lovelace
	email = ada@example.com
INI
