#!/usr/bin/env bash
# Generate the template for several answer sets and check the output.
#   ./scripts/test-template.sh [outdir]
#   JOBS=<n>   how many answer sets to generate and verify at once (default 4)
# Every answer set goes through skills/repo-new/scripts/verify-generated.sh, the same checker the skills
# run on a real repo; this script adds only the assertions about the template itself.
# Needs: uv, pnpm, node, git, jq; cargo and go optional (Rust and Go checks are skipped without them);
# actionlint, zizmor, osv-scanner, golangci-lint and shellcheck optional.
set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$(mktemp -d)}"
JOBS="${JOBS:-4}"
[[ $JOBS =~ ^[1-9][0-9]*$ ]] || { echo "JOBS must be a whole number of at least 1, not '$JOBS'" >&2; exit 2; }
VERIFY="$TEMPLATE/skills/repo-new/scripts/verify-generated.sh"
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
failed=() # answer sets and template assertions that failed

# pre-commit and Semgrep run from the central workflow repo's tool lock, at the SHA the template pins.
# CENTRAL_DIR=<local clone> skips the download (for testing an unreleased central change).
"$TEMPLATE/scripts/check-central-pins.sh"
CENTRAL_SHA=$("$TEMPLATE/scripts/check-central-pins.sh" --sha)
CENTRAL_REPO=$("$TEMPLATE/scripts/check-central-pins.sh" --repo)
if [[ -z "${CENTRAL_DIR:-}" ]]; then
  CENTRAL_DIR="$OUT/.central"
  if [[ "$(git -C "$CENTRAL_DIR" rev-parse HEAD 2>/dev/null)" != "$CENTRAL_SHA" ]]; then
    rm -rf "$CENTRAL_DIR"; git init -q "$CENTRAL_DIR"
    git -C "$CENTRAL_DIR" fetch -q --depth 1 "https://github.com/$CENTRAL_REPO.git" "$CENTRAL_SHA"
    git -C "$CENTRAL_DIR" checkout -q FETCH_HEAD
  fi
fi
CENTRAL_DIR=$(cd "$CENTRAL_DIR" && pwd)
export CENTRAL_DIR

check() { # name, command... (an assertion about the template, beyond what verify checks)
  local name=$1; shift
  if "$@" >"$OUT/.log" 2>&1; then echo "    ok   $name"; else echo "    FAIL $name"; sed 's/^/         /' "$OUT/.log" | tail -25; failed+=("$name"); fi
}

# shellcheck source=tests/template/runner.sh
source "$TEMPLATE/tests/template/runner.sh"
GO_NEWEST=$(jq -er .go.newest "$TEMPLATE/includes/languages.json")

# ANSWER_SETS: name, update (also test copier update from the previous release) or -, Copier args.

answer_set py         update  -d languages='[python]' -d ai_reviewers='[claude, coderabbit]' -d visibility=public -d agentic=true -d publishes=true
answer_set ts         -       -d languages='[typescript]' -d visibility=private -d agentic=false
answer_set ts-eslint  -       -d languages='[typescript]' -d quiet=true -d ts_linter=eslint -d node_version=24 -d agentic=false
answer_set rs         -       -d languages='[rust]' -d visibility=public -d publishes=true -d agentic=false
answer_set go         -       -d languages='[go]' -d visibility=public -d publishes=true -d agentic=false
# The floor at the newest Go, so CI has one leg.
answer_set go-priv    -       -d languages='[go]' -d visibility=private -d agentic=true -d go_version="$GO_NEWEST"
# ts_linter is spelled out because an update keeps the recorded answer: v1.3.1 and older default to eslint.
answer_set multi      update  -d languages='[python, typescript, rust, go]' -d ts_linter=oxlint -d visibility=private -d agentic=true -d github_plan=pro -d python_type_checker=mypy -d quality_platform=sonarqube-cloud -d publishes=true
# One language at the root and another in a folder: what a repo looks like once it has grown (ADR 0012).
answer_set root-ts    -       -d languages='[typescript, rust]' -d root_language=typescript -d releases=true -d visibility=public -d agentic=false
answer_set root-go    -       -d languages='[python, go]' -d root_language=go -d visibility=public -d agentic=false -d publishes=true
answer_set base-pub   update  -d languages='[]' -d ai_reviewers='[claude, coderabbit]' -d visibility=public -d agentic=true -d extra_ecosystems='[bun, docker]'
answer_set base-priv  -       -d languages='[]' -d quiet=true -d visibility=private -d agentic=false -d ai_reviewers='[]' -d extra_ecosystems='[pip, npm, cargo, gomod]'
# One extra ecosystem that collides with a managed one (uv) and one that doesn't (docker).
answer_set py-extra   -       -d languages='[python]' -d agentic=false -d extra_ecosystems='[uv, docker]'
# A repo name with capitals and an underscore, and a capped Python range.
answer_set cased      -       -d project_name=LegalQA_v2 -d languages='[python]' -d agentic=false -d visibility=public -d license=Apache-2.0 -d python_version=3.11 -d python_max_version=3.12

at() { # answer set: its directory. A name the table doesn't declare stops the whole script, even from
  # inside $(...), so an assertion about a renamed or dropped set can't pass by finding nothing.
  local s; for s in "${SETS[@]}"; do [[ $s != "$1" ]] || { printf '%s\n' "$OUT/$1"; return; }; done
  echo "test-template.sh: no answer set '$1' in ANSWER_SETS" >&2; kill "$$"; exit 2
}

# shellcheck source=tests/template/generate.sh
source "$TEMPLATE/tests/template/generate.sh"
ran() { # answer set, check lines...: verify ran each language-profile check and it passed (not skipped)
  local log; log="$(at "$1").verify.log"; shift
  for line; do grep -qF "    ok   $line" "$log" || { echo "verify didn't pass: $line"; return 1; }; done
}

generate_and_verify() {
  local name=${SETS[$1]} rc=0
  args_of "$1"
  echo "==> $name: ${args[*]}"
  gen "$name" "${args[@]}" || { echo "$name was not generated"; return 3; }
  bash "$VERIFY" "$OUT/$name" >"$OUT/$name.verify.log" 2>&1 || rc=$?
  cat "$OUT/$name.verify.log"
  return "$rc"
}

parallel generate_and_verify "${!SETS[@]}"

echo "==> template assertions"
# Read-only checks use the same locked YAML parser as the central workflow.
test_python=(uv run --locked --no-build --project "$CENTRAL_DIR/tools" python)
check "coverage checker detects gaps" "${test_python[@]}" "$TEMPLATE/tests/template/test_coverage.py"
check "an update never moves a language" "${test_python[@]}" "$TEMPLATE/tests/template/check_root_language.py"
check "answer sets cover the template" "${test_python[@]}" "$TEMPLATE/tests/template/check_coverage.py" "$OUT" "${SETS[@]}"
for s in "${SETS[@]}"; do
  check "$s: rendered files" "${test_python[@]}" "$TEMPLATE/tests/template/check_rendered.py" "$(at "$s")"
done

# These checks cover specific branches of the answer table independently of the recorded answers.
check "ts: Oxlint is the default" test -f "$(at ts)/.oxlintrc.json"
check "ts-eslint: selects ESLint" test -f "$(at ts-eslint)/eslint.config.js"
check "go-priv: version floor is the newest known version" grep -Eq "^go_version: '?$GO_NEWEST'?$" "$(at go-priv)/.copier-answers.yml"
check "base-pub: extra ecosystems" grep -q 'package-ecosystem: bun' "$(at base-pub)/.github/dependabot.yml"
check "py-extra: extra ecosystem alongside uv" grep -q 'package-ecosystem: docker' "$(at py-extra)/.github/dependabot.yml"
check "rs: public crate" test -f "$(at rs)/CODE_OF_CONDUCT.md"
check "multi: proprietary crate" grep -qx 'license: Proprietary' "$(at multi)/.copier-answers.yml"

check "py: verify ran the profile's Python checks" ran py "typecheck: uv run pyright -p pyproject.toml" "test: uv run pytest --cov" "build: uv build"
check "ts: verify ran the profile's TypeScript checks" ran ts "format: pnpm run format:check" "lint: pnpm run lint" "test: pnpm run test:coverage"

# The starter files are clean, so a config that stopped being type-aware would still pass verify.
TYPE_AWARE_PROBE='async function work(): Promise<void> { await Promise.resolve(); }
export function run(): void { work(); }'

# Hooks skipped by both the verifier and the central repo-lint job need explicit probes.
hook() (
  cd "$1" && git add -A &&
    uv run --locked --no-build --project "$CENTRAL_DIR/tools" pre-commit run "$2" --all-files
)
type_aware() (
  local out rc=0
  cd "$1" || return 1
  out=$(pnpm run lint 2>&1) || rc=$?
  echo "$out"
  [[ $rc != 0 && $out == *no-floating-promises* ]]
)
prettier() {
  local rc=0
  hook "$1" prettier || rc=$?  # pre-commit exits 1 when it reformats the probe
  [[ $rc = 1 ]] && grep -qx 'export const probe = 1;' "$2"
}
for s in ts ts-eslint multi root-ts; do
  dir="$(at "$s")"; [[ -f "$dir/package.json" ]] || dir="$dir/typescript"
  printf '%s\n' "$TYPE_AWARE_PROBE" > "$dir/src/probe.ts"
  check "$s: lint rejects a floating promise (a type-aware rule)" type_aware "$dir"
  rm -f "$dir/src/probe.ts"
  printf 'export const probe   =  1\n' > "$dir/src/fmt-probe.ts"
  check "$s: the prettier hook formats a TypeScript file" prettier "$(at "$s")" "$dir/src/fmt-probe.ts"
  rm -f "$dir/src/fmt-probe.ts"; git -C "$dir" rm -q --cached --ignore-unmatch src/fmt-probe.ts
done

if command -v golangci-lint >/dev/null; then
  check "go: the golangci-lint-fmt hook runs" hook "$(at go)" golangci-lint-fmt
else
  echo "    skip the golangci-lint-fmt hook (golangci-lint not installed)"
fi
go_major() (
  local rc=0
  cd "$OUT/go-major" || return 1
  printf '{\n  ".": "%s"\n}\n' "$1" > .release-please-manifest.json || return 1
  sed -i.bak -E "1s|^module .*|module github.com/example/demo-app$2|" go.mod && rm go.mod.bak || return 1
  sh scripts/go-major-version.sh || rc=$?
  [[ $rc = "$3" ]]
)
rm -rf "${OUT:?}/go-major"; cp -R "$(at go)" "$OUT/go-major"
for row in "2.0.0||1" "2.0.0|/v2|0" "1.4.0|/v2|0" "3.0.0|/v2|1"; do
  IFS='|' read -r ver suffix want <<<"$row"
  check "go-major-version: $ver with module suffix '${suffix:-none}' exits $want" go_major "$ver" "$suffix" "$want"
done

check "ci-local.yml survives a successful recopy" recopy_local "$(at py-extra)"

cased() (
  cd "$1" &&
    grep -qx 'REPO="LegalQA_v2"' scripts/bootstrap-github.sh &&
    grep -q 'example/LegalQA_v2/security' .github/ISSUE_TEMPLATE/config.yml &&
    grep -qx 'name = "legalqa-v2"' pyproject.toml &&
    grep -qx 'requires-python = ">=3.11,<3.13"' pyproject.toml &&
    grep -Fq '["3.11", "3.12"]' .github/workflows/ci.yml
)
check "cased: GitHub name, lowercase slug and Python cap" cased "$(at cased)"
gitignore() (
  local rc=0
  cd "$1" || return 1
  [[ $(tail -n 1 .gitignore) == '!.copier/.python-version' ]] || return 1
  printf '.python-version\n' | cat - .gitignore > .gi && mv .gi .gitignore || return 1
  git check-ignore -q .copier/.python-version || rc=$?
  [[ $rc = 1 ]]
)
check "gitignore re-includes the CI tools' .python-version last" gitignore "$(at cased)"

# shellcheck disable=SC2016 # GitHub's expression
EVAL_KEY="\${{ github.event_name != 'pull_request' && secrets.EVAL_ANTHROPIC_API_KEY || '' }}"
# shellcheck disable=SC2016 # $1 and $2 belong to the inner sh
check "evals: a pull request never gets the model API key" sh -c '[ "$(grep -c "secrets\." "$1")" = 1 ] && grep -qF "ANTHROPIC_API_KEY: $2" "$1"' _ "$(at py)/.github/workflows/evals.yml" "$EVAL_KEY"

if command -v shellcheck >/dev/null; then
  for s in "${SETS[@]}"; do
    dir="$(at "$s")"
    check "$s: shellcheck shipped scripts" shellcheck "$dir"/scripts/*.sh "$dir"/.claude/hooks/*.sh
  done
else
  echo "    skip shellcheck of the shipped scripts (shellcheck not installed)"
fi
# Free-text answers are data: quotes, backslashes, backticks and $( ) in them must reach the generated
# files as written, never end a string early, and never run when bootstrap starts.
echo "==> answers are data"
# shellcheck disable=SC2016 # text, never expanded
AWKWARD_DESC='Ada'\''s "quoted" tool: `touch pwned` & $(touch pwned) \ # é'
AWKWARD_AUTHOR='Ada "Al" O'\''Neil \ Ünal'
awkward() { # dir, extra copier args...: render without the lock steps; fails if Copier refuses an answer
  local dir=$1; shift
  rm -rf "${OUT:?}/$dir"
  "$TEMPLATE/scripts/dev-tool.sh" copier copy --trust --defaults --quiet --skip-tasks --vcs-ref HEAD -d project_name='"Demo" App' \
    -d project_slug=demo-app -d repo_name=demo-app -d author_name="$AWKWARD_AUTHOR" -d author_email="test@example.com" -d github_owner=example \
    -d languages='[python, typescript, rust, go]' -d visibility=public "$@" "$TEMPLATE" "$OUT/$dir"
}

check "awkward: renders" awkward awkward -d description="$AWKWARD_DESC"
check "awkward: quotes, backslashes and backticks arrive as written" "${test_python[@]}" \
  "$TEMPLATE/tests/template/check_answers.py" "$OUT/awkward" "$AWKWARD_DESC" "$AWKWARD_AUTHOR"
if command -v shellcheck >/dev/null; then
  check "awkward: shellcheck finds nothing in the bootstrap script" shellcheck "$OUT/awkward/scripts/bootstrap-github.sh"
fi
# Answers that would break a file, a path or a command are refused by name. In parallel: one Copier run each.
REFUSED=('project_name=back\slash' 'project_name=a """ b' 'project_slug=café' 'project_slug=-demo' 'package_name=3d_tool' 'author_email=not-an-address'
  'root_language=ruby' 'github_owner=bad owner"' 'github_owner=-dash' 'go_module=github.com/example/demo"app' 'rust_toolchain=1.99"')

refused() {
  local answer=${REFUSED[$1]} out rc=0
  out=$(awkward "refused-$1" -d "$answer" 2>&1) || rc=$?
  [[ $rc != 0 && $out == *"question '${answer%%=*}'"* ]] || { echo "$answer: rc=$rc: $out"; return 1; }
  echo "    ok   refused: $answer"
}
parallel refused "${!REFUSED[@]}"
# copier update from the newest released tag (what generated repos are on) to HEAD, run the way a
# generated repo runs it: with the Copier locked in its own .copier (.github/tools through v2.3.0). With no local edits, the
# updated repo must match a fresh copy with the same answers, apart from lockfiles (written at copy
# time) and _commit. PREV_TAG=<tag> starts from another tag.
OWN_FILES=(); while IFS= read -r f; do OWN_FILES+=("$f"); done < <(sed -n '/^_skip_if_exists:/,/^$/s/^  - //p' "$TEMPLATE/copier.yml")
not_from_root=$(printf '%s\n' "${OWN_FILES[@]}" | grep -v '^/' || true)
check "write-once files are named from the root (README.md would match every README.md)" test -z "$not_from_root"
OWN_FILES=("${OWN_FILES[@]#/}")
own_files_kept() { # in a repo whose last commit is from before the update
  local changed; changed=$(git diff --name-only HEAD -- "${OWN_FILES[@]}")
  [[ ${#OWN_FILES[@]} -gt 1 && -z $changed ]] || { echo "the update changed the repo's own files: $changed"; return 1; }
}
PREV_TAG="${PREV_TAG:-$(git -C "$TEMPLATE" describe --tags --abbrev=0 2>/dev/null || true)}"

update_from_tag() (
  local name=${SETS[$1]} fresh="fresh-${SETS[$1]}" dir="upd-${SETS[$1]}"
  echo "==> $name: checking update from $PREV_TAG"
  args_of "$1"
  gen "$fresh" "${args[@]}" && REF="$PREV_TAG" gen "$dir" "${args[@]}" &&
    cd "$OUT/$dir" &&
    git add -A && git -c user.name=t -c user.email=t@example.com commit -qm "generated at $PREV_TAG" &&
    update_generated "$dir" &&
    # The repo's own files don't change in an update, so they differ from a fresh copy (ADR 0013).
    own_files_kept && for f in "${OWN_FILES[@]}"; do [[ ! -f $f ]] || cp "$f" "$OUT/$fresh/$f" || return 1; done &&
    find "$OUT/$fresh" . -type d -empty -not -path '*/.git/*' -delete &&
    diff -r -x .git -x .venv -x node_modules -x uv.lock -x pnpm-lock.yaml -x Cargo.lock -x go.sum -x .copier-answers.yml "$OUT/$fresh" . &&
    echo "    ok   $name: copier update from $PREV_TAG matches a fresh copy"
)
if [[ -n "$PREV_TAG" ]]; then
  updates=()
  for i in "${!SETS[@]}"; do
    [[ ${FLAGS[i]} != update ]] || updates+=("$i")
  done
  parallel update_from_tag "${updates[@]}"
else
  echo "==> SKIP copier update cases: no tag reachable from HEAD (fetch tags, or set PREV_TAG)"
fi
# A repo adds a language: its own files and edits survive, no language moves, the new one gets its
# lockfile, and the result passes verify.
echo "==> a repo adds a language"
commit() { git add -A && git -c user.name=t -c user.email=t@example.com commit -qm "$1"; }

grow_baseline() ( # no language -> TypeScript
  gen grow-base -d languages='[]' -d visibility=public -d agentic=false && cd "$OUT/grow-base" &&
    printf '# My own readme\n' > README.md && commit "own readme" || return 1
  update_generated grow-base -d languages='[typescript]' || return 1
  own_files_kept && [[ -f pnpm-lock.yaml ]] && grep -q '^### TypeScript' docs/agent-rules.md && bash "$VERIFY" .
)
grow_language() ( # TypeScript, from <ref> -> TypeScript and Rust, [extra update args...]
  local dir=$1 ref=$2; shift 2
  REF=$ref gen "$dir" -d languages='[typescript]' -d visibility=public -d agentic=false && cd "$OUT/$dir" || return 1
  jq '.keywords = ["mine"]' package.json > .package && mv .package package.json &&
    printf 'export type Mine = "mine";\n' > src/mine.ts && commit "own work" || return 1
  update_generated "$dir" -d languages='[typescript, rust]' "$@" || return 1
  jq -e '.keywords == ["mine"]' package.json && [[ -f src/mine.ts && -f pnpm-lock.yaml && ! -e typescript ]] || { echo "TypeScript moved or lost an edit"; return 1; }
  [[ -f rust/Cargo.toml ]] || { echo "no Rust project"; return 1; }
  ! command -v cargo >/dev/null || [[ -f rust/Cargo.lock ]] || { echo "no rust/Cargo.lock"; return 1; }
  bash "$VERIFY" .
)
refuse_move() ( # a repo with a folder per language: an answer that moves one is refused, and nothing changes
  local dir=$1 out rc=0
  gen "$dir" -d languages='[python, go]' -d visibility=public -d agentic=false && cd "$OUT/$dir" && commit "generated" || return 1
  out=$(update_generated "$dir" -d languages='[go]' -d root_language=go 2>&1) || rc=$?
  [[ $rc != 0 && $out == *"would move go out of 'go'"* && -z $(git status --porcelain) ]] || { echo "not refused: rc=$rc: $out"; return 1; }
  # Without the answer, the language that stays keeps its folder.
  update_generated "$dir" -d languages='[go]' && [[ -f go/go.mod && ! -e go.mod && ! -e python/pyproject.toml ]]
)
remove_language() ( # Python with a release workflow -> no language: nothing of the release setup stays
  gen grow-remove -d languages='[python]' -d publishes=true -d visibility=public && cd "$OUT/grow-remove" && commit "generated" || return 1
  update_generated grow-remove -d languages='[]' || return 1
  [[ ! -e .github/workflows/release.yml && ! -e release-please-config.json ]] && bash "$VERIFY" .
)
growth() {
  local name=$1 rc=0
  case $name in
    base) grow_baseline ;;
    remove) remove_language ;;
    language) grow_language grow-language HEAD ;;
    # v3.0.1 predates root_language and releases. Keep this fixed as PREV_TAG moves: the update
    # infers root_language and keeps the release workflow v3.0.1 wrote for every language repo (ADR 0014).
    from-tag) grow_language grow-from-tag v3.0.1 && [[ -f "$OUT/grow-from-tag/.github/workflows/release.yml" ]] ;;
    # A bracket in the path must not hide the answers the repo was last rendered with.
    move) refuse_move 'grow-[move]' ;;
  esac >"$OUT/grow-$name.log" 2>&1 || rc=$?
  if [[ $rc = 0 ]]; then echo "    ok   grow: $name"; else echo "    FAIL grow: $name"; tail -40 "$OUT/grow-$name.log"; fi
  return "$rc"
}
growths=(base language move remove)
! git -C "$TEMPLATE" show-ref --verify --quiet refs/tags/v3.0.1 || growths+=(from-tag)
parallel growth "${growths[@]}"
# verify-generated.sh is the only checker, so prove it fails when it should: a copy of a baseline
# repo with an unrendered tag and an invalid settings.json must fail, naming both checks.
echo "==> verify-generated.sh fails on a broken repo"
rm -rf "${OUT:?}/broken"; cp -R "$(at base-priv)" "$OUT/broken"
printf '# [[ project_name ]]\n' > "$OUT/broken/NOTES.md"
printf '{\n' > "$OUT/broken/.claude/settings.json"
# ...and, posing as a Python repo, it has no language profiles: verify must not pass it without checks.
sed -i.bak 's/^languages: \[\]$/languages: [python]/' "$OUT/broken/.copier-answers.yml" && rm -f "$OUT/broken/.copier-answers.yml.bak"
rm -f "$OUT/broken/.github/language-profiles.json"

broken_repo() {
  local out rc=0
  out=$(bash "$VERIFY" "$OUT/broken" 2>&1) || rc=$?
  tail -40 <<<"$out"
  [[ $rc = 1 && $out == *"FAIL no unrendered template tags"* && $out == *"FAIL json valid"* && $out == *"FAIL language profiles"* ]]
}
check "exits 1 and names the unrendered tag, the invalid JSON and the missing language profiles" broken_repo
echo
if [[ ${#failed[@]} -eq 0 ]]; then
  echo "ALL CHECKS PASSED  ($OUT)"
else
  printf 'FAILED: %s\n' "${failed[@]}"; echo "($OUT)"; exit 1
fi
