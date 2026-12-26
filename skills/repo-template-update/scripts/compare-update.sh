#!/usr/bin/env bash
# After `copier update` and before the commit: which files did both the template and the repo change, and
# which of the template's permission rules does the repo not have in the same list?
#   compare-update.sh [repo-dir]
# Renders the template as it was before the update (from the answers in HEAD) and after it (from the updated
# answers), and prints where the two renders are. They stay there, to diff against each other.
# Exit 0 with a full report, 1 with an error and no report. Changes nothing in the repo.
# Needs: git, jq, uv.
set -euo pipefail

die() { echo "compare-update.sh: $*" >&2; exit 1; }
[[ $# -le 1 ]] || die "usage: compare-update.sh [repo-dir]"
cd -- "${1:-.}"
answers=.copier-answers.yml settings=.claude/settings.json

tmp=${TMPDIR:-/tmp}
work=$(mktemp -d "${tmp%/}/compare-update.XXXXXX")   # with a template: macOS's mktemp ignores TMPDIR without one
trap 'rm -rf "$work"' EXIT
git show "HEAD:./$answers" >"$work/old.yml" 2>/dev/null || die "HEAD has no $answers in $PWD"
[[ -f $answers ]] || die "no $answers in $PWD"
for f in "$answers" "$settings"; do
  if [[ -f $f ]] && grep -qE '^(<<<<<<<|>>>>>>>)' "$f"; then die "$f has conflict markers: resolve them first"; fi
done
[[ ! -f $settings ]] || jq empty "$settings" 2>"$work/log" || die "$settings isn't valid JSON: $(cat "$work/log")"
cp "$answers" "$work/new.yml"
! cmp -s "$work/old.yml" "$work/new.yml" ||
  die "nothing was updated: $answers is the same as in HEAD. Run this after copier update, before the commit"

value() { # key, answers file: Copier writes both keys on one line, in quotes when YAML needs them
  sed -nE "s/^$1: *//p" "$2" | sed -E "s/^'(.*)'\$/\\1/; s/^\"(.*)\"\$/\\1/"
}
run_copier() { # the Copier the repo locks: in .github/tools up to template v2.3.0, nowhere before v0.4.0
  if [[ -f .copier/pyproject.toml ]]; then uv run --no-build --frozen --project .copier copier "$@"
  elif [[ -f .github/tools/pyproject.toml ]]; then uv run --no-build --frozen --project .github/tools copier "$@"
  else uvx --no-build --exclude-newer "7 days" copier@9.19.1 "$@"
  fi
}
src=$(value _src_path "$answers")
[[ -n $src ]] || die "$answers has no _src_path"
render() { # old or new: into $work/<side>, from the answers in $work/<side>.yml
  local version
  version=$(value _commit "$work/$1.yml")
  [[ -n $version ]] || die "the $1 $answers has no _commit"
  run_copier copy --trust --defaults --quiet --skip-tasks --vcs-ref "$version" --data-file "$work/$1.yml" \
    "$src" "$work/$1" </dev/null >"$work/log" 2>&1 && [[ -f $work/$1/$answers ]] ||
    { cat "$work/log" >&2; die "couldn't render $version of $src"; }
}
render old
render new

{ (cd "$work/old" && find . -type f -print0) && (cd "$work/new" && find . -type f -print0); } |
  LC_ALL=C sort -zu >"$work/files"
while IFS= read -r -d '' f; do
  f=${f#./}
  ! cmp -s "$work/old/$f" "$work/new/$f" || continue                     # the template didn't change it
  git rev-parse --verify --quiet "HEAD:./$f" >/dev/null || continue      # the repo didn't have it
  git show "HEAD:./$f" >"$work/repo-file" || die "couldn't read $f from HEAD"
  cmp -s "$work/old/$f" "$work/repo-file" || printf '%s\n' "$f"          # the repo had changed it
done <"$work/files" >"$work/changed"

# A side without a settings file has no rules.
rules_of() { if [[ -f $1 ]]; then cat "$1"; else echo '{}'; fi; }
rules_of "$work/new/$settings" >"$work/template.json"
rules_of "$settings" >"$work/repo.json"
jq -nr --slurpfile template "$work/template.json" --slurpfile repo "$work/repo.json" '
  ($repo[0].permissions // {}) as $have
  | ("deny", "ask", "allow") as $list | $template[0].permissions[$list] // [] | .[] as $rule
  | select($have[$list] // [] | index($rule) | not)
  | [("deny", "ask", "allow") | select($have[.] // [] | index($rule))] as $in
  | "\($list): \($rule) is \(if $in == [] then "missing" else "under \($in | join(", "))" end)"' >"$work/rules" ||
  die "couldn't compare the permission rules"

or_none() { if [[ -s $1 ]]; then cat "$1"; else echo "(none)"; fi; }
echo "Old version ($(value _commit "$work/old.yml")): $work/old"
echo "New version ($(value _commit "$work/new.yml")): $work/new"
printf '\nFiles the template changed and the repo had changed too:\n'
or_none "$work/changed"
printf "\nTemplate permission rules the repo doesn't have in the same list:\n"
or_none "$work/rules"
trap - EXIT
