#!/usr/bin/env bash
# Generate the template for several answer sets and check the output.
#   ./scripts/test-template.sh [outdir]
#   JOBS=<n>   how many answer sets to generate and verify at once (default 4)
# Every answer set goes through skills/repo-new/scripts/verify-generated.sh, the same checker the skills
# run on a real repo; this script adds only the assertions about the template itself.
# Needs: uv, pnpm, node, git; cargo and go optional (Rust and Go checks are skipped without them);
# actionlint, zizmor, osv-scanner, golangci-lint and shellcheck optional.
set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$(mktemp -d)}"
JOBS="${JOBS:-4}"
[[ $JOBS =~ ^[1-9][0-9]*$ ]] || { echo "JOBS must be a whole number of at least 1, not '$JOBS'" >&2; exit 2; }
VERIFY="$TEMPLATE/skills/repo-new/scripts/verify-generated.sh"
mkdir -p "$OUT"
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
export CENTRAL_DIR

check() { # name, command... (an assertion about the template, beyond what verify checks)
  local name=$1; shift
  if "$@" >"$OUT/.log" 2>&1; then echo "    ok   $name"; else echo "    FAIL $name"; sed 's/^/         /' "$OUT/.log" | tail -25; failed+=("$name"); fi
}

# The newest known versions (the language profiles in includes/languages.json). The expected CI version lists are
# computed from them and from each answer set's floor, never restated here.
newest() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]]["newest"])' "$TEMPLATE/includes/languages.json" "$1"; }
PY_NEWEST=$(newest python); GO_NEWEST=$(newest go)
ci_versions() { # floor, newest: every minor from the floor up to the newest (the floor alone if it is newer)
  python3 -c 'import sys; major, lo = sys.argv[1].split("."); hi = int(sys.argv[2].split(".")[1]); print("[" + ", ".join(f"\"{major}.{m}\"" for m in range(int(lo), max(int(lo), hi) + 1)) + "]")' "$1" "$2"
}

# The answer sets: one row each, declared here and nowhere else. Columns, separated by spaces:
#   name   its directory under $OUT; the assertions below reach it only through `at <name>`
#   flags  "-", or a comma list of: update (also render it at the previous tag and copier update it to HEAD)
#   args   the copier -d answers on top of gen's shared ones, in shell syntax ($GO_NEWEST expands)
# Lines starting with # are comments. Together the rows must exercise each branch of every question and
# conditional file. A set whose recorded languages answer is [] gets the baseline checks.
ANSWER_SETS=$(cat <<'EOF'
py         update  -d languages='[python]' -d visibility=public -d agentic=true -d publishes=true
ts         -       -d languages='[typescript]' -d visibility=private -d agentic=false
ts-eslint  -       -d languages='[typescript]' -d ts_linter=eslint -d agentic=false
rs         -       -d languages='[rust]' -d visibility=public -d publishes=true -d agentic=false
go         -       -d languages='[go]' -d visibility=public -d publishes=true -d agentic=false
# The floor at the newest Go, so CI has one leg.
go-priv    -       -d languages='[go]' -d visibility=private -d agentic=true -d go_version="$GO_NEWEST"
# ts_linter is spelled out because an update keeps the recorded answer: v1.3.1 and older default to eslint.
multi      update  -d languages='[python, typescript, rust, go]' -d ts_linter=oxlint -d visibility=private -d github_plan=pro -d python_type_checker=mypy -d quality_platform=sonarqube-cloud -d publishes=true
base-pub   update  -d languages='[]' -d visibility=public -d agentic=true -d extra_ecosystems='[bun, docker]'
base-priv  -       -d languages='[]' -d visibility=private -d agentic=false -d ai_reviewers='[]'
# One extra ecosystem that collides with a managed one (uv) and one that doesn't (docker).
py-extra   -       -d languages='[python]' -d agentic=false -d extra_ecosystems='[uv, docker]'
# A repo name with capitals and an underscore, and a capped Python range.
cased      -       -d project_name=LegalQA_v2 -d languages='[python]' -d agentic=false -d visibility=public -d python_version=3.11 -d python_max_version=3.12
EOF
)
SETS=() FLAGS=() ARGS=()
while read -r name flags rest; do
  [[ -z $name || $name == '#'* ]] && continue
  for s in ${SETS[@]+"${SETS[@]}"}; do [[ $s != "$name" ]] || { echo "answer set $name: declared twice" >&2; exit 2; }; done
  for f in ${flags//,/ }; do [[ $f == - || $f == update ]] || { echo "answer set $name: unknown flag '$f'" >&2; exit 2; }; done
  SETS+=("$name"); FLAGS+=("$flags"); ARGS+=("$rest")
done <<<"$ANSWER_SETS"

at() { # answer set: its directory. A name the table doesn't declare stops the whole script, even from
  # inside $(...), so an assertion about a renamed or dropped set can't pass by finding nothing.
  local s; for s in "${SETS[@]}"; do [[ $s != "$1" ]] || { printf '%s\n' "$OUT/$1"; return; }; done
  echo "test-template.sh: no answer set '$1' in ANSWER_SETS" >&2; kill "$$"; exit 2
}
args=()
args_of() { eval "args=(${ARGS[$1]})"; } # row index: that row's -d args into $args
flagged() { [[ ,${FLAGS[$1]}, == *,"$2",* ]]; } # row index, flag

gen() { # dir, extra copier -d args... (REF=<tag> renders that template version instead of HEAD)
  local dir=$1; shift
  rm -rf "${OUT:?}/$dir"
  uvx copier copy --trust --defaults --quiet --vcs-ref "${REF:-HEAD}" \
    -d project_name="Demo App" -d author_name="Test Author" -d author_email="test@example.com" \
    -d github_owner=example "$@" "$TEMPLATE" "$OUT/$dir" >"$OUT/.gen-$dir.log" 2>&1 || { cat "$OUT/.gen-$dir.log"; return 1; }
  git -C "$OUT/$dir" init -q -b main
}
ran() { # answer set, check lines...: verify ran each language-profile check and it passed (not skipped)
  local log; log="$(at "$1").verify.log"; shift
  for line; do grep -qF "    ok   $line" "$log" || { echo "verify didn't pass: $line"; return 1; }; done
}
answer() { # answer set, question: the answer Copier recorded in .copier-answers.yml
  sed -nE "s/^$2: '?([^']*)'?$/\1/p" "$(at "$1")/.copier-answers.yml"
}

# Generate each answer set and run the generated-repo checker on it, $JOBS at a time. Each writes to its own
# directory and logs, printed in the table's order. Exit status: 3 if Copier failed, else verify's own (0, 1 or 2).
generate_and_verify() { # row index
  args_of "$1"
  echo "==> ${SETS[$1]}:$(for a in "${args[@]}"; do [[ $a == -d ]] || printf ' %s' "$a"; done)"
  gen "${SETS[$1]}" "${args[@]}" || return 3
  bash "$VERIFY" "$OUT/${SETS[$1]}" >"$OUT/${SETS[$1]}.verify.log" 2>&1
}
pids=()
for i in "${!SETS[@]}"; do
  # Start row i once row i-JOBS is done: bash 3.2 can't wait for whichever finishes first.
  if [[ $i -ge $JOBS ]]; then wait "${pids[i - JOBS]}" || true; fi
  generate_and_verify "$i" >"$OUT/.set-$i.log" 2>&1 & pids+=($!)
done
for i in "${!SETS[@]}"; do
  rc=0; wait "${pids[i]}" || rc=$?
  cat "$OUT/.set-$i.log"
  if [[ $rc = 3 ]]; then echo "answer set ${SETS[i]} was not generated" >&2; wait; exit 1; fi
  cat "$OUT/${SETS[i]}.verify.log"
  [[ $rc = 0 ]] || failed+=("${SETS[i]} (verify-generated)")
done

# Assertions about the template itself, beyond what verify checks. Every answer set exists by now.
echo "==> template assertions"
check "py: verify ran the profile's Python checks" ran py "typecheck: uv run pyright -p pyproject.toml" "test: uv run pytest --cov" "build: uv build"
check "ts: verify ran the profile's TypeScript checks" ran ts "format: pnpm run format:check" "lint: pnpm run lint" "test: pnpm run test:coverage"
check "ts: lints with type-aware Oxlint by default, and no ESLint" sh -c "cd \"$(at ts)\" && grep -q '\"typeAware\": true' .oxlintrc.json && grep -q '\"oxlint-tsgolint\"' package.json && [ ! -e eslint.config.js ] && ! grep -q eslint package.json"
check "ts-eslint: lints with ESLint, and no Oxlint" sh -c "cd \"$(at ts-eslint)\" && [ -e eslint.config.js ] && [ ! -e .oxlintrc.json ] && ! grep -q oxlint package.json"
# The starter files are clean, so a config that stopped being type-aware would still pass verify.
TYPE_AWARE_PROBE='async function work(): Promise<void> { await Promise.resolve(); }
export function run(): void { work(); }'
for s in ts ts-eslint multi; do
  dir="$(at "$s")"; [[ -f "$dir/package.json" ]] || dir="$dir/typescript"
  printf '%s\n' "$TYPE_AWARE_PROBE" > "$dir/src/probe.ts"
  check "$s: lint rejects a floating promise (a type-aware rule)" sh -c "cd \"$dir\" && out=\$(pnpm run lint 2>&1); rc=\$?; echo \"\$out\"; [ \$rc != 0 ] && echo \"\$out\" | grep -q no-floating-promises"
  rm -f "$dir/src/probe.ts"
  # verify-generated.sh and repo-lint both skip the prettier hook, so its entry is only tested here.
  printf 'export const probe   =  1\n' > "$dir/src/fmt-probe.ts"
  check "$s: the prettier hook formats a TypeScript file" sh -c "cd \"$(at "$s")\" && git add -A && uv run --locked --no-build --project \"$CENTRAL_DIR/tools\" pre-commit run prettier --all-files; grep -qx 'export const probe = 1;' \"$dir/src/fmt-probe.ts\""
  rm -f "$dir/src/fmt-probe.ts"; git -C "$dir" rm -q --cached --ignore-unmatch src/fmt-probe.ts
done

check "go: CI tests the floor ($(answer go go_version)) up to the newest known Go ($GO_NEWEST)" \
  grep -qF "go-versions: '$(ci_versions "$(answer go go_version)" "$GO_NEWEST")'" "$(at go)/.github/workflows/ci.yml"
check "go: release binaries build with the newest known Go" grep -qF "go-version: \"$GO_NEWEST\"" "$(at go)/.github/workflows/release.yml"
check "go: module at the root, root vX.Y.Z tags, 0.x bumps the minor on breaks" sh -c "cd \"$(at go)\" && head -1 go.mod | grep -qx 'module github.com/example/demo-app' && grep -q '\"include-component-in-tag\": false' release-please-config.json && ! grep -q tag-separator release-please-config.json && grep -q '\"bump-minor-pre-major\": true' release-please-config.json"
check "go: public releases attest and warm the proxy" sh -c "f=\"$(at go)/.github/workflows/release.yml\"; grep -q 'uses: actions/attest@' \"\$f\" && grep -q 'Warm the Go module proxy' \"\$f\""
if command -v golangci-lint >/dev/null; then
  # verify-generated.sh and repo-lint both skip this hook, so its entry is only tested here.
  check "go: the golangci-lint-fmt hook runs" sh -c "cd \"$(at go)\" && git add -A && uv run --locked --no-build --project \"$CENTRAL_DIR/tools\" pre-commit run golangci-lint-fmt --all-files"
else
  echo "    skip the golangci-lint-fmt hook (golangci-lint not installed)"
fi
# go-major-version.sh: manifest version, module suffix, expected exit code.
rm -rf "${OUT:?}/go-major"; cp -R "$(at go)" "$OUT/go-major"
for row in "2.0.0||1" "2.0.0|/v2|0" "1.4.0|/v2|0" "3.0.0|/v2|1"; do
  IFS='|' read -r ver suffix want <<<"$row"
  check "go-major-version: $ver with module suffix '${suffix:-none}' exits $want" sh -c "cd \"$OUT/go-major\" && printf '{\\n  \".\": \"%s\"\\n}\\n' '$ver' > .release-please-manifest.json && sed -i.bak -E '1s|^module .*|module github.com/example/demo-app$suffix|' go.mod && rm -f go.mod.bak && sh scripts/go-major-version.sh; [ \$? = $want ]"
done

# shellcheck disable=SC2016 # $1 and $2 belong to the inner sh
check "go-priv: one CI leg; no attestation or proxy warm in a private repo" sh -c 'grep -qF "go-versions: $2" "$1/ci.yml" && ! grep -q "actions/attest@" "$1/release.yml" && ! grep -q "proxy.golang.org" "$1/release.yml"' \
  _ "$(at go-priv)/.github/workflows" "'$(ci_versions "$GO_NEWEST" "$GO_NEWEST")'"

check "multi: the Go module path ends in /go, tagged go/vX.Y.Z" sh -c "cd \"$(at multi)\" && head -1 go/go.mod | grep -qx 'module github.com/example/demo-app/go' && python3 -c 'import json, sys; p = json.load(open(\"release-please-config.json\"))[\"packages\"]; g = p.pop(\"go\"); sys.exit(not (g[\"component\"] == \"go\" and g[\"tag-separator\"] == \"/\" and g[\"bump-minor-pre-major\"] and not any(\"bump-minor-pre-major\" in o or \"tag-separator\" in o for o in p.values())))'"
# A crate with no licence fails cargo deny, so a proprietary one names its licence and deny.toml
# allows it for that crate only. (cargo deny itself runs only where cargo is installed.)
check "multi: the proprietary Rust crate is licensed for cargo deny" sh -c "cd \"$(at multi)/rust\" && grep -qx 'license = \"LicenseRef-Proprietary\"' Cargo.toml && grep -qx 'crate = \"demo-app\"' deny.toml && grep -qx 'allow = \\[\"LicenseRef-Proprietary\"\\]' deny.toml && ! grep -q LicenseRef \"$(at rs)/deny.toml\" \"$(at rs)/Cargo.toml\""

# Baseline repos (ADR 0002): no managed language, so none of the left-out files may render.
for s in "${SETS[@]}"; do
  [[ $(answer "$s" languages) == '[]' ]] || continue
  check "$s: baseline leaves out toolchain, release and ops files" sh -c "cd \"$(at "$s")\" && for f in README.md CONTRIBUTING.md CHANGELOG.md release-please-config.json .release-please-manifest.json .github/workflows/release.yml docs/slo.md docs/dependencies.md docs/runbooks pyproject.toml package.json Cargo.toml go.mod python typescript rust go; do [ ! -e \"\$f\" ] || { echo \"unexpected \$f\"; exit 1; }; done"
  check "$s: baseline keeps the merge gate and local CI" sh -c "cd \"$(at "$s")\" && for f in .github/workflows/ci.yml .github/workflows/ci-local.yml .github/workflows/security.yml .github/dependabot.yml AGENTS.md CLAUDE.md SECURITY.md .pre-commit-config.yaml scripts/bootstrap-github.sh docs/SETUP.md; do [ -e \"\$f\" ] || { echo \"missing \$f\"; exit 1; }; done"
done
# The Code of Conduct, for GitHub's community profile: every open-source repo gets one, baseline or not, and
# reports go through GitHub, never to an email. A proprietary repo gets none and links none.
oss_sets=0 proprietary_sets=0
for s in "${SETS[@]}"; do
  if [[ $(answer "$s" license) == Proprietary ]]; then
    proprietary_sets=$((proprietary_sets + 1))
    check "$s: proprietary, so no Code of Conduct and no link to one" sh -c "cd \"$(at "$s")\" && [ ! -e CODE_OF_CONDUCT.md ] && ! git ls-files -co --exclude-standard -z '*.md' | xargs -0 grep -F CODE_OF_CONDUCT"
  else
    oss_sets=$((oss_sets + 1))
    check "$s: open source, so a Code of Conduct that names @example and reports through GitHub, with no email" sh -c "cd \"$(at "$s")\" && grep -qF 'Contributor Covenant, version 2.1' CODE_OF_CONDUCT.md && grep -qF '[@example](https://github.com/example)' CODE_OF_CONDUCT.md && grep -qF 'Report content' CODE_OF_CONDUCT.md && ! grep -qE '[A-Za-z0-9._-]+@[A-Za-z0-9-]+\.[A-Za-z]' CODE_OF_CONDUCT.md && for f in CONTRIBUTING.md README.md; do [ ! -e \"\$f\" ] || grep -qF '](CODE_OF_CONDUCT.md)' \"\$f\" || { echo \"\$f doesn't link CODE_OF_CONDUCT.md\"; exit 1; }; done"
  fi
done
check "the answer sets include open-source and proprietary repos ($oss_sets and $proprietary_sets)" test "$oss_sets" -gt 0 -a "$proprietary_sets" -gt 0

check "extra ecosystems reach dependabot" sh -c "grep -q 'package-ecosystem: bun' \"$(at base-pub)/.github/dependabot.yml\" && grep -q 'package-ecosystem: docker' \"$(at base-pub)/.github/dependabot.yml\""

# package.json pins @types/node to ^node_version, so only the npm entry holds its majors back.
check "dependabot holds @types/node majors in the npm entry only" python3 -c '
import sys
for path in sys.argv[1:]:
    entries = {}
    for chunk in open(path).read().split("\n  - package-ecosystem: ")[1:]:
        entries.setdefault(chunk.split("\n", 1)[0], []).append(chunk)
    want = "- dependency-name: \"@types/node\"\n        update-types: [\"version-update:semver-major\"]"
    assert len(entries.get("npm", [])) == 1 and want in entries["npm"][0], f"{path}: npm entry lacks the ignore"
    others = [e for e, chunks in entries.items() if e != "npm" for c in chunks if "@types/node" in c]
    assert not others, f"{path}: @types/node ignored in {others}"
' "$(at ts)/.github/dependabot.yml" "$(at multi)/.github/dependabot.yml"

check "no duplicate dependabot entry for a managed ecosystem" sh -c "[ \"\$(grep -c 'directory: /\$' \"$(at py-extra)/.github/dependabot.yml\")\" = 4 ]"
for s in "${SETS[@]}"; do check "$s: dependabot moves the pre-commit hook pins" grep -q 'package-ecosystem: pre-commit' "$(at "$s")/.github/dependabot.yml"; done
check "ci-local.yml is never overwritten" sh -c "cd \"$(at py-extra)\" && echo '# mine' >> .github/workflows/ci-local.yml && git add -A && git -c user.name=t -c user.email=t@example.com commit -qm init && uvx copier recopy --trust --defaults --quiet --vcs-ref HEAD --overwrite . >/dev/null 2>&1; grep -q '# mine' .github/workflows/ci-local.yml"

check "repo_name keeps the GitHub name; slug stays lowercase" sh -c "cd \"$(at cased)\" && grep -qx 'REPO=\"LegalQA_v2\"' scripts/bootstrap-github.sh && grep -q 'example/LegalQA_v2/security' .github/ISSUE_TEMPLATE/config.yml && grep -qx 'name = \"legalqa-v2\"' pyproject.toml"
check "python_max_version caps requires-python and the CI matrix" sh -c "cd \"$(at cased)\" && grep -qx 'requires-python = \">=3.11,<3.13\"' pyproject.toml && grep -q \"python-versions: '\\[\\\"3.11\\\", \\\"3.12\\\"\\]'\" .github/workflows/ci.yml"
check "gitignore re-includes the CI tools' .python-version last" sh -c "cd \"$(at cased)\" && [ \"\$(tail -n 1 .gitignore)\" = '!.github/tools/.python-version' ] && printf '.python-version\n' | cat - .gitignore > .gi && mv .gi .gitignore && ! git check-ignore -q .github/tools/.python-version"
check "nothing under .claude/agents (the eval sandbox blocks it)" sh -c "[ ! -e \"$(at cased)/.claude/agents\" ] && [ ! -e \"$(at py)/.claude/agents\" ]"
check "release.yml requires RELEASE_PLEASE_TOKEN" sh -c "grep -q 'Require RELEASE_PLEASE_TOKEN' \"$(at cased)/.github/workflows/release.yml\" && ! grep -q 'RELEASE_PLEASE_TOKEN || github.token' \"$(at cased)/.github/workflows/release.yml\""
check "release-please bumps uv.lock's own version" sh -c "grep -q \"@.name.value=='legalqa-v2'\" \"$(at cased)/release-please-config.json\" && grep -q \"@.name.value=='demo-app'\" \"$(at multi)/release-please-config.json\" && ! grep -q extra-files \"$(at ts)/release-please-config.json\""
check "releases are drafted, then published after the SBOM is attached" sh -c "grep -q '\"draft\": true' \"$(at py)/release-please-config.json\" && grep -q '\"force-tag-creation\": true' \"$(at py)/release-please-config.json\" && grep -q 'gh release edit \"\$tag\" --draft=false' \"$(at py)/.github/workflows/release.yml\""
# Who holds which credentials. Building runs dependencies' code, so no job that builds may also publish,
# sign or write; and what a publishing job takes must come from a job it waits for.
RELEASE_CHECK='
import json, re, sys, yaml
problems = []
for path in sys.argv[1:]:
    jobs = yaml.safe_load(open(path))["jobs"]
    def say(text): problems.append(f"{path}: {text}")
    def needs(job):
        n = jobs[job].get("needs") or []
        direct = [n] if isinstance(n, str) else n
        return set(direct).union(*(needs(j) for j in direct)) if direct else set()
    def artifacts(job, action):
        return {s["with"]["name"] for s in jobs[job]["steps"] if action in s.get("uses", "")}
    for name, job in jobs.items():
        writes = "write" in job["permissions"].values()
        runs = "\n".join(s.get("run", "") for s in job["steps"])
        builds = re.search(r"\buv (build|run|sync)|\bpnpm\b|\bnpm (pack|install|ci|run)|\bgo (build|run|test|generate)|\bcargo (package|build|test)|\bcargo publish(?!.*--no-verify)", runs)
        if writes and builds: say(f"{name} has write access and runs project code: {builds[0]}")
        if writes and any("sbom-action" in s.get("uses", "") for s in job["steps"]): say(f"{name} has write access and runs the SBOM scanner")
        if name.startswith("build-") and (job["permissions"] != {"contents": "read"} or "environment" in job or "secrets." in json.dumps(job)): say(f"{name} has credentials")
        for a in artifacts(name, "download-artifact"):
            if not any(a in artifacts(j, "upload-artifact") for j in needs(name)): say(f"{name} takes artifact {a} from no job it waits for")
    if jobs["release-please"]["permissions"]: say("release-please needs no GITHUB_TOKEN permissions")
    if "publish-go" in jobs and "publish-go" not in needs("publish-release"): say("the release is published without waiting for the Go binaries")
sys.exit("\n".join(problems) or None)
'
releases=()
for s in "${SETS[@]}"; do [[ ! -e "$(at "$s")/.github/workflows/release.yml" ]] || releases+=("$(at "$s")/.github/workflows/release.yml"); done
check "release.yml: no job both runs project code and holds credentials (${#releases[@]} answer sets)" \
  uv run --locked --no-build --project "$CENTRAL_DIR/tools" python -c "$RELEASE_CHECK" "${releases[@]}"
# shellcheck disable=SC2016 # GitHub's expression
EVAL_KEY="\${{ github.event_name != 'pull_request' && secrets.EVAL_ANTHROPIC_API_KEY || '' }}"
# shellcheck disable=SC2016 # $1 and $2 belong to the inner sh
check "evals: a pull request never gets the model API key" sh -c '[ "$(grep -c "secrets\." "$1")" = 1 ] && grep -qF "ANTHROPIC_API_KEY: $2" "$1"' _ "$(at py)/.github/workflows/evals.yml" "$EVAL_KEY"
check "dependabot automerge takes minor and patch updates only" grep -qF "contains(fromJSON('[\"version-update:semver-minor\", \"version-update:semver-patch\"]'), steps.metadata.outputs.update-type)" "$(at py)/.github/workflows/dependabot-automerge.yml"
check "dependabot automerge leaves claude-code-action to a person" grep -qF "!contains(steps.metadata.outputs.dependency-names, 'anthropics/claude-code-action')" "$(at py)/.github/workflows/dependabot-automerge.yml"
check "claude-code-action has a dependabot group of its own, only with the Claude review" sh -c "grep -q '^      claude-review:' \"$(at py)/.github/dependabot.yml\" && grep -qF 'exclude-patterns: [\"ZeleMate/workflows*\", \"anthropics/claude-code-action*\"]' \"$(at py)/.github/dependabot.yml\" && ! grep -q 'claude' \"$(at base-priv)/.github/dependabot.yml\""
check "dependabot automerge uses a merge method the repo and its rulesets allow" sh -c "f=\"$(at py)/.github/workflows/dependabot-automerge.yml\"; grep -q 'rules/branches/\$BASE' \"\$f\" && grep -q 'gh pr merge --auto \"--\$method\"' \"\$f\" && ! grep -q -- '--squash' \"\$f\""
# The list may be empty; an entry without an ignoreUntil would never be re-checked.
check "TypeScript repos ship an osv-scanner accept list whose entries all expire" sh -c "for f in \"$(at ts)/osv-scanner.toml\" \"$(at multi)/typescript/osv-scanner.toml\"; do [ -f \"\$f\" ] && [ \"\$(grep -c '^\[\[IgnoredVulns\]\]' \"\$f\")\" = \"\$(grep -c '^ignoreUntil = ' \"\$f\")\" ] || exit 1; done; test ! -e \"$(at py)/osv-scanner.toml\""
check "uncapped Python tests the floor ($(answer py python_version)) up to the newest known ($PY_NEWEST)" \
  grep -qF "python-versions: '$(ci_versions "$(answer py python_version)" "$PY_NEWEST")'" "$(at py)/.github/workflows/ci.yml"

# At ShellCheck's default severity: a repo may lint every script it has, the template's included.
if command -v shellcheck >/dev/null; then
  for s in "${SETS[@]}"; do
    check "$s: shellcheck finds nothing in the scripts the template ships" sh -c "cd \"$(at "$s")\" && shellcheck scripts/*.sh .claude/hooks/*.sh"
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
  uvx copier copy --trust --defaults --quiet --skip-tasks --vcs-ref HEAD -d project_name='"Demo" App' \
    -d project_slug=demo-app -d repo_name=demo-app -d author_name="$AWKWARD_AUTHOR" -d author_email="test@example.com" -d github_owner=example \
    -d languages='[python, typescript, rust, go]' -d visibility=public "$@" "$TEMPLATE" "$OUT/$dir"
}
# shellcheck disable=SC2016 # the $DESCRIPTION is for the bash that Python starts
AWKWARD_CHECK='
import ast, json, pathlib, subprocess, sys, tomllib
d, desc, author = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
toml = lambda f: tomllib.loads((d / f).read_text())
py, rs, ts = toml("python/pyproject.toml")["project"], toml("rust/Cargo.toml")["package"], json.loads((d / "typescript/package.json").read_text())
line = next(l for l in (d / "scripts/bootstrap-github.sh").read_text().splitlines() if l.startswith("DESCRIPTION="))
sh = subprocess.run(["bash", "-c", line + "\nprintf %s \"$DESCRIPTION\""], cwd=d, capture_output=True, text=True, check=True).stdout
got = {"pyproject description": (py["description"], desc), "pyproject author": (py["authors"][0]["name"], author),
       "Cargo.toml description": (rs["description"], desc), "package.json description": (ts["description"], desc),
       "package.json author": (ts["author"], author), "bootstrap description": (sh, desc),
       "Python docstring": (ast.get_docstring(ast.parse((d / "python/src/demo_app/__init__.py").read_text())), "\"Demo\" App."),
       "REUSE.toml copyright": (toml("REUSE.toml")["annotations"][0]["SPDX-FileCopyrightText"], author)}
problems = [f"{k}: {have!r}, want {want!r}" for k, (have, want) in got.items() if have != want]
problems += ["the description ran as a command"] if (d / "pwned").exists() else []
sys.exit("\n".join(problems) or None)
'
check "awkward: renders" awkward awkward -d description="$AWKWARD_DESC"
check "awkward: quotes, backslashes and backticks arrive as written" uv run --no-project --python '>=3.11' python -c "$AWKWARD_CHECK" "$OUT/awkward" "$AWKWARD_DESC" "$AWKWARD_AUTHOR"
if command -v shellcheck >/dev/null; then
  check "awkward: shellcheck finds nothing in the bootstrap script" shellcheck "$OUT/awkward/scripts/bootstrap-github.sh"
fi
# Answers that would break a file, a path or a command are refused by name. In parallel: one Copier run each.
REFUSED=('project_name=back\slash' 'project_name=a """ b' 'project_slug=café' 'project_slug=-demo' 'package_name=3d_tool' 'author_email=not-an-address'
  'github_owner=bad owner"' 'github_owner=-dash' 'go_module=github.com/example/demo"app' 'rust_toolchain=1.99"')
refused() { # number, key=value: Copier fails, and its error names the question
  local out rc=0; out=$(awkward "refused-$1" -d "$2" 2>&1) || rc=$?
  [[ $rc != 0 && $out == *"question '${2%%=*}'"* ]] || { echo "rc=$rc: $out"; return 1; }
}
for i in "${!REFUSED[@]}"; do refused "$i" "${REFUSED[i]}" >"$OUT/.refused-$i" 2>&1 & done; wait
for i in "${!REFUSED[@]}"; do check "refused: ${REFUSED[i]}" sh -c "cat \"$OUT/.refused-$i\"; [ ! -s \"$OUT/.refused-$i\" ]"; done

# trim_blocks eats the newline after a block tag that ends a line of text; +%] keeps it.
HEADINGS_CHECK='
import pathlib, subprocess, sys
d = pathlib.Path(sys.argv[1])
files = subprocess.run(["git", "-C", d, "ls-files", "-co", "--exclude-standard", "*.md"], capture_output=True, text=True, check=True).stdout.split("\n")
problems = []
for f in filter(None, files):
    prev, code = "", False
    for n, line in enumerate((d / f).read_text().splitlines(), 1):
        if line.startswith("```"): code = not code
        elif not code and line.startswith("##") and prev not in ("", "---"): problems.append(f"{f}:{n}: {line}")
        prev = line
sys.exit("\n".join(problems) or None)
'
for s in "${SETS[@]}"; do check "$s: every Markdown heading has a blank line above it" python3 -c "$HEADINGS_CHECK" "$(at "$s")"; done

# Guards (docs/specs/guard-hooks.md): the rules each answer set must have, then guard.sh's decisions.
GUARD_RULES_CHECK='
import json, pathlib, sys
d = pathlib.Path(sys.argv[1])
s = json.loads((d / ".claude/settings.json").read_text())
deny, ask = s["permissions"]["deny"], s["permissions"]["ask"]
langs = {l["id"] for l in json.loads((d / ".github/language-profiles.json").read_text())["languages"]}
want = ["Edit(**/uv.lock)"]
want += [f"Bash({r})" for r in (
    "git push *--force*", "git push -f *", "git push * -f", "git push * -f *", "git push * +*",
    "gh api -X DELETE *", "gh api --method DELETE *", "gh api * -X DELETE*", "gh api * --method DELETE*", "gh api *actions/secrets*")]
want += [f"Bash({t} {r})" for t in ("npm", "pnpm", "uv", "cargo") for r in ("publish *", "* publish", "* publish *")]
locks = {"typescript": "Edit(**/pnpm-lock.yaml)", "rust": "Edit(**/Cargo.lock)", "go": "Edit(**/go.sum)"}
want += [r for l, r in locks.items() if l in langs]
problems = [f"missing deny {r}" for r in want if r not in deny]
problems += [f"unexpected deny {r}" for l, r in locks.items() if l not in langs and r in deny]
problems += [f"deny {r} listed twice" for r in sorted(set(deny)) if deny.count(r) > 1]
problems += [] if "Edit(./.copier-answers.yml)" in ask else ["missing ask Edit(./.copier-answers.yml)"]
hooks = [h["command"] for e in s["hooks"]["PreToolUse"] if e["matcher"] == "Bash" for h in e["hooks"]]
problems += [] if any(c.endswith("/.claude/hooks/guard.sh") for c in hooks) else ["guard.sh is not a PreToolUse Bash hook"]
sys.exit("\n".join(problems) or None)
'
echo "==> guards"
for s in "${SETS[@]}"; do
  check "$s: settings.json has the guard rules its languages need" python3 -c "$GUARD_RULES_CHECK" "$(at "$s")"
done
# Expected decision, then the command (\n is a newline). "nojq" runs it with no jq on PATH.
GUARD_ROWS=$(cat <<'EOF'
deny git push origin '+main'
deny git push origin "+main"
deny git -C . push -f
deny git -c push.default=current push --force
deny /usr/bin/git push -f origin main
deny bash -c 'npm publish'
deny sh -c "cd x && pnpm publish"
deny eval npm publish
deny gh api -X delete repos/o/r
deny gh api repos/o/r --method delete
deny gh api -X POST repos/o/r/releases
deny gh api --method PATCH repos/o/r/releases/1
deny gh api repos/o/r/releases -f tag_name=v1
deny gh api --input body.json repos/o/r/releases
deny gh api repositories/123/releases -f tag_name=v1
deny gh api -H 'Accept: x' /repos/o/r/releases --raw-field=tag_name=v1
pass gh api -X GET repos/o/r/releases -f per_page=5
pass gh api repos/o/r/issues/1/comments -f body='see https://github.com/o/r/releases'
ask gh -R o/r pr merge 5
ask git -C . push origin main
pass git -C . status
pass git push origin main
pass git push origin -f main
pass gh api repos/o/r/releases
pass bash -c 'echo hi'
pass cp .env.example .env
pass npm run publish-docs
pass git push origin 'unbalanced
nojq git -C . push -f
deny timeout 60 bash -lc 'npm publish'
deny bash -c 'set -e\nnpm publish'
deny # don't stop at a comment\ngit -C . push --force 2>&1 | tail -3
deny git -C . push origin main -f 2>&1 | tail -3
deny git -C . push origin main -f > push.log
deny git -C . push origin -f main
deny git -C . push origin main -f
deny git -C . push origin --force main
deny git -C . push origin main --force
deny git -C . push origin main && npm "publish"
deny gh api -Xdelete repos/o/r
pass git commit -m "fix: say why git push -f; npm publish 'x' && co are denied"
EOF
)
NO_JQ="$OUT/.nojq"; rm -rf "$NO_JQ"; mkdir -p "$NO_JQ"; ln -s "$(command -v bash)" "$NO_JQ/bash"
guard_decides() { # answer set, deny|ask|pass|nojq, command
  local dir want=$2 path=$PATH input out rc=0 got; dir=$(at "$1")
  [[ $want != nojq ]] || { want=pass; path=$NO_JQ; }
  # Not a pipe: without jq the hook exits before reading stdin, and pipefail would report the writer.
  input=$(python3 -c 'import json, sys; print(json.dumps({"tool_input": {"command": sys.argv[1]}}))' "$3")
  out=$(CLAUDE_PROJECT_DIR="$dir" PATH="$path" "$dir/.claude/hooks/guard.sh" <<<"$input") || rc=$?
  case "$rc,$out" in
    2,) got=deny ;;
    0,) got=pass ;;
    0,*'"permissionDecision":"ask"'*) got=ask ;;
    *) got="exit $rc" ;;
  esac
  echo "expected $want, got $got: $out"; [[ $got == "$want" ]]
}
for s in py base-priv; do
  while read -r want cmd; do
    check "$s: guard.sh, $want: $cmd" guard_decides "$s" "$want" "${cmd//\\n/$'\n'}"
  done <<<"$GUARD_ROWS"
done

# copier update from the newest released tag (what generated repos are on) to HEAD, run the way a
# generated repo runs it: with the Copier locked in its own .github/tools. With no local edits, the
# updated repo must match a fresh copy with the same answers, apart from lockfiles (written at copy
# time) and _commit. PREV_TAG=<tag> starts from another tag.
PREV_TAG="${PREV_TAG:-$(git -C "$TEMPLATE" describe --tags --abbrev=0 2>/dev/null || true)}"
update_from_tag() { # name, copier -d args...: fails if the updated repo differs from a fresh copy
  # A fresh copy of its own, since verify leaves caches and build output in the answer-set dirs.
  local name=$1 fresh="fresh-$1" dir="upd-$1"; shift
  gen "$fresh" "$@" && REF="$PREV_TAG" gen "$dir" "$@" && sh -c "
    cd \"$OUT/$dir\" && git add -A && git -c user.name=t -c user.email=t@example.com commit -qm 'generated at $PREV_TAG' &&
    uv run --no-build --locked --project .github/tools copier update --trust --defaults --quiet --conflict inline --vcs-ref HEAD &&
    find \"$OUT/$fresh\" . -type d -empty -not -path '*/.git/*' -delete &&
    diff -r -x .git -x .venv -x node_modules -x uv.lock -x pnpm-lock.yaml -x Cargo.lock -x go.sum -x .copier-answers.yml \"$OUT/$fresh\" .
  "
}
if [[ -n "$PREV_TAG" ]]; then
  echo "==> copier update from $PREV_TAG, with the repo's own locked Copier"
  for i in "${!SETS[@]}"; do
    flagged "$i" update || continue
    args_of "$i"; rm -f "$OUT/.upd-$i.ok"
    { update_from_tag "${SETS[i]}" "${args[@]}" && touch "$OUT/.upd-$i.ok"; } >"$OUT/.upd-$i.log" 2>&1 &
  done
  wait
  for i in "${!SETS[@]}"; do
    flagged "$i" update || continue
    check "${SETS[i]}: copier update from $PREV_TAG matches a fresh copy" sh -c "cat \"$OUT/.upd-$i.log\"; [ -e \"$OUT/.upd-$i.ok\" ]"
  done
else
  echo "==> SKIP copier update cases: no tag reachable from HEAD (fetch tags, or set PREV_TAG)"
fi

# Secret requirements (ADR 0003): the rendered list of Actions secrets must match the secrets the
# rendered workflows read, and every file it names as a user must exist.
SECRETS_CHECK='
import json, pathlib, re, sys
d = pathlib.Path(sys.argv[1])
reqs = json.loads((d / ".github/secret-requirements.json").read_text())["secrets"]
listed = {r["name"] for r in reqs if r["store"] == "actions"}
used = set()
for f in (d / ".github/workflows").glob("*.yml"):
    used |= set(re.findall(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)", f.read_text()))
used.discard("GITHUB_TOKEN")
missing_users = [r["used_by"] for r in reqs if r["used_by"] and not (d / r["used_by"]).exists()]
problems = [f"workflows use {sorted(used - listed)} but the secret requirements do not list them"] if used - listed else []
problems += [f"listed but no workflow uses {sorted(listed - used)}"] if listed - used else []
problems += [f"used_by files missing: {missing_users}"] if missing_users else []
sys.exit("\n".join(problems) or None)
'
echo "==> secret requirements match the workflows, for every answer set"
for s in "${SETS[@]}"; do
  check "$s" python3 -c "$SECRETS_CHECK" "$(at "$s")"
done

# verify-generated.sh is the only checker, so prove it fails when it should: a copy of a baseline
# repo with an unrendered tag and an invalid settings.json must fail, naming both checks.
echo "==> verify-generated.sh fails on a broken repo"
rm -rf "${OUT:?}/broken"; cp -R "$(at base-priv)" "$OUT/broken"
printf '# [[ project_name ]]\n' > "$OUT/broken/NOTES.md"
printf '{\n' > "$OUT/broken/.claude/settings.json"
# ...and, posing as a Python repo, it has no language profiles: verify must not pass it without checks.
sed -i.bak 's/^languages: \[\]$/languages: [python]/' "$OUT/broken/.copier-answers.yml" && rm -f "$OUT/broken/.copier-answers.yml.bak"
rm -f "$OUT/broken/.github/language-profiles.json"
check "exits 1 and names the unrendered tag, the invalid JSON and the missing language profiles" sh -c "out=\$(bash \"$VERIFY\" \"$OUT/broken\" 2>&1); rc=\$?; echo \"\$out\" | tail -40; [ \$rc = 1 ] && echo \"\$out\" | grep -q 'FAIL no unrendered template tags' && echo \"\$out\" | grep -q 'FAIL json valid' && echo \"\$out\" | grep -q 'FAIL language profiles'"

# The guard hook must be there and executable if settings.json runs it. A repo from a template before
# v2.1.0, or one that switched the hook off, doesn't run it and may not have it: that isn't a failure.
echo "==> verify-generated.sh checks the guard hook only in a repo that uses it"
rm -rf "${OUT:?}/no-guard"; cp -R "$(at base-priv)" "$OUT/no-guard"
chmod -x "$OUT/no-guard/.claude/hooks/guard.sh"
check "exits 1 if settings.json runs a guard.sh that isn't executable" sh -c "out=\$(bash \"$VERIFY\" \"$OUT/no-guard\" 2>&1); rc=\$?; echo \"\$out\" | tail -40; [ \$rc = 1 ] && echo \"\$out\" | grep -q 'FAIL guard hook executable'"
rm "$OUT/no-guard/.claude/hooks/guard.sh"
python3 - "$OUT/no-guard/.claude/settings.json" <<'PY'
import json, sys
settings = json.load(open(sys.argv[1]))
del settings["hooks"]["PreToolUse"]
json.dump(settings, open(sys.argv[1], "w"), indent=2)
open(sys.argv[1], "a").write("\n")
PY
check "passes without guard.sh if settings.json doesn't run it" bash "$VERIFY" "$OUT/no-guard"

echo
if [[ ${#failed[@]} -eq 0 ]]; then
  echo "ALL CHECKS PASSED  ($OUT)"
else
  printf 'FAILED: %s\n' "${failed[@]}"; echo "($OUT)"; exit 1
fi
