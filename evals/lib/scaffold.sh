#!/usr/bin/env bash
# Shared helpers for skill eval scaffold scripts (evals/*/*/place-files.sh).
# Compatible with macOS Bash 3.2 and Linux bash. All Copier runs go through scripts/dev-tool.sh.

eval_require_template() {
  local template=$1
  [[ -f "$template/copier.yml" ]] || {
    echo "eval scaffold: no template checkout at $template; the CLI must run the scaffold in place" >&2
    return 1
  }
}

# eval_mirror_tags <dst_dir> <tag1> [<tag2> ...]
# Fetch the requested tags into a local template mirror without skills/ in its history, checked out at
# the last tag. Set EVAL_TEMPLATE_REMOTE to override the source repository (e.g. in offline tests).
eval_mirror_tags() {
  local dst=$1
  shift
  [[ "$#" -gt 0 ]] || {
    echo "eval_mirror_tags: at least one tag is required" >&2
    return 1
  }

  local remote="${EVAL_TEMPLATE_REMOTE:-https://github.com/ZeleMate/repo-template}"
  local refspecs=() last_tag="" tag
  for tag in "$@"; do
    refspecs+=("refs/tags/$tag:refs/tags/$tag")
    last_tag=$tag
  done

  git init -q "$dst" || return 1
  git -C "$dst" fetch -q --no-tags "$remote" "${refspecs[@]}" || return 1
  git -C "$dst" -c advice.detachedHead=false checkout -q "$last_tag" || return 1
  (
    cd "$dst" || exit 1
    FILTER_BRANCH_SQUELCH_WARNING=1 git -c user.name=mirror -c user.email=mirror@example.com filter-branch \
      --index-filter 'git rm -rq --cached --ignore-unmatch skills' --tag-name-filter cat -- --tags >/dev/null || exit 1
    git for-each-ref --format='delete %(refname)' refs/original | git update-ref --stdin || exit 1
    git -c advice.detachedHead=false checkout -q "$last_tag" || exit 1
  ) || return 1
  local remaining
  remaining=$(git -C "$dst" log --tags --format=%h -- skills) || return 1
  [[ -z "$remaining" ]] || {
    echo "eval_mirror_tags: $dst still has skills/" >&2
    return 1
  }
}

# eval_render <template_dir> <src> <dst> [extra copier copy flags...]
# Reads YAML answers from stdin into a temp file that is always cleaned up on exit.
eval_render() {
  local template=$1 src=$2 dst=$3
  shift 3
  (
    answers=$(mktemp) || exit 1
    trap 'rm -f "$answers"' EXIT
    cat >"$answers" || exit 1
    "$template/scripts/dev-tool.sh" copier copy --trust --defaults --quiet --data-file "$answers" "$@" "$src" "$dst" || exit 1
  )
}

# eval_commit <dir> <commit_msg> [author_name] [author_email]
eval_commit() {
  local dir=$1 msg=$2 name=${3:-Ada Lovelace} email=${4:-ada@example.com}
  git -C "$dir" add -A || return 1
  git -C "$dir" -c "user.name=$name" -c "user.email=$email" commit -qm "$msg" || return 1
}

# eval_git_init <dir> <commit_msg> [author_name] [author_email]
eval_git_init() {
  local dir=$1 msg=$2 name=${3:-Ada Lovelace} email=${4:-ada@example.com}
  git -C "$dir" init -q -b main || return 1
  eval_commit "$dir" "$msg" "$name" "$email"
}

# eval_write_gitconfig [author_name] [author_email]
eval_write_gitconfig() {
  local name=${1:-Ada Lovelace} email=${2:-ada@example.com}
  cat >"$HOME/.gitconfig" <<INI
[user]
	name = $name
	email = $email
INI
}
