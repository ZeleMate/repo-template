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
set_label() { printf '%s (%s)' "${SETS[$2]}" "$1"; }

# parallel [--fatal-exit <code>] [--label <fn>] <worker> [item...]
# Keep at most JOBS children active on Bash 3.2. Wait exactly once for each pid,
# collecting exit codes and output in table order, including for failed workers.
# When --fatal-exit matches a worker's exit code, stop starting new items, drain
# already-running children, and exit 1.
parallel() {
  local fatal_exit='' label_fn='' worker next=0 i item rc fatal=0 label
  while [[ ${1:-} == --* ]]; do
    case "$1" in
      --fatal-exit) fatal_exit=${2:?missing exit code for --fatal-exit}; shift 2 ;;
      --label) label_fn=${2:?missing function for --label}; shift 2 ;;
      --) shift; break ;;
      *) echo "parallel: unknown option '$1'" >&2; exit 2 ;;
    esac
  done
  worker=${1:?usage: parallel [--fatal-exit <code>] [--label <fn>] <worker> [item...]}
  shift
  local -a pids items
  items=("$@")
  for ((i=0; i<$#; i++)); do
    while ((fatal == 0 && next < $# && next < i + JOBS)); do
      item=${items[next]}
      "$worker" "$item" >"$OUT/.$worker-$item.log" 2>&1 &
      pids[next]=$!
      next=$((next+1))
    done
    ((i < next)) || break
    item=${items[i]}
    rc=0; wait "${pids[i]}" || rc=$?
    cat "$OUT/.$worker-$item.log"
    if [[ $rc != 0 ]]; then
      if [[ -n $label_fn ]]; then
        label=$("$label_fn" "$worker" "$item")
      else
        label="$worker row $item"
      fi
      echo "    FAIL $label (exit $rc)"
      failed+=("$label")
      if [[ -n $fatal_exit && $rc = "$fatal_exit" ]]; then fatal=1; fi
    fi
  done
  if [[ $fatal = 1 ]]; then exit 1; fi
}
