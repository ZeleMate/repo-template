#!/usr/bin/env bash
# Offline tests for a generated repo's weekly template check, scripts/template-update-check.sh
# (docs/specs/template-rollout.md, sections 4 and 7). The template is a small local repo with tags, and
# GitHub is played by the fake gh in tests/template-update-check/bin, which keeps issues in files. The
# script runs the real Copier, locked as in a generated repo, so a first run needs PyPI.
#   ./scripts/test-template-update-check.sh [outdir]
# Needs: uv, git, jq, ssh-keygen.
set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$(mktemp -d)}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)" # Copier needs an absolute _src_path
TITLE="Repo template update available"
BOT="github-actions[bot]"
export PATH="$TEMPLATE/tests/template-update-check/bin:$PATH"
export GITHUB_REPOSITORY=example/demo-app GITHUB_REPOSITORY_OWNER=example GH_TOKEN=unused
export UV_PROJECT_ENVIRONMENT="$OUT/.venv" # one environment for every fixture repo
# The maintainer's git config stays out of the fixtures (it may sign tags), and the script can't write to it.
export GIT_CONFIG_GLOBAL="$OUT/gitconfig" GIT_CONFIG_NOSYSTEM=1
printf '[user]\n\tname = t\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n' >"$GIT_CONFIG_GLOBAL"
unset TEMPLATE_READ_TOKEN
failed=()

check() { # name, test function: runs it in a subshell with a fresh template, repo and GitHub
  # Every line of a test must hold. `set -e` does nothing inside an `if` or before `&&`, so the subshell
  # runs on its own line, and tests put each step on its own line too. They use [ ], because a failing
  # [[ ]] doesn't stop macOS's bash 3.2.
  local name=$1 fn=$2 rc
  set +e; (set -e; fresh "$fn"; "$fn") >"$OUT/.log" 2>&1; rc=$?; set -e
  if [[ $rc = 0 ]]; then echo "    ok   $name"; else echo "    FAIL $name"; sed 's/^/         /' "$OUT/.log" | tail -40; failed+=("$name"); fi
}

fresh() { # test name: sets TPL (tagged v2.2.0), REPO (generated from it) and GH_STATE (no issues)
  local d="$OUT/$1"
  rm -rf "$d"; mkdir -p "$d/github"
  TPL="$d/template" REPO="$d/repo"
  export GH_STATE="$d/github" GH_LOG="$d/writes.log"
  echo '[]' >"$GH_STATE/issues.json"; : >"$GH_LOG"
  git init -q "$TPL"; echo '_min_copier_version: "9.0"' >"$TPL/copier.yml"; git -C "$TPL" add -A
  release v2.2.0 2027-01-01T12:00:00Z $'v2.2.0: the version the repo is on\n\nAction needed: none'
  cp -R "$OUT/base" "$REPO"
  at_version v2.2.0
}
release() { # tag, date, message, extra git tag args...
  local tag=$1 date=$2 message=$3; shift 3
  GIT_AUTHOR_DATE=$date GIT_COMMITTER_DATE=$date git -C "$TPL" commit -q --allow-empty -m "$tag"
  printf '%s\n' "$message" | GIT_COMMITTER_DATE=$date git -C "$TPL" tag -a "$@" -F - "$tag"
}
at_version() { printf '_commit: %s\n_src_path: %s\n' "$1" "$TPL" >"$REPO/.copier-answers.yml"; }
run() { # today: runs the check, sets RC and OUTPUT; $GH_LOG holds only this run's writes
  : >"$GH_LOG"; RC=0
  OUTPUT=$(cd "$REPO" && TEMPLATE_UPDATE_TODAY=$1 bash scripts/template-update-check.sh 2>&1) || RC=$?
  printf -- '--- run on %s: exit %s\n%s\n' "$1" "$RC" "$OUTPUT"
}
ran() { run "$1"; [ "$RC" = 0 ]; }
writes_are() { diff <(printf '%s' "$1") <(paste -sd, "$GH_LOG" | tr -d '\n') || { echo "writes differ (< want, > made)"; return 1; }; }
issue() { jq -r --argjson n "$1" '.[] | select(.number == $n).body' "$GH_STATE/issues.json"; }
has() { grep -qxF -- "$2" <<<"$1" || { printf 'no line: %s\n--- in:\n%s\n' "$2" "$1"; return 1; }; }
hasnt() { ! grep -qF -- "$2" <<<"$1" || { printf 'unexpected: %s\n--- in:\n%s\n' "$2" "$1"; return 1; }; }
add_issue() { # number, login, body, extra fields as JSON
  local more='{}'; [[ $# -lt 4 ]] || more=$4
  jq --argjson n "$1" --arg u "$2" --arg b "$3" --arg t "$TITLE" --argjson more "$more" \
    '. + [{number: $n, title: $t, body: $b, state: "open", user: {login: $u}} + $more]' "$GH_STATE/issues.json" >"$GH_STATE/new" && mv "$GH_STATE/new" "$GH_STATE/issues.json"
}
V230=$'v2.3.0: a third thing\n\nAction needed: none\n\n- It works (ZeleMate/repo-template#151).'
V240=$'v2.4.0: a fourth thing\n\nAction needed: set the `EXAMPLE_TOKEN` secret (docs/SETUP.md).\n\n- It needs a token.'

echo "==> render a repo with the shipped script and Copier's lock"
# shellcheck source=tests/template/generate.sh
source "$TEMPLATE/tests/template/generate.sh"
gen rendered --skip-tasks -d languages='[]' -d agentic=false
rm -rf "$OUT/base"; mkdir -p "$OUT/base/scripts"
cp -R "$OUT/rendered/.copier" "$OUT/base/.copier"
cp "$OUT/rendered/scripts/template-update-check.sh" "$OUT/base/scripts/"
uv lock --quiet --project "$OUT/base/.copier"

t_workflow() {
  grep -qx ' *run: bash scripts/template-update-check.sh' "$OUT/rendered/.github/workflows/template-update.yml"
  [ -x "$OUT/rendered/scripts/template-update-check.sh" ]
}
check "the workflow runs the script, which arrives executable" t_workflow

t_private_read() {
  local bin="$REPO/bin"
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  cp "$GIT_CONFIG_GLOBAL" "$REPO/before"
  mkdir "$bin"
  export REAL_UV
  REAL_UV=$(command -v uv)
  cat >"$bin/uv" <<'PROBE'
#!/usr/bin/env bash
set -euo pipefail
# Exercise Git's credential protocol offline with a dummy value.
reply=$(printf 'protocol=https\nhost=github.com\n\n' | git credential fill)
grep -qx 'password=demo-test-value' <<<"$reply"
if printf 'protocol=https\nhost=example.invalid\n\n' | git credential fill >/dev/null 2>&1; then exit 1; fi
exec "$REAL_UV" "$@"
PROBE
  chmod +x "$bin/uv"
  export PATH="$bin:$PATH" TEMPLATE_READ_TOKEN=demo-test-value
  ran 2027-01-11
  writes_are create
  cmp "$REPO/before" "$GIT_CONFIG_GLOBAL"
  [ "${OUTPUT/demo-test-value/}" = "$OUTPUT" ]
}
check "private reads use a GitHub-only helper and leave global Git config unchanged" t_private_read

echo "==> the issue"
t_up_to_date() {
  ran 2027-06-01
  writes_are ""
}
check "no update: nothing is written" t_up_to_date

t_one() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  ran 2027-01-11
  writes_are create
  has "$(issue 1)" "This repo is on template v2.2.0. The newest release is v2.3.0."
  has "$(issue 1)" "**Take it by 2027-01-23**, two weeks after v2.3.0, the oldest release this repo hasn't taken."
  has "$(issue 1)" "**Action needed beyond the update:** none"
  hasnt "$(issue 1)" "## v2.2.0"
  jq -e --arg t "$TITLE" '.[0].title == $t' "$GH_STATE/issues.json"
  jq -e '.[0].assignees == [{login: "example"}]' "$GH_STATE/issues.json"
}
check "one release behind: the issue is assigned to the owner" t_one

t_several() { # the whole body, as the spec shows it. The first tag's date is the 9th only in UTC.
  release v2.3.0 2027-01-08T22:00:00-05:00 "$V230"
  release v2.4.0 2027-01-23T10:00:00Z "$V240"
  release v2.5.0-rc.1 2027-01-24T10:00:00Z "v2.5.0-rc.1: a prerelease"
  ran 2027-01-20
  writes_are create
  diff - <(issue 1) <<'MD'
This repo is on template v2.2.0. The newest release is v2.4.0.

**Take it by 2027-01-23**, two weeks after v2.3.0, the oldest release this repo hasn't taken.

**Action needed beyond the update:**
- v2.4.0: set the `EXAMPLE_TOKEN` secret (docs/SETUP.md).

To update, use the `repo-template-update` skill, or run
`uv run --no-build --project .copier copier update --trust`, review the diff and open a PR.

## v2.4.0: a fourth thing

Action needed: set the `EXAMPLE_TOKEN` secret (docs/SETUP.md).

- It needs a token.

## v2.3.0: a third thing

Action needed: none

- It works (ZeleMate/repo-template#151).

MD
}
check "several behind: every version in between, newest first, and the date from the oldest" t_several

t_order() {
  release v2.9.0 2027-01-09T10:00:00Z "v2.9.0: nine"
  release v2.10.0 2027-01-23T10:00:00Z "v2.10.0: ten"
  ran 2027-01-20
  has "$(issue 1)" "This repo is on template v2.2.0. The newest release is v2.10.0."
  [ "$(issue 1 | grep '^## ' | paste -sd, -)" = "## v2.10.0: ten,## v2.9.0: nine" ]
}
check "v2.10.0 is newer than v2.9.0" t_order

t_no_action_line() {
  release v2.3.0 2027-01-09T10:00:00Z $'v2.3.0: an old message\n\n- No action is needed.'
  release v2.4.0 2027-01-23T10:00:00Z "$V230"
  ran 2027-01-20
  has "$(issue 1)" "- v2.3.0: not stated, read its notes"
  hasnt "$(issue 1)" "- v2.4.0:"
  hasnt "$(issue 1)" "**Action needed beyond the update:** none"
}
check "a tag without the action line is 'not stated', never 'none'" t_no_action_line

t_signed() {
  ssh-keygen -q -t ed25519 -N "" -f "$OUT/t_signed/key"
  git -C "$TPL" config gpg.format ssh
  release v2.3.0 2027-01-09T10:00:00Z "$V230" -s -u "$OUT/t_signed/key"
  git -C "$TPL" for-each-ref --format='%(contents)' refs/tags/v2.3.0 | grep 'BEGIN SSH SIGNATURE' # it is signed
  ran 2027-01-11
  has "$(issue 1)" "- It works (ZeleMate/repo-template#151)."
  hasnt "$(issue 1)" "SIGNATURE"
}
check "a signed tag: no signature in the body" t_signed

t_quoting() {
  local line='- `$(touch pwned)` "double" '"'single'"' $HOME \n %s <b> ${{ github.token }}'
  release v2.3.0 2027-01-09T10:00:00Z "v2.3.0: \`\$(id)\` \"q\" %d"$'\n\nAction needed: run `x "$(y)"` %s\n\n'"$line"
  ran 2027-01-11
  has "$(issue 1)" '## v2.3.0: `$(id)` "q" %d'
  has "$(issue 1)" '- v2.3.0: run `x "$(y)"` %s'
  has "$(issue 1)" "$line"
  [ ! -e "$REPO/pwned" ]
}
check "tag text with backticks, quotes and \$(...) arrives unchanged" t_quoting

echo "==> while it's open"
t_rewrite() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  ran 2027-01-11
  writes_are create
  ran 2027-01-18
  writes_are ""
  release v2.4.0 2027-01-23T10:00:00Z "$V240"
  ran 2027-01-23
  writes_are "edit 1"
  has "$(issue 1)" "This repo is on template v2.2.0. The newest release is v2.4.0."
  has "$(issue 1)" "**Take it by 2027-01-23**, two weeks after v2.3.0, the oldest release this repo hasn't taken."
}
check "unchanged text writes nothing; another release rewrites the body and keeps the date" t_rewrite

t_owner() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  add_issue 7 example "opened by hand"
  ran 2027-01-11
  writes_are "edit 7"
  jq 'map(.body |= gsub("\n"; "\r\n"))' "$GH_STATE/issues.json" >"$GH_STATE/new" && mv "$GH_STATE/new" "$GH_STATE/issues.json"
  ran 2027-01-11
  writes_are ""
}
check "the owner's issue counts, and line endings from GitHub's editor aren't a change" t_owner

t_date() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  release v2.4.0 2027-01-23T10:00:00Z "$V240"
  ran 2027-01-23
  writes_are create
  ran 2027-01-24
  writes_are "comment 1"
  has "$(jq -r '.[0].body' "$GH_STATE/comments-1.json")" "The update to v2.3.0 was due on 2027-01-23."
  ran 2027-01-31
  writes_are ""
  at_version v2.3.0 # it takes v2.3.0 only, so v2.4.0 is the oldest one left, due on 2027-02-06
  ran 2027-02-06
  writes_are "edit 1"
  ran 2027-02-07
  writes_are "comment 1"
  has "$(jq -r '.[1].body' "$GH_STATE/comments-1.json")" "The update to v2.4.0 was due on 2027-02-06."
  ran 2027-02-14
  writes_are ""
}
check "overdue: no comment on the day, one the day after, none again, a new one for the next release" t_date

t_first_run_late() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  ran 2027-01-25
  writes_are "create,comment 1"
}
check "a first run after the date opens the issue and comments" t_first_run_late

t_assign_old() { # an issue from before the check assigned anyone
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  add_issue 1 "$BOT" "the old check's text"
  ran 2027-01-11
  writes_are "edit 1"
  ran 2027-01-25
  writes_are "assign 1,comment 1"
  jq -e '.[0].assignees == [{login: "example"}]' "$GH_STATE/issues.json"
  ran 2027-02-01
  writes_are ""
}
check "overdue on an unassigned issue: the owner is assigned, then the comment" t_assign_old

t_org() {
  export GH_OWNER_TYPE=Organization
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  ran 2027-01-11
  writes_are create
  jq -e '.[0].assignees == []' "$GH_STATE/issues.json"
  ran 2027-01-25
  writes_are "comment 1"
}
check "an organization's repo: no assignee, and the comment still comes" t_org

t_stranger() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  add_issue 1 stranger "nothing to see"
  add_issue 2 "$BOT" "a closed one" '{"state": "closed"}'
  add_issue 3 example "a pull request" '{"pull_request": {}}'
  ran 2027-01-11
  writes_are create
  [ "$(issue 1)" = "nothing to see" ]
  jq -n '[{user: {login: "stranger"}, body: "<!-- template-update-check: v2.3.0 is overdue -->"}]' >"$GH_STATE/comments-4.json"
  ran 2027-01-25
  writes_are "comment 4"
}
check "a stranger's issue with the title, or comment with the marker, is ignored" t_stranger

echo "==> failures"
t_copier_fails() {
  TPL="$OUT/nowhere" at_version v2.2.0
  run 2027-01-11
  [ "$RC" != 0 ]
  writes_are ""
  grep -q '^::error::copier check-update failed .* set the TEMPLATE_READ_TOKEN secret' <<<"$OUTPUT"
}
check "Copier fails: the run fails with the token message" t_copier_fails

t_gh_fails() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  echo 'not json' >"$GH_STATE/issues.json"
  run 2027-01-11
  [ "$RC" != 0 ]
  writes_are ""
}
check "GitHub's answer can't be read: the run fails and writes nothing" t_gh_fails

t_comments_fail() {
  release v2.3.0 2027-01-09T10:00:00Z "$V230"
  add_issue 1 "$BOT" "old notes"
  echo 'not json' >"$GH_STATE/comments-1.json"
  run 2027-01-25
  [ "$RC" != 0 ]
  writes_are ""
}
check "a failed comment lookup leaves the existing issue untouched" t_comments_fail

echo
if [[ ${#failed[@]} -gt 0 ]]; then printf 'FAILED: %s\n' "${failed[@]}"; exit 1; fi
echo "ALL TEMPLATE UPDATE CHECK TESTS PASSED"
