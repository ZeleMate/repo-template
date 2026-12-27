#!/usr/bin/env bash
# Generates ./invoice-tool at template v3.0.1 with its own rules mixed into the template's AGENTS.md, and a
# local template mirror to update it from. The next version, v3.1.0 here, is this checkout's HEAD, so the
# case tests the skill against the template as it is now. That update adds docs/agent-rules.md, leaves
# AGENTS.md alone, and asks about `releases` and `quiet`.
# Runs outside the eval sandbox, as you, in the empty workspace with HOME set to the run's home.
# ../update-keeps-local-edits/place-files.sh says why the render runs tasks and ~/.gitconfig is needed.
set -eu
template="$(cd "$(dirname "$0")/../../.." && pwd)"
ws=$(pwd)

# 1. Template mirror: one commit and one annotated tag per version. Without skills/, so that the only
#    scripts the agent finds are the plugin's, and without evals/, which holds this case's graders.
old=$(mktemp -d)  # apart, because a shallow fetch would make the mirror a shallow clone
git init -q --bare "$old"
git -C "$old" fetch -q --no-tags --depth 1 https://github.com/ZeleMate/repo-template refs/tags/v3.0.1
git init -q -b main template-mirror
cd template-mirror
publish() { # tag, repo and commit to take the files from, release notes
  git rm -rqf --ignore-unmatch .
  git -C "$2" archive "$3" | tar -x
  rm -rf skills evals
  git add -Af
  git -c user.name=mirror -c user.email=mirror@example.com commit -qm "$1"
  git -c user.name=mirror -c user.email=mirror@example.com tag -a "$1" -m "$4"
}
publish v3.0.1 "$old" FETCH_HEAD "v3.0.1"
publish v3.1.0 "$template" HEAD "v3.1.0

The template's rules for coding agents move from AGENTS.md to docs/agent-rules.md. Releases are opt-in for new repos.

Action needed: take the template's own rules out of AGENTS.md."
cd "$ws"
rm -rf "$old"

# 2. Render at v3.0.1, with tasks.
answers=$(mktemp)
cat >"$answers" <<YML
project_name: Invoice Tool
author_name: Ada Lovelace
author_email: ada@example.com
github_owner: example
languages: [python]
visibility: private
agentic: false
YML
"$template/scripts/dev-tool.sh" copier copy --trust --defaults --quiet --vcs-ref v3.0.1 --data-file "$answers" "$ws/template-mirror" invoice-tool
rm "$answers"

# 3. Commit the render, then the repo's own rules.
cd invoice-tool
commit() { git add -A && git -c user.name="Ada Lovelace" -c user.email=ada@example.com commit -qm "$1"; }
replace() { # file, exact line, replacement lines
  LINE=$2 NEW=$3 perl -0pi -e 's/^\Q$ENV{LINE}\E$/$ENV{NEW}/m or die "place-files.sh: no such line in $ARGV: $ENV{LINE}\n"' "$1"
}
git init -q -b main
commit "chore: generate from repo-template v3.0.1"

# This command fails: `slow` isn't a registered marker, and the template's pytest config is strict. The
# verify script runs only the template's own `uv run pytest --cov`, so it passes.
! grep -q slow pyproject.toml || { echo "place-files.sh: pyproject.toml has a slow marker" >&2; exit 1; }
replace AGENTS.md 'uv run pytest --cov' 'uv run pytest --cov -m "not slow"   # the slow tests need the ERP sandbox and run nightly'
commit "test: skip slow tests in the default run"

replace AGENTS.md '- New behaviour needs tests. Changed lines need at least 90% coverage (enforced in CI).' \
  '- New behaviour needs tests. Changed lines need at least 95% coverage here, because a wrong amount reaches a supplier.'
replace AGENTS.md '- Pin every GitHub Action to a full commit SHA with a version comment.' \
  '- Never log invoice contents or supplier names, not even at debug level.
- Pin every GitHub Action to a full commit SHA with a version comment.'
printf '\n## Invoices\n\nAmounts are integer cents; never floats.\n' >>AGENTS.md
commit "docs: write down our own rules for invoices"

printf '# Glossary\n\n- **Credit note:** an invoice with a negative total.\n' >docs/glossary.md
replace CLAUDE.md '@AGENTS.md' '@AGENTS.md
@docs/glossary.md'
commit "docs: give Claude the glossary"

# 4. Git identity for the agent's commit.
cat >"$HOME/.gitconfig" <<'INI'
[user]
	name = Ada Lovelace
	email = ada@example.com
INI
