#!/usr/bin/env bash
# Run a template development tool from any directory. Generated repos use their own locks.
# The pin covers the tool only, so its dependencies get the template's 7-day cooldown. A flag, not
# UV_EXCLUDE_NEWER, which Copier's `uv lock` task would inherit and write into the lock.
set -euo pipefail
tool=${1:?usage: dev-tool.sh <tool> [args...]}; shift
pin=$tool
if [[ $tool = copier-python ]]; then pin=copier; fi
version=$(jq -er --arg tool "$pin" '.[$tool] | strings | select(test("^[0-9]+[.][0-9]+[.][0-9]+$"))' \
  "$(dirname "$0")/dev-tools.json") || { echo "Missing or invalid pin for $tool" >&2; exit 2; }
case $tool in
  pyyaml) exec uvx --no-build --exclude-newer "7 days" --from "pyyaml==$version" python "$@" ;;
  copier-python) exec uvx --no-build --exclude-newer "7 days" --from "copier==$version" python "$@" ;;
  *) exec uvx --no-build --exclude-newer "7 days" "$tool@$version" "$@" ;;
esac
