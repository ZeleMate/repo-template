#!/usr/bin/env bash
# Run a skill's eval suite with the grants its cases need.
#   ./scripts/run-evals.sh <skill> [extra `claude plugin eval` flags, e.g. --runs 1]
# Suites live in evals/<skill>/: the CLI refuses an eval dir inside skills/.
#
# The cases run Copier, so each run's sandbox needs GitHub, PyPI and npm. A case can't change the
# sandbox's rules (evals/README.md). Inside a macOS run git fails, and no git on PATH fixes it
# (docs/research/eval-sandbox-git.md), so a case whose agent must run git is tagged ci-only and this
# script refuses its suite on macOS. EVALS_ALLOW_CI_ONLY=1 runs it anyway: for a probe of the sandbox,
# or once an upstream fix lets git work.
# repo-github-setup's scaffold calls `gh api user`, so GH_TOKEN is passed from gh's login.
set -euo pipefail

skill=${1:?usage: run-evals.sh <skill> [flags]}; shift
root="$(cd "$(dirname "$0")/.." && pwd)"
[[ -d "$root/evals/$skill" ]] || { echo "no suite at evals/$skill" >&2; exit 1; }

# `claude plugin eval --tag` only selects cases, so a ci-only case can't be excluded: stop before any paid run.
if [[ "$(uname -s)" = Darwin && "${EVALS_ALLOW_CI_ONLY:-}" != 1 ]]; then
  ci_only=$(grep -l '^tags:.*\bci-only\b' "$root/evals/$skill"/*/prompt.md 2>/dev/null || true)
  if [[ -n "$ci_only" ]]; then
    echo "evals/$skill has cases tagged ci-only, which need a working git that a macOS eval run doesn't have:" >&2
    while read -r f; do echo "  $(basename "$(dirname "$f")")"; done <<<"$ci_only" >&2
    echo "Run the suite in CI (Actions > Skill evals), or set EVALS_ALLOW_CI_ONLY=1 to run it here anyway." >&2
    exit 1
  fi
fi

grants=(Bash Write Edit)
# GitHub, PyPI and npm for Copier and uv; the tiktoken file inspect_ai fetches for a generated
# repo's mock evals; Semgrep's rule registry for verify-generated.sh.
for d in github.com api.github.com codeload.github.com objects.githubusercontent.com \
         release-assets.githubusercontent.com raw.githubusercontent.com \
         pypi.org files.pythonhosted.org registry.npmjs.org \
         openaipublic.blob.core.windows.net semgrep.dev; do
  grants+=("WebFetch(domain:$d)")
done

cd "$root"
GH_TOKEN=${GH_TOKEN:-$(gh auth token)} exec claude plugin eval . --eval-dir "evals/$skill" \
  --trust-plugin --scaffold --allow-tools "${grants[@]}" "$@"
