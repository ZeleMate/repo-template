#!/usr/bin/env bash
# Helpers for scripts/test-template.sh and its offline runner tests.
# The caller supplies OUT, JOBS and the failed array.

# One answer_set call per row. Keep the arguments as an array from declaration through
# copy and update. Bash 3.2 has no nested arrays, so each row records its slice.
SETS=() FLAGS=() START=() COUNT=() ARGS=()
answer_set() {
  local name=$1 flag=$2 s
  shift 2
  [[ $name =~ ^[a-z][a-z0-9-]*$ ]] || { echo "invalid answer set name: $name" >&2; exit 2; }
  for s in ${SETS[@]+"${SETS[@]}"}; do
    [[ $s != "$name" ]] || { echo "answer set $name: declared twice" >&2; exit 2; }
  done
  [[ $flag == - || $flag == update ]] || { echo "answer set $name: unknown flag '$flag'" >&2; exit 2; }
  SETS+=("$name"); FLAGS+=("$flag"); START+=("${#ARGS[@]}"); COUNT+=("$#"); ARGS+=("$@")
}
# shellcheck disable=SC2034 # the caller reads args
args_of() { args=("${ARGS[@]:START[$1]:COUNT[$1]}"); }

# Keep at most JOBS children active on Bash 3.2. Wait exactly once for each pid,
# collecting exit codes and output in table order, including for failed workers.
parallel() {
  local worker=$1 next=0 i index rc fatal=0 label
  shift
  local -a pids rows
  rows=("$@")
  for ((i=0; i<$#; i++)); do
    while ((next < $# && next < i + JOBS)); do
      index=${rows[next]}
      "$worker" "$index" >"$OUT/.$worker-$index.log" 2>&1 &
      pids[next]=$!
      next=$((next+1))
    done
    index=${rows[i]}
    rc=0; wait "${pids[i]}" || rc=$?
    cat "$OUT/.$worker-$index.log"
    if [[ $rc != 0 ]]; then
      label="$worker row $index"
      if [[ $worker = generate_and_verify || $worker = update_from_tag ]]; then label="${SETS[index]} ($worker)"; fi
      echo "    FAIL $label (exit $rc)"
      failed+=("$label")
      if [[ $worker = generate_and_verify && $rc = 3 ]]; then fatal=1; fi
    fi
  done
  # Drain the queue before stopping. Never run probes on a partial copy.
  if [[ $fatal = 1 ]]; then exit 1; fi
}
# Success requires both a completed recopy and preservation of the repo-owned edit.
recopy_local() (
  cd "$1" &&
    echo '# mine' >> .github/workflows/ci-local.yml &&
    git add -A && git -c user.name=t -c user.email=t@example.com commit -qm init &&
    "$TEMPLATE/scripts/dev-tool.sh" copier recopy --trust --defaults --quiet --vcs-ref HEAD --overwrite . &&
    grep -qx '# mine' .github/workflows/ci-local.yml
)
