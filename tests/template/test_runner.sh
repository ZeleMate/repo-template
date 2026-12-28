#!/usr/bin/env bash
# Offline checks of the test runner itself. No toolchains or network.
set -euo pipefail
# shellcheck source=tests/template/runner.sh
source "$(dirname "$0")/runner.sh"
# shellcheck source=tests/template/generate.sh
source "$(dirname "$0")/generate.sh"
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
cd "$OUT"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

# shellcheck disable=SC2016 # exercise literal shell metacharacters
answer_set one - -d 'description=$(touch unexpected)' -d 'languages=[python, go]'
answer_set two update -d 'project_name=Two Words'
args_of 1
[[ ${#args[@]} = 2 && ${args[1]} = 'project_name=Two Words' ]]
args_of 0
# shellcheck disable=SC2016
[[ ${#args[@]} = 4 && ${args[1]} = 'description=$(touch unexpected)' && ${args[3]} = 'languages=[python, go]' ]]
[[ ! -e unexpected ]]
if (answer_set one -) 2>/dev/null; then exit 1; fi
if (answer_set bad invalid) 2>/dev/null; then exit 1; fi

# A worker with no output still fails. Starting later workers must not lose its status.
worker() { [[ $1 != 0 ]] && echo "$1"; }
for JOBS in 1 2 4; do
  failed=()
  parallel worker 0 2 1 >log
  [[ ${#failed[@]} = 1 && ${failed[0]} = 'worker row 0' ]]
  [[ $(tail -2 log) = $'2\n1' ]]
done

# Non-fatal exit codes collect failures via --label without aborting the runner.
nonfatal() { [[ $1 = 0 ]] && return 2; echo "ran $1"; }
JOBS=2 failed=()
parallel --fatal-exit 3 --label set_label nonfatal 0 1 >log
[[ ${#failed[@]} = 1 && ${failed[0]} = 'one (nonfatal)' ]]
grep -q 'FAIL one (nonfatal) (exit 2)' log
grep -q 'ran 1' log

# A matching --fatal-exit stops launching queued items, drains running ones, and exits 1.
abort_worker() {
  if [[ $1 = 0 ]]; then return 9; fi
  touch "$OUT/ran-$1"
}
JOBS=1
if (parallel --fatal-exit 9 --label set_label abort_worker 0 1) >log; then exit 1; fi
grep -q 'FAIL one (abort_worker) (exit 9)' log
[[ ! -e "$OUT/ran-1" ]]

# Unknown parallel options fail fast.
if (parallel --unknown worker 0) 2>/dev/null; then exit 1; fi

# The marker survives when Copier fails before writing anything. That must still fail.
git init -q -b main repo
mkdir -p repo/.github/workflows
TEMPLATE="$OUT"
mkdir scripts
printf '#!/bin/sh\nexit 7\n' >scripts/dev-tool.sh
chmod +x scripts/dev-tool.sh
rc=0
recopy_local repo || rc=$?
[[ $rc = 7 ]] && grep -qx '# mine' repo/.github/workflows/ci-local.yml || exit 1
echo "Template runner checks passed."
