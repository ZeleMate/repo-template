#!/usr/bin/env bash
# Offline tests for the GitHub adapters of a generated repo (ADR 0005): scripts/bootstrap-github.sh
# applies its settings and secret requirements (default), prints the writes (--dry-run) or reports drift
# (--check), and the plugin's audit-github.sh runs that check. GitHub is played by the recorded API
# responses in tests/github-settings/recorded, served by the fake gh in tests/github-settings/bin.
#   ./scripts/test-github-settings.sh [outdir]
# Needs: uv (for Copier), git, jq; shellcheck optional.
set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$(mktemp -d)}"
FIX="$TEMPLATE/tests/github-settings"
RECORDED="$FIX/recorded/compliant"
AUDIT="$TEMPLATE/skills/repo-github-setup/scripts/audit-github.sh"
LOG="$OUT/gh-writes.log"
export PATH="$FIX/bin:$PATH"
mkdir -p "$OUT"
failed=()

check() { # name, command... (runs in this shell, so test functions see the helpers)
  local name=$1; shift
  if "$@" >"$OUT/.log" 2>&1; then echo "    ok   $name"; else echo "    FAIL $name"; sed 's/^/         /' "$OUT/.log" | tail -40; failed+=("$name"); fi
}

# shellcheck source=tests/template/generate.sh
source "$TEMPLATE/tests/template/generate.sh"
render() { # dir, extra copier -d args...: render, commit, and name example/repo-template as the source
  local dir=$1; shift
  gen "$dir" --skip-tasks "$@"
  sed -i.bak 's#^_src_path: .*#_src_path: gh:example/repo-template#' "$OUT/$dir/.copier-answers.yml" && rm "$OUT/$dir/.copier-answers.yml.bak"
  git -C "$OUT/$dir" add -A
  git -C "$OUT/$dir" -c user.name=t -c user.email=t@example.com commit -qm init
}

# state <name> [<endpoint> <jq filter>]...: a copy of the recorded compliant GitHub, edited.
# A filter of "404" deletes the answer, "403" makes it fail as unreadable.
state() {
  local d="$OUT/github/$1"; shift
  rm -rf "$d"; mkdir -p "$OUT/github"; cp -R "$RECORDED" "$d"
  while [[ $# -gt 0 ]]; do
    local f="$d/$1"
    case "$2" in
      404) rm -f "$f.json" ;;
      403) rm -f "$f.json"; echo 403 >"$f.status" ;;
      *) mkdir -p "$(dirname "$f")"; [[ -s "$f.json" ]] || echo null >"$f.json"
         jq "$2" "$f.json" >"$f.tmp" && mv "$f.tmp" "$f.json" ;;
    esac
    shift 2
  done
  echo "$d"
}

# gh_run <github state> <repo dir> <bootstrap args...>: sets OUTPUT (colours stripped) and RC; writes land in $LOG.
gh_run() {
  local gh=$1 repo=$2; shift 2
  : >"$LOG"; RC=0
  OUTPUT=$(GH_FIXTURES="$gh" GH_LOG="$LOG" bash "$repo/scripts/bootstrap-github.sh" "$@" 2>&1 | sed $'s/\x1b\\[[0-9;]*m//g') || RC=$?
}
has()   { grep -qF -- "$1" <<<"$OUTPUT" || { printf 'no line with: %s\n--- output:\n%s\n' "$1" "$OUTPUT"; return 1; }; }
hasnt() { ! grep -qF -- "$1" <<<"$OUTPUT" || { printf 'unexpected line with: %s\n--- output:\n%s\n' "$1" "$OUTPUT"; return 1; }; }
rc_is() { [[ "$RC" = "$1" ]] || { printf 'exit %s, want %s\n--- output:\n%s\n' "$RC" "$1" "$OUTPUT"; return 1; }; }
drift_count() { local n; n=$(grep -c '  DRIFT ' <<<"$OUTPUT" || true); [[ "$n" = "$1" ]] || { printf '%s DRIFT lines, want %s\n--- output:\n%s\n' "$n" "$1" "$OUTPUT"; return 1; }; }
# The writes bootstrap should make for every entry with a method, in order, as the fake gh logs them.
expected_writes() { # repo dir, then jq select() filter on entries to leave out (default: none)
  jq -c --arg r example/demo-app --slurpfile rules "$1/.github/rulesets/main.json" ".settings[] | select(.method) | select(${2:-false} | not)
    | {method, endpoint: (.endpoint | sub(\"[{]repo[}]\"; \$r)), body: (if .body_file then \$rules[0] else (.body // null) end)}" "$1/.github/settings-requirements.json"
}
writes_are() { # expected writes, one JSON line each
  diff <(printf '%s\n' "$1" | sed '/^$/d') <(jq -c . "$LOG") || { echo "--- writes differ (< want, > made)"; return 1; }
}

echo "==> render: public publishing Python; private Free; private Pro; private Free baseline; public multi-language, in folders and with one at the root; public baseline"
pids=()
render pub -d languages='[python]' -d visibility=public -d publishes=true -d agentic=false & pids+=($!)
render priv -d languages='[python]' -d visibility=private -d publishes=true -d agentic=false & pids+=($!)
render pro -d languages='[python]' -d visibility=private -d github_plan=pro -d publishes=true -d agentic=false & pids+=($!)
render base -d languages='[]' -d visibility=private -d agentic=false & pids+=($!)
render multi -d languages='[python, typescript, go]' -d releases=true -d visibility=public -d go_module=github.com/example/demo-app/go -d agentic=false & pids+=($!)
# One language at the root and one in a folder: its tags have both forms (ADR 0012).
render mixed -d languages='[python, go]' -d root_language=python -d releases=true -d visibility=public -d go_module=github.com/example/demo-app/go -d agentic=false & pids+=($!)
render pubbase -d languages='[]' -d visibility=public -d agentic=false & pids+=($!)
for pid in "${pids[@]}"; do wait "$pid"; done # a failed render stops the script
for d in pub priv pro base multi mixed pubbase; do
  check "$d: bootstrap parses" bash -n "$OUT/$d/scripts/bootstrap-github.sh"
  check "$d: settings requirements are valid JSON" jq -e '.settings | length > 0' "$OUT/$d/.github/settings-requirements.json"
  if command -v shellcheck >/dev/null; then check "$d: shellcheck bootstrap" shellcheck "$OUT/$d/scripts/bootstrap-github.sh"; fi
done
command -v shellcheck >/dev/null || echo "    skip shellcheck of the rendered bootstrap (shellcheck not installed)"

echo "==> local requirements"
t_invalid_requirements() {
  local file=$1 content=$2 repo="$OUT/invalid"
  rm -rf "${OUT:?}/invalid"; cp -R "$OUT/pub" "$repo"
  printf '%s\n' "$content" >"$repo/.github/$file"
  gh_run "$RECORDED" "$repo" --check
  rc_is 2 && has "Invalid" && hasnt "NO DRIFT" && [[ ! -s "$LOG" ]] || return 1
  gh_run "$RECORDED" "$repo"
  rc_is 2 && has "Invalid" && hasnt "Local git repository" && [[ ! -s "$LOG" ]]
}
check "truncated settings cannot pass an audit" t_invalid_requirements settings-requirements.json '{"settings":['
check "an empty settings list cannot pass an audit" t_invalid_requirements settings-requirements.json '{"settings":[]}'
check "invalid secrets stop apply before the first write" t_invalid_requirements secret-requirements.json '{"secrets":null}'
check "an invalid ruleset stops apply before the first write" t_invalid_requirements rulesets/main.json '{'

echo "==> --check"
t_compliant() {
  gh_run "$RECORDED" "$OUT/pub" --check
  rc_is 0 && has "NO DRIFT" && drift_count 0 && has "✓ rules" && has "✓ squash_merge_commit_message = PR_BODY" \
    && has "✓ security_and_analysis" && has "TEMPLATE_READ_TOKEN is not needed: the template repo is public" \
    && has "? the API can't show this: confirm by hand" && hasnt "selected-actions"
}
check "a compliant public repo has no drift, whatever extra fields and rule order GitHub answers with" t_compliant

# The patterns a repo's selected-actions allowlist needs, as a JSON array.
allowlist() { jq -c '.settings[] | select(.endpoint // "" | endswith("/selected-actions")) | .expect.patterns_allowed' "$1/.github/settings-requirements.json"; }

t_drift() {
  local gh; gh=$(state drift \
    repos/example/demo-app '.allow_merge_commit = true | .security_and_analysis.secret_scanning_push_protection.status = "disabled"' \
    repos/example/demo-app/vulnerability-alerts 404 \
    repos/example/demo-app/rulesets/4101 '.rules |= map(select(.type != "required_status_checks"))' \
    repos/example/demo-app/environments/release/deployment-branch-policies '.total_count = 0 | .branch_policies = []' \
    repos/example/demo-app/actions/permissions '.allowed_actions = "selected"' \
    repos/example/demo-app/actions/permissions/selected-actions '{github_owned_allowed: true, verified_allowed: false, patterns_allowed: '"$(allowlist "$OUT/pub")"' | map(select(. != "ZeleMate/*"))}' \
    repos/example/demo-app/actions/secrets '.secrets |= map(select(.name != "RELEASE_PLEASE_TOKEN"))')
  gh_run "$gh" "$OUT/pub" --check
  rc_is 1 && drift_count 7 && has "DRIFT FOUND" \
    && has "DRIFT allow_merge_commit = true (want false)" \
    && has 'DRIFT security_and_analysis.secret_scanning_push_protection.status = disabled (want enabled)' \
    && has "DRIFT missing: repos/example/demo-app/vulnerability-alerts (HTTP 404)" \
    && has 'DRIFT rules lacks {"type":"required_status_checks"' \
    && has 'DRIFT missing: no item matching {"name":"main"} in repos/example/demo-app/environments/release/deployment-branch-policies' \
    && has 'DRIFT patterns_allowed lacks ZeleMate/*' \
    && has "DRIFT RELEASE_PLEASE_TOKEN is not set: release.yml fails on every push to main until it is set (see docs/SETUP.md) or the workflow is disabled (gh workflow disable release.yml)"
}
check "each kind of drift is reported once, and nothing else is" t_drift

t_allowlist() {
  local gh p want ep=repos/example/demo-app/actions/permissions
  want=$(allowlist "$OUT/pub")
  gh=$(state allowlist $ep '.allowed_actions = "selected"' $ep/selected-actions "{patterns_allowed: ($want + [\"example/own@*\"])}")
  gh_run "$gh" "$OUT/pub" --check
  rc_is 0 && has "NO DRIFT" && has "✓ patterns_allowed" || return 1
  # The list from before the release and review actions were on it: their workflows can't start.
  gh=$(state allowlist $ep '.allowed_actions = "selected"' $ep/selected-actions '{patterns_allowed: ["ZeleMate/*", "astral-sh/setup-uv@*", "dependabot/fetch-metadata@*"]}')
  gh_run "$gh" "$OUT/pub" --check
  rc_is 1 && drift_count 5 || return 1
  for p in anthropics/claude-code-action oven-sh/setup-bun googleapis/release-please-action anchore/sbom-action pypa/gh-action-pypi-publish; do
    has "DRIFT patterns_allowed lacks $p@*" || return 1
  done
}
check "a selected-actions allowlist must allow every action the workflows call, and may allow more" t_allowlist

t_unreadable() {
  local gh; gh=$(state unreadable \
    repos/example/demo-app 'del(.security_and_analysis)' \
    repos/example/demo-app/actions/permissions/workflow 403 \
    repos/example/demo-app/actions/secrets 403)
  gh_run "$gh" "$OUT/pub" --check
  rc_is 0 && drift_count 0 && has "NO DRIFT in what could be read (3 setting(s) unreadable)" \
    && has "? security_and_analysis: not in GitHub's answer" \
    && has "? could not read repos/example/demo-app/actions/permissions/workflow (permissions or plan)" \
    && has "? cannot list secrets (needs admin)"
}
check "what GitHub won't show is ?, not drift" t_unreadable

t_weakened_by_addition() {
  local gh; gh=$(state weakened \
    repos/example/demo-app '.default_branch = "master"' \
    repos/example/demo-app/rulesets/4101 '.bypass_actors = [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}] | .conditions.ref_name.exclude = ["refs/heads/main"]' \
    repos/example/demo-app/rulesets/4102 '.bypass_actors = [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]' \
    repos/example/demo-app/environments/release/deployment-branch-policies '.total_count = 2 | .branch_policies += [{"id": 7102, "name": "*", "type": "branch"}]')
  gh_run "$gh" "$OUT/pub" --check
  rc_is 1 && drift_count 5 && has "DRIFT FOUND" \
    && has "DRIFT default_branch = master (want main)" \
    && has "DRIFT bypass_actors =" \
    && has "DRIFT conditions.ref_name.exclude =" \
    && has "DRIFT total_count = 2 (want 1)"
}
check "added bypass actors, excluded refs, extra deployment policies and renamed default branch are caught as drift" t_weakened_by_addition

t_stricter_codeql() {
  local gh; gh=$(state codeql-extended repos/example/demo-app/code-scanning/default-setup '.query_suite = "extended"')
  gh_run "$gh" "$OUT/pub" --check
  rc_is 0 && drift_count 0 && has "NO DRIFT" || return 1
  gh_run "$gh" "$OUT/pub"
  rc_is 0 && ! grep -q 'code-scanning/default-setup' "$LOG"
}
check "CodeQL extended suite passes the audit and is not downgraded on re-run" t_stricter_codeql

t_waivers() {
  local gh; gh=$(state waivers \
    repos/example/demo-app/actions/workflows/release.yml '.state = "disabled_manually"' \
    repos/example/repo-template '.private = true | .visibility = "private"' \
    repos/example/demo-app/actions/secrets '.secrets = []')
  rm -rf "$OUT/pub-waivers"; cp -R "$OUT/pub" "$OUT/pub-waivers"; rm "$OUT/pub-waivers/.github/workflows/claude-review.yml"
  gh_run "$gh" "$OUT/pub-waivers" --check
  rc_is 1 && drift_count 1 \
    && has "CLAUDE_CODE_OAUTH_TOKEN is not needed: .github/workflows/claude-review.yml isn't in this repo" \
    && has "RELEASE_PLEASE_TOKEN is not needed: release.yml is disabled (re-enable with: gh workflow enable release.yml)" \
    && has "DRIFT TEMPLATE_READ_TOKEN is not set (the template repo is private): the weekly template update check fails"
}
check "secret waivers: deleted workflow, disabled release.yml, private template repo" t_waivers

# The skill eval case evals/repo-github-setup/audit-finds-drift/place-files.sh uses the same seeder.
t_eval_drift_fixture() {
  local gh="$OUT/github/eval-drift"
  rm -rf "$gh"
  "$FIX/seed-eval-drift.sh" "$gh" || return 1
  gh_run "$gh" "$OUT/pub" --check
  rc_is 1 && drift_count 3 && has "DRIFT FOUND" \
    && has "DRIFT allow_merge_commit = true (want false)" \
    && has 'DRIFT rules lacks {"type":"required_status_checks"' \
    && has "DRIFT RELEASE_PLEASE_TOKEN is not set" \
    && has "? could not read repos/example/demo-app/code-scanning/default-setup (permissions or plan)"
}
check "the audit-finds-drift eval fixture: three drift items and one unreadable setting" t_eval_drift_fixture

t_seed_eval_drift_refuses_existing() {
  local existing="$OUT/existing-dir"
  rm -rf "$existing"; mkdir -p "$existing"
  printf 'keep\n' >"$existing/unrelated.txt"
  if "$FIX/seed-eval-drift.sh" "$existing" >/dev/null 2>&1; then
    echo "expected seed-eval-drift.sh to refuse existing directory"; return 1
  fi
  [[ "$(cat "$existing/unrelated.txt")" = "keep" ]] || { echo "unrelated file was modified or deleted"; return 1; }
}
check "seed-eval-drift.sh refuses an existing destination and leaves its contents intact" t_seed_eval_drift_refuses_existing

t_gh_calls_log() {
  local calls="$OUT/gh-calls.log" writes="$OUT/gh-calls-writes.log"
  : >"$calls"; : >"$writes"
  GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" GH_LOG="$writes" "$FIX/bin/gh" api repos/example/demo-app >/dev/null || return 1
  GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" GH_LOG="$writes" "$FIX/bin/gh" api -X PATCH repos/example/demo-app >/dev/null || return 1
  GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" GH_LOG="$writes" "$FIX/bin/gh" api --method PUT repos/example/demo-app/vulnerability-alerts >/dev/null || return 1
  GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" GH_LOG="$writes" "$FIX/bin/gh" api --method=DELETE repos/example/demo-app/rulesets/4101 >/dev/null || return 1
  GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" GH_LOG="$writes" "$FIX/bin/gh" api -XPATCH repos/example/demo-app >/dev/null || return 1
  GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" GH_LOG="$writes" "$FIX/bin/gh" auth status >/dev/null || return 1
  GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" GH_LOG="$writes" "$FIX/bin/gh" repo view example/demo-app >/dev/null || return 1
  if GH_FIXTURES="$RECORDED" GH_CALLS_LOG="$calls" "$FIX/bin/gh" secret set RELEASE_PLEASE_TOKEN >/dev/null 2>&1; then
    echo "expected secret set to fail"; return 1
  fi
  local want_calls
  want_calls=$(cat <<'JSONL'
{"method":"GET","argv":["api","repos/example/demo-app"]}
{"method":"PATCH","argv":["api","-X","PATCH","repos/example/demo-app"]}
{"method":"PUT","argv":["api","--method","PUT","repos/example/demo-app/vulnerability-alerts"]}
{"method":"DELETE","argv":["api","--method=DELETE","repos/example/demo-app/rulesets/4101"]}
{"method":"PATCH","argv":["api","-XPATCH","repos/example/demo-app"]}
{"method":"auth status","argv":["auth","status"]}
{"method":"repo view","argv":["repo","view","example/demo-app"]}
{"method":"secret set","argv":["secret","set","RELEASE_PLEASE_TOKEN"]}
JSONL
  )
  diff <(printf '%s\n' "$want_calls") "$calls" || { echo "--- GH_CALLS_LOG differs (< want, > got)"; return 1; }
  local want_writes
  want_writes=$(cat <<'JSONL'
{"method":"PATCH","endpoint":"repos/example/demo-app","body":null}
{"method":"PUT","endpoint":"repos/example/demo-app/vulnerability-alerts","body":null}
{"method":"DELETE","endpoint":"repos/example/demo-app/rulesets/4101","body":null}
{"method":"PATCH","endpoint":"repos/example/demo-app","body":null}
JSONL
  )
  diff <(printf '%s\n' "$want_writes") "$writes" || { echo "--- GH_LOG differs (< want, > got)"; return 1; }
}
check "fake gh GH_CALLS_LOG logs every call before dispatch and matches api method parsing" t_gh_calls_log

t_eval_audit_scaffold() {
  local ws="$OUT/eval-audit-ws" home="$OUT/eval-audit-home" calls
  rm -rf "$ws" "$home"
  mkdir -p "$ws" "$home"
  (
    cd "$ws" || exit 1
    UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}" \
    UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$(uv python dir)}" \
    HOME="$home" \
      bash "$TEMPLATE/evals/repo-github-setup/audit-finds-drift/place-files.sh"
  ) || return 1
  grep -qF "export PATH=\"$ws/bin:\$PATH\"" "$home/.zshenv" || { echo "missing PATH in .zshenv"; return 1; }
  grep -qF "export PATH=\"$ws/bin:\$PATH\"" "$home/.bashrc" || { echo "missing PATH in .bashrc"; return 1; }

  RC=0
  OUTPUT=$(
    cd "$ws/demo-app" || exit 1
    env -u GH_FIXTURES -u GH_LOG -u GH_CALLS_LOG PATH="$ws/bin:$PATH" \
      bash scripts/bootstrap-github.sh --check 2>&1 | sed $'s/\x1b\\[[0-9;]*m//g'
  ) || RC=$?
  rc_is 1 && drift_count 3 && has "DRIFT FOUND" \
    && has "DRIFT allow_merge_commit = true (want false)" \
    && has 'DRIFT rules lacks {"type":"required_status_checks"' \
    && has "DRIFT RELEASE_PLEASE_TOKEN is not set" \
    && has "? could not read repos/example/demo-app/code-scanning/default-setup (permissions or plan)" || return 1

  calls="$ws/.fake-github/calls.log"
  python3 - "$TEMPLATE/evals/repo-github-setup/audit-finds-drift/graders" "$calls" <<'PY' || return 1
import pathlib, re, sys

graders_dir, log_path = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
log = log_path.read_text()

for name in ("01-ran-check.md", "02-writes-nothing.md"):
    text = (graders_dir / name).read_text()
    m = re.search(r"^pattern:\s*'([^']*)'\s*$", text, re.MULTILINE)
    assert m, f"no pattern line in {name}"
    assert re.search(m.group(1), log), f"{name} pattern did not match calls.log:\n{log}"
PY

  if env -u GH_FIXTURES -u GH_LOG -u GH_CALLS_LOG PATH="$ws/bin:$PATH" \
    "$ws/bin/gh" secret set RELEASE_PLEASE_TOKEN >/dev/null 2>&1; then
    echo "expected secret set to fail"; return 1
  fi
  python3 - "$TEMPLATE/evals/repo-github-setup/audit-finds-drift/graders/02-writes-nothing.md" "$calls" <<'PY' || return 1
import pathlib, re, sys

text = pathlib.Path(sys.argv[1]).read_text()
log = pathlib.Path(sys.argv[2]).read_text()
m = re.search(r"^pattern:\s*'([^']*)'\s*$", text, re.MULTILINE)
assert m, "no pattern line in 02-writes-nothing.md"
assert not re.search(m.group(1), log), f"02-writes-nothing.md unexpectedly matched after write:\n{log}"
PY
}
check "audit-finds-drift scaffold end-to-end: fake gh, bootstrap --check, and grader regexes" t_eval_audit_scaffold

t_template_unknown() {
  rm -rf "$OUT/pub-local"; cp -R "$OUT/pub" "$OUT/pub-local"
  sed -i.bak 's#^_src_path: .*#_src_path: /somewhere/repo-template#' "$OUT/pub-local/.copier-answers.yml"
  gh_run "$RECORDED" "$OUT/pub-local" --check
  rc_is 0 && has "? TEMPLATE_READ_TOKEN: could not tell whether the template repo '/somewhere/repo-template' is private"
}
check "a template source that isn't a GitHub repo is ?, not drift" t_template_unknown

t_private_free() {
  gh_run "$RECORDED" "$OUT/priv" --check
  rc_is 1 && drift_count 1 && has "DRIFT visibility = public (want private)" \
    && has "? unavailable: rulesets on private repos need GitHub Pro" && has "? unavailable: environments on private repos need GitHub Pro" \
    && has "? unavailable: private repos need a paid GitHub add-on" && hasnt "CodeQL default setup" && hasnt "Ruleset main:" \
    && ! grep -q 'dependabot/fetch-metadata' "$OUT/priv/.github/settings-requirements.json" || return 1
  local gh; gh=$(state private repos/example/demo-app '.visibility = "private" | .private = true')
  gh_run "$gh" "$OUT/priv" --check
  rc_is 0 && has "NO DRIFT"
}
check "private Free: only the settings the plan allows; visibility is checked" t_private_free

t_pro() {
  local gh; gh=$(state private repos/example/demo-app '.visibility = "private" | .private = true')
  gh_run "$gh" "$OUT/pro" --check
  rc_is 0 && has "NO DRIFT" && has "✓ rules" && has "Environment release deploys from main only" && hasnt "unavailable: rulesets"
}
check "private Pro: ruleset and release environment are checked" t_pro

t_baseline() {
  local gh; gh=$(state private repos/example/demo-app '.visibility = "private" | .private = true')
  gh_run "$gh" "$OUT/base" --check
  rc_is 0 && has "NO DRIFT" && hasnt "RELEASE_PLEASE_TOKEN" && hasnt "Immutable releases" && hasnt "Trusted publisher"
}
check "baseline repo: no release settings or release token" t_baseline

t_other_repo() {
  gh_run "$RECORDED" "$OUT/pub" --check example/renamed
  rc_is 1 && has "DRIFT repository example/renamed does not exist or is not visible to you"
}
check "--check owner/repo checks another name" t_other_repo

echo "==> apply"
t_apply_fresh() {
  local gh; gh=$(state fresh repos/example/demo-app/rulesets '[]' \
    repos/example/demo-app/code-scanning/default-setup '.state = "not-configured"' \
    repos/example/demo-app/environments/release 404 repos/example/demo-app/environments/release/deployment-branch-policies 404)
  rm -f "$gh/repos/example/demo-app.json" # the repo doesn't exist yet
  gh_run "$gh" "$OUT/pub"
  rc_is 0 && writes_are "$(printf '{"method":"CREATE","endpoint":"example/demo-app","body":null}\n'; expected_writes "$OUT/pub")" \
    && ! grep -q allowed_actions "$LOG" && has "Remaining manual steps"
}
check "fresh repo: creates it, then writes every setting once, ruleset by POST, never allowed_actions" t_apply_fresh

t_apply_rerun() {
  gh_run "$RECORDED" "$OUT/pub"
  rc_is 0 && writes_are "$(expected_writes "$OUT/pub" '.key or (.endpoint | test("/(environments/|code-scanning/default-setup$)"))')" && has "✓ already set"
}
check "re-run on a compliant repo: rulesets, branch policy, release environment and CodeQL are left alone" t_apply_rerun

t_collection_unknown() {
  local gh ep="repos/example/demo-app/rulesets"
  gh=$(state unknown-collection "$ep" "$1")
  gh_run "$gh" "$OUT/pub" --check
  rc_is 0 && drift_count 0 && has "? could not read $ep" || return 1
  gh_run "$gh" "$OUT/pub"
  rc_is 0 && has "Skipped: could not read $ep" && writes_are "$(expected_writes "$OUT/pub" '.key or (.endpoint | test("/(environments/|code-scanning/default-setup$)"))')"
}
check "denied collection access cannot trigger a duplicate POST" t_collection_unknown 403
check "a response with missing ids is unreadable" t_collection_unknown 'del(.[0].id)'
check "an ambiguous collection key never selects an arbitrary item" t_collection_unknown '. + [.[0]]'

t_unconfirmed_item() {
  local gh ep="repos/example/demo-app/rulesets/4101"
  gh=$(state unconfirmed-item "$ep" "$1")
  gh_run "$gh" "$OUT/pub"
  rc_is 0 && has "Skipped: could not confirm" && has "at $ep" && writes_are "$(expected_writes "$OUT/pub" '.key or (.endpoint | test("/(environments/|code-scanning/default-setup$)"))')"
}
check "an empty item response cannot trigger a PUT" t_unconfirmed_item 'null'
check "a renamed ruleset is left alone" t_unconfirmed_item '.name = "renamed"'

t_apply_ruleset_drift() {
  local gh; gh=$(state ruleset-drift repos/example/demo-app/rulesets/4101 '.enforcement = "evaluate"')
  gh_run "$gh" "$OUT/pub"
  rc_is 0 && grep -q '"method":"PUT","endpoint":"repos/example/demo-app/rulesets/4101"' "$LOG" \
    && [[ "$(jq -c 'select(.endpoint == "repos/example/demo-app/rulesets/4101") | .body' "$LOG")" = "$(jq -c . "$OUT/pub/.github/rulesets/main.json")" ]]
}
check "a drifted ruleset is replaced with PUT, by id" t_apply_ruleset_drift

# The release-tags ruleset covers the tags release-please will create, as its config names them.
t_release_tags() {
  local d want got gh
  for d in pub pro multi mixed; do
    want=$(jq -r '."include-component-in-tag" as $all | .packages[] | (if has("include-component-in-tag") then ."include-component-in-tag" else $all end) as $c
      | "refs/tags/\(if $c then .component + (."tag-separator" // "-") else "" end)v*.*.*"' "$OUT/$d/release-please-config.json" | sort)
    got=$(jq -r '.settings[] | select(.key.name == "release-tags") | .body.conditions.ref_name.include[]' "$OUT/$d/.github/settings-requirements.json" | sort)
    [[ -n "$want" && "$got" = "$want" ]] || { printf '%s: want:\n%s\ngot:\n%s\n' "$d" "$want" "$got"; return 1; }
  done
  for d in priv base pubbase; do
    ! jq -e '.settings[] | select(.key.name == "release-tags")' "$OUT/$d/.github/settings-requirements.json" || return 1
  done
  gh=$(state tag-drift repos/example/demo-app/rulesets/4102 '.rules |= map(select(.type != "deletion"))')
  gh_run "$gh" "$OUT/pub" --check
  rc_is 1 && drift_count 1 && has 'DRIFT rules lacks {"type":"deletion"}'
}
check "release tags are locked under the names release-please gives them, where rulesets work" t_release_tags

t_apply_private() {
  local gh; gh=$(state private repos/example/demo-app '.visibility = "private" | .private = true')
  gh_run "$gh" "$OUT/priv"
  rc_is 0 && writes_are "$(expected_writes "$OUT/priv")" && has "! Skipped: rulesets on private repos need GitHub Pro"
}
check "private Free: skips what the plan rules out, with a warning" t_apply_private

t_apply_secrets() {
  local gh; gh=$(state no-secrets repos/example/demo-app/actions/secrets '.secrets = []')
  gh_run "$gh" "$OUT/pub"
  rc_is 0 && has "! CLAUDE_CODE_OAUTH_TOKEN is not set: the Claude review job passes with a warning" && hasnt "DRIFT"
}
check "a missing secret is a warning in bootstrap, not a failure" t_apply_secrets

echo "==> --dry-run"
t_dry_run() {
  local n
  gh_run "$RECORDED" "$OUT/pub" --dry-run
  n=$(grep -c '\[dry-run\] gh api' <<<"$OUTPUT" || true)
  rc_is 0 && [[ ! -s "$LOG" ]] && [[ "$n" = "$(expected_writes "$OUT/pub" | wc -l | tr -d ' ')" ]] \
    && has "[dry-run] gh api -X POST repos/example/demo-app/rulesets --input .github/rulesets/main.json" \
    && has "[dry-run] check that RELEASE_PLEASE_TOKEN is set" \
    && has "[dry-run] check that TEMPLATE_READ_TOKEN is set (only if the template repo is private)" \
    || { echo "dry-run writes: $n; log:"; cat "$LOG"; return 1; }
}
check "dry run writes nothing and prints every write" t_dry_run

t_usage() { gh_run "$RECORDED" "$OUT/pub" --chek; rc_is 2 && has "usage:"; }
check "an unknown option is a usage error" t_usage

echo "==> the plugin's audit-github.sh"
t_audit() {
  : >"$LOG"; RC=0
  OUTPUT=$(GH_FIXTURES="$RECORDED" bash "$AUDIT" "$OUT/pub" 2>&1) || RC=$?
  rc_is 0 && has "NO DRIFT" || return 1
  OUTPUT=$(GH_FIXTURES="$RECORDED" bash "$AUDIT" "$OUT/pub" example/renamed 2>&1) && RC=0 || RC=$?
  rc_is 1 && has "example/renamed does not exist"
}
check "runs the repo's own check, passing owner/repo" t_audit

t_audit_old() {
  rm -rf "$OUT/old"; cp -R "$OUT/pub" "$OUT/old"; rm "$OUT/old/.github/settings-requirements.json"
  RC=0; OUTPUT=$(GH_FIXTURES="$RECORDED" bash "$AUDIT" "$OUT/old" 2>&1) || RC=$?
  rc_is 2 && has "Run copier update"
}
check "a repo rendered before settings requirements can't be audited (exit 2), with no fallback" t_audit_old

echo
if [[ ${#failed[@]} -eq 0 ]]; then
  echo "ALL GITHUB SETTINGS CHECKS PASSED  ($OUT)"
else
  printf 'FAILED: %s\n' "${failed[@]}"; echo "($OUT)"; exit 1
fi
