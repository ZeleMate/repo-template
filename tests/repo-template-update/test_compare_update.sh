#!/usr/bin/env bash
# Offline tests for the repo-template-update skill's compare-update.sh, through its interface: a small
# local template with two tags, repos generated from the first one, and real `copier update` runs. Copier
# is locked as in a generated repo, so a first run needs PyPI.
# Needs: uv, git, jq.
set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/../.." && pwd)"
SCRIPT="${COMPARE_UPDATE:-$TEMPLATE/skills/repo-template-update/scripts/compare-update.sh}"
OUT="$(cd "$(mktemp -d)" && pwd)"
trap 'rm -rf "$OUT"' EXIT
export GIT_CONFIG_GLOBAL="$OUT/gitconfig" GIT_CONFIG_NOSYSTEM=1
# No background maintenance: its lock file comes and goes while `fresh` copies the repo.
printf '[user]\n\tname = t\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n[maintenance]\n\tauto = false\n' >"$GIT_CONFIG_GLOBAL"
export UV_PROJECT_ENVIRONMENT="$OUT/.venv" # one environment for every fixture repo
names=() pids=() failed=()

# Runs a test in the background, four at a time. As in scripts/test-template-update-check.sh, each step of a
# test is on its own line and uses [ ], so that `set -e` stops at it, also in macOS's bash 3.2.
check() { # name, test function
  local fn=$2
  (set -e; fresh "$fn"; "$fn") >"$OUT/${#names[@]}.log" 2>&1 &
  pids+=($!) names+=("$1")
  [[ ${#pids[@]} -lt 4 ]] || finish
}
finish() { # waits for the running tests and reports each one
  local i first=$((${#names[@]} - ${#pids[@]}))
  for i in "${!pids[@]}"; do
    if wait "${pids[i]}"; then echo "    ok   ${names[first + i]}"
    else echo "    FAIL ${names[first + i]}"; sed 's/^/         /' "$OUT/$((first + i)).log" | tail -40; failed+=("${names[first + i]}")
    fi
  done
  pids=()
}
fresh() { # test name: sets REPO, a clean repo at v1.0.0, and an empty TMPDIR for the renders
  REPO="$OUT/$1/a repo"
  export TMPDIR="$OUT/$1/tmp"
  mkdir -p "$TMPDIR"
  cp -R "$OUT/base" "$REPO"
  cd "$REPO"
}
commit() { git add -A; git commit -qm "$1"; }
copier() { uv run --quiet --no-build --project "$OUT/tools" copier "$@"; }
update() { copier update --trust --defaults --quiet --conflict inline --vcs-ref "${VERSION:-v2.0.0}" "$@"; }
compare() { # sets RC, OUTPUT (stdout), ERRORS, and the renders' folders NEW and OLD
  RC=0
  OUTPUT=$(bash "$SCRIPT" "$@" 2>"$TMPDIR.err") || RC=$?
  ERRORS=$(cat "$TMPDIR.err")
  printf -- '--- exit %s\n%s\n--- stderr\n%s\n' "$RC" "$OUTPUT" "$ERRORS"
  OLD=$(sed -n 's/^Old version (.*): //p' <<<"$OUTPUT")
  NEW=$(sed -n 's/^New version (.*): //p' <<<"$OUTPUT")
}
compared() { compare "$@"; [ "$RC" = 0 ]; }
section() { awk -v title="$1" '$0 == title {on = 1; next} on && $0 == "" {exit} on' <<<"$OUTPUT"; }
is() { diff <(printf '%s\n' "$1") <(printf '%s\n' "$2") || { echo "differs (< want, > got)"; return 1; }; }
files_are() { is "$1" "$(section 'Files the template changed and the repo had changed too:')"; }
rules_are() { is "$1" "$(section "Template permission rules the repo doesn't have in the same list:")"; }
renders() { find "$TMPDIR" -name old.yml | sort; } # Copier leaves folders of its own
fails_with() { # text in the error: no report, no render left behind
  local before
  before=$(renders)
  compare
  [ "$RC" != 0 ]
  [ -z "$OUTPUT" ]
  grep -qF -- "$1" <<<"$ERRORS"
  is "$before" "$(renders)"
}

echo "==> a template with v1.0.0 and v2.0.0"
TPL="$OUT/a template" # a space, which _src_path has to survive
mkdir -p "$TPL/template/.claude"
cd "$TPL"
git init -q
cat >copier.yml <<'YML'
_subdirectory: template
_skip_if_exists: [/OWNED.md]
_tasks: ["touch task-ran"]
tier: {type: str, default: free}
YML
cd template
echo '{{ _copier_answers|to_nice_yaml }}' >'{{ _copier_conf.answers_file }}.jinja'
echo '{{ tier }}' >tier.txt.jinja
for f in both.txt template-only.txt repo-only.txt dropped.txt 'with space.txt' repo-deleted.txt OWNED.md flat-same.txt flat-new.txt; do
  printf 'first\n\n\n\n\nlast\n' >"$f"
done
echo '{"permissions": {"deny": ["Read(./.env)"], "ask": ["Edit(./a)"]}}' | jq . >.claude/settings.json
cd ..
commit v1; git tag v1.0.0

# `layout` defaults from the repo's previous answers, as root_language and releases do in the real template.
cat >>copier.yml <<'YML'
_external_data: {previous: .copier-answers.yml}
layout:
  type: str
  default: "{% if (_copier_conf.dst_path ~ '/.copier-answers.yml') | fileglob and _external_data.previous.tier %}flat{% else %}nested{% endif %}"
YML
cd template
for f in both.txt template-only.txt 'with space.txt' repo-deleted.txt OWNED.md; do
  printf 'first, by the template\n\n\n\n\nlast\n' >"$f"
done
rm dropped.txt
printf 'new\n' >added.txt
rm flat-same.txt flat-new.txt
printf 'first\n\n\n\n\nlast\n' >"{% if layout == 'flat' %}flat-same.txt{% endif %}"
printf "first{%% if layout == 'flat' %%}, flat{%% endif %%}\n\n\n\n\nlast\n" >flat-new.txt.jinja
echo '{"permissions": {"deny": ["Read(./.env)", "Read(./key)"], "ask": ["Edit(./a)", "Edit(./b)"]}}' | jq . >.claude/settings.json
cd ..
commit v2; git tag v2.0.0

mkdir "$OUT/tools"
cp "$TEMPLATE/template/.copier/pyproject.toml.jinja" "$OUT/tools/pyproject.toml"
uv lock --quiet --project "$OUT/tools"
copier copy --trust --defaults --quiet --vcs-ref v1.0.0 "$TPL" "$OUT/base"
cd "$OUT/base"
cp -R "$OUT/tools" .copier
git init -q
commit "generated at v1.0.0"

t_previous_answers() {
  echo 'by the repo' >>flat-same.txt
  echo 'by the repo' >>flat-new.txt
  commit "local edits"
  update
  grep -qx 'layout: flat' .copier-answers.yml
  compared
  files_are flat-new.txt
  [ -f "$NEW/flat-same.txt" ]
  cmp "$NEW/.copier-answers.yml" .copier-answers.yml
}
check "a default that follows from the previous answers is rendered as the update rendered it" t_previous_answers

t_changed_answer() {
  echo 'by the repo' >>tier.txt
  commit "local edit"
  update -d tier=paid || true # inline conflicts
  compared
  files_are tier.txt
  is free "$(cat "$OLD/tier.txt")"
  is paid "$(cat "$NEW/tier.txt")"
}
check "an answer changed with -d needs no repeating" t_changed_answer

t_same_version() {
  echo 'by the repo' >>tier.txt
  commit "local edit"
  VERSION=v1.0.0 update -d tier=paid || true
  compared
  files_are tier.txt
}
check "only an answer changed, not the version" t_same_version

t_files() {
  for f in both.txt repo-only.txt dropped.txt 'with space.txt' OWNED.md; do echo 'by the repo' >>"$f"; done
  rm repo-deleted.txt
  echo 'the repo had one' >added.txt
  echo 'not in the template' >repos-own.txt
  commit "local edits"
  update || true
  is "$(git show HEAD:OWNED.md)" "$(cat OWNED.md)"
  git status --porcelain >../before
  compared
  files_are "$(printf '%s\n' OWNED.md added.txt both.txt dropped.txt 'with space.txt')"
  # The skill diffs the renders afterwards.
  is 'first, by the template' "$(head -1 "$NEW/OWNED.md")"
  is first "$(head -1 "$OLD/OWNED.md")"
  [ ! -e "$NEW/task-ran" ]
  git status --porcelain | diff ../before -
}
check "changed by both, by one side, write-once, added, dropped, with a space" t_files

t_nothing_in_common() {
  update
  cd /
  compared "$REPO"
  files_are '(none)'
  rules_are '(none)'
}
check "no overlap says so, and the repo can be an argument" t_nothing_in_common

settings() { jq -n "$1" >.claude/settings.json; }
t_rules() {
  update
  settings '{permissions: {deny: ["Read(./key)"], ask: ["Edit(./own)"], allow: ["Edit(./b)", "Read(./.env)", "Read(./key)"]}}'
  compared
  rules_are "$(printf '%s\n' 'deny: Read(./.env) is under allow' 'ask: Edit(./a) is missing' 'ask: Edit(./b) is under allow')"
  settings '{permissions: {deny: ["Edit(./a)", "Read(./.env)", "Read(./key)"], allow: ["Edit(./a)", "Edit(./b)"]}}'
  compared
  rules_are "$(printf '%s\n' 'ask: Edit(./a) is under deny, allow' 'ask: Edit(./b) is under allow')"
}
check "missing, or in another list" t_rules

t_no_repo_settings() {
  local all
  all=$(printf '%s\n' 'deny: Read(./.env) is missing' 'deny: Read(./key) is missing' 'ask: Edit(./a) is missing' 'ask: Edit(./b) is missing')
  update
  settings '{}'
  compared
  rules_are "$all"
  rm .claude/settings.json
  compared
  rules_are "$all"
}
check "a repo without settings.json, or without permissions in it" t_no_repo_settings

t_no_template_settings() {
  cp -R "$TPL" ../template
  git -C ../template rm -q template/.claude/settings.json
  git -C ../template commit -qm "no settings"
  git -C ../template tag v3.0.0
  sed -i.bak "s|^_src_path: .*|_src_path: ../template|" .copier-answers.yml
  rm .copier-answers.yml.bak
  commit "another source"
  VERSION=v3.0.0 update
  compared
  rules_are '(none)'
  rm -rf .claude
  compared
  rules_are '(none)'
}
check "a template without settings.json, and neither side with one" t_no_template_settings

t_older_repos() {
  mkdir ../bin
  printf '#!/bin/sh\necho "$0 $*" >>"%s"\nexit 9\n' "$PWD/../uvx.log" >../bin/uvx
  chmod +x ../bin/uvx
  mkdir .github
  git mv .copier .github/tools
  commit "a repo from before v3"
  update
  PATH="$REPO/../bin:$PATH" compared
  [ ! -e ../uvx.log ]
  rm -rf .github/tools
  PATH="$REPO/../bin:$PATH" fails_with "couldn't render"
  grep -q 'copier@' ../uvx.log
  compared
}
check "the lock in .github/tools, else the pinned uvx" t_older_repos

t_not_generated() {
  git rm -q --cached .copier-answers.yml
  git commit -qm "no answers"
  fails_with "HEAD has no .copier-answers.yml"
}
check "no answers in HEAD" t_not_generated
t_answers_gone() { rm .copier-answers.yml; fails_with "no .copier-answers.yml"; }
check "no answers in the working tree" t_answers_gone
t_not_updated() { fails_with "nothing was updated"; }
check "nothing updated" t_not_updated
t_committed() { update; commit "the update"; fails_with "nothing was updated"; }
check "the update is already committed" t_committed
t_no_repo() { rm -rf .git; fails_with "HEAD has no .copier-answers.yml"; }
check "not a git repo" t_no_repo

t_render_fails() {
  sed -i.bak 's/^_commit: .*/_commit: v9.9.9/' .copier-answers.yml
  rm .copier-answers.yml.bak
  fails_with "couldn't render v9.9.9"
  git checkout -q .copier-answers.yml
  sed -i.bak 's/^_commit: .*/_commit: v0.0.1/' .copier-answers.yml
  rm .copier-answers.yml.bak
  commit "a version that isn't there"
  sed -i.bak 's/^_commit: .*/_commit: v2.0.0/' .copier-answers.yml
  rm .copier-answers.yml.bak
  fails_with "couldn't render v0.0.1"
}
check "a version that can't be rendered, new or old" t_render_fails

t_conflicts() {
  update
  cp .claude/settings.json ../settings.json
  printf '<<<<<<< before updating\n{}\n=======\n{"permissions": {}}\n>>>>>>> after updating\n' >.claude/settings.json
  fails_with ".claude/settings.json has conflict markers"
  echo '{"permissions": ' >.claude/settings.json
  fails_with ".claude/settings.json isn't valid JSON"
  cp ../settings.json .claude/settings.json
  printf '<<<<<<< before updating\n_commit: v1.0.0\n=======\n_commit: v2.0.0\n>>>>>>> after updating\n' >.copier-answers.yml
  fails_with ".copier-answers.yml has conflict markers"
}
check "conflict markers, and broken JSON" t_conflicts

finish
[[ ${#failed[@]} -eq 0 ]] || { printf 'FAILED: %s\n' "${failed[@]}"; exit 1; }
echo "compare-update.sh checks passed."
