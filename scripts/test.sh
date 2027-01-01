#!/usr/bin/env bash
# Run every quick, offline test at once. CI runs this before the suites that need real toolchains
# (test-compatibility.sh and test-template.sh).
#   ./scripts/test.sh          # all of them
#   ./scripts/test.sh pins     # only those whose path contains "pins"
# A new tests/<area>/test_<name>.py or .sh is picked up by its name.
# Needs: uv, git, jq, python3, ssh-keygen; shellcheck optional.
set -euo pipefail
cd "$(dirname "$0")/.."
only=${1:-}
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT

run_test() {
  case "$1" in
    tests/template/test_coverage.py|tests/template/test_copier_config.py)
      ./scripts/dev-tool.sh copier-python "$1" ;;
    *.py) python3 "$1" ;;
    shellcheck) shellcheck -x -S warning scripts/*.sh skills/*/scripts/*.sh tests/*/bin/gh tests/*/*.sh tests/github-settings/seed-eval-drift.sh evals/lib/*.sh evals/*/*/place-files.sh ;;
    *) bash "$1" ;;
  esac
}

tests=() pids=() failed=()
for t in tests/*/test_*.py tests/*/test_*.sh scripts/test-github-settings.sh scripts/test-template-update-check.sh shellcheck; do
  [[ $t == *"$only"* ]] || continue
  if [[ $t = shellcheck ]] && ! command -v shellcheck >/dev/null; then echo "skip shellcheck (not installed)"; continue; fi
  tests+=("$t")
done
[[ ${#tests[@]} -gt 0 ]] || { echo "no test matches '$only'" >&2; exit 2; }

for i in "${!tests[@]}"; do
  run_test "${tests[i]}" >"$OUT/$i.log" 2>&1 &
  pids[i]=$!
done
for i in "${!tests[@]}"; do
  if wait "${pids[i]}"; then echo "ok   ${tests[i]}"
  else echo "FAIL ${tests[i]}"; sed 's/^/     /' "$OUT/$i.log"; failed+=("${tests[i]}")
  fi
done
[[ ${#failed[@]} -eq 0 ]] || { printf 'FAILED: %s\n' "${failed[@]}"; exit 1; }
echo "ALL QUICK TESTS PASSED"
