#!/usr/bin/env bash
# Offline tests for evals/lib/scaffold.sh. Auto-discovered by scripts/test.sh.
set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

# shellcheck source=evals/lib/scaffold.sh
source "$TEMPLATE/evals/lib/scaffold.sh"

failed=()
check() {
  local name=$1; shift
  if "$@" >"$OUT/.log" 2>&1; then
    echo "ok   $name"
  else
    echo "FAIL $name"
    sed 's/^/     /' "$OUT/.log" | tail -40
    failed+=("$name")
  fi
}

t_require_template() {
  eval_require_template "$TEMPLATE"
  local empty="$OUT/not-a-template"
  mkdir -p "$empty"
  if eval_require_template "$empty" 2>/dev/null; then
    echo "expected eval_require_template to reject $empty"
    return 1
  fi
}
check "eval_require_template validates copier.yml" t_require_template

t_mirror_tags() {
  local src="$OUT/src-repo" remote="$OUT/remote.git" mirror="$OUT/mirror"
  mkdir -p "$src"
  git -C "$src" init -q -b main

  mkdir -p "$src/skills/demo"
  printf 'v1\n' >"$src/README.md"
  printf 'secret-skill-v1\n' >"$src/skills/demo/SKILL.md"
  git -C "$src" add -A
  git -C "$src" -c user.name=t -c user.email=t@example.com commit -qm "v1.0.0"
  git -C "$src" -c user.name=t -c user.email=t@example.com tag -a v1.0.0 -m "v1.0.0"

  printf 'v2\n' >"$src/README.md"
  printf 'secret-skill-v2\n' >"$src/skills/demo/SKILL.md"
  git -C "$src" add -A
  git -C "$src" -c user.name=t -c user.email=t@example.com commit -qm "v1.1.0"
  git -C "$src" -c user.name=t -c user.email=t@example.com tag -a v1.1.0 -m "v1.1.0"

  printf 'v3\n' >"$src/README.md"
  git -C "$src" add -A
  git -C "$src" -c user.name=t -c user.email=t@example.com commit -qm "v1.2.0"
  git -C "$src" -c user.name=t -c user.email=t@example.com tag -a v1.2.0 -m "v1.2.0"

  git clone -q --bare "$src" "$remote"

  EVAL_TEMPLATE_REMOTE="$remote" eval_mirror_tags "$mirror" v1.0.0 v1.1.0

  local tags
  tags=$(git -C "$mirror" tag -l | sort)
  [[ "$tags" = $'v1.0.0\nv1.1.0' ]] || { printf 'unexpected tags:\n%s\n' "$tags"; return 1; }
  [[ "$(cat "$mirror/README.md")" = "v2" ]] || { echo "HEAD should be checked out at v1.1.0"; return 1; }
  [[ "$(git -C "$mirror" show v1.0.0:README.md)" = "v1" ]] || { echo "v1.0.0 README mismatch"; return 1; }
  [[ ! -e "$mirror/skills" ]] || { echo "skills/ still present in working tree"; return 1; }
  [[ -z "$(git -C "$mirror" log --all --format=%h -- skills)" ]] || { echo "skills/ still in history"; return 1; }
  [[ -z "$(git -C "$mirror" for-each-ref refs/original)" ]] || { echo "refs/original not cleaned"; return 1; }
}
check "eval_mirror_tags fetches requested tags and strips skills/ history" t_mirror_tags

t_mirror_tags_failure_never_rewrites_history() {
  local fake_bin="$OUT/fake-git-bin" log="$OUT/fake-git.log" mirror="$OUT/missing-mirror"
  rm -rf "$fake_bin" "$mirror"
  mkdir -p "$fake_bin"
  : >"$log"
  cat >"$fake_bin/git" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_GIT_LOG"
exit 1
SH
  chmod +x "$fake_bin/git"
  if PATH="$fake_bin:$PATH" FAKE_GIT_LOG="$log" eval_mirror_tags "$mirror" v1.0.0 2>/dev/null; then
    echo "expected eval_mirror_tags to fail when git init fails"; return 1
  fi
  ! grep -qE 'filter-branch|update-ref' "$log" || {
    echo "filter-branch or update-ref ran after init failure:"
    cat "$log"
    return 1
  }
}
check "eval_mirror_tags aborts on git init failure without running filter-branch" t_mirror_tags_failure_never_rewrites_history

t_render_and_git() {
  local repo="$OUT/rendered"
  eval_render "$TEMPLATE" "$TEMPLATE" "$repo" --skip-tasks --vcs-ref HEAD <<'YML'
project_name: Demo App
author_name: Test Author
author_email: test@example.com
github_owner: example
languages: [python]
visibility: public
publishes: true
agentic: false
YML

  grep -q '^project_name: Demo App$' "$repo/.copier-answers.yml" || { echo "missing project_name answer"; return 1; }
  grep -q '^github_owner: example$' "$repo/.copier-answers.yml" || { echo "missing github_owner answer"; return 1; }

  eval_git_init "$repo" "chore: init"
  [[ "$(git -C "$repo" branch --show-current)" = "main" ]] || { echo "expected main branch"; return 1; }
  [[ "$(git -C "$repo" log -1 --format='%an <%ae> %s')" = "Ada Lovelace <ada@example.com> chore: init" ]] || {
    echo "unexpected initial commit: $(git -C "$repo" log -1 --format='%an <%ae> %s')"; return 1; }

  printf 'hello\n' >"$repo/note.txt"
  eval_commit "$repo" "docs: add note" "Grace Hopper" "grace@example.com"
  [[ "$(git -C "$repo" log -1 --format='%an <%ae> %s')" = "Grace Hopper <grace@example.com> docs: add note" ]] || {
    echo "unexpected second commit: $(git -C "$repo" log -1 --format='%an <%ae> %s')"; return 1; }
}
check "eval_render, eval_git_init, and eval_commit render and commit cleanly" t_render_and_git

t_write_gitconfig() {
  local home="$OUT/home"
  mkdir -p "$home"
  HOME="$home" eval_write_gitconfig
  [[ "$(git config --file "$home/.gitconfig" user.name)" = "Ada Lovelace" ]] || return 1
  [[ "$(git config --file "$home/.gitconfig" user.email)" = "ada@example.com" ]] || return 1

  HOME="$home" eval_write_gitconfig "Grace Hopper" "grace@example.com"
  [[ "$(git config --file "$home/.gitconfig" user.name)" = "Grace Hopper" ]] || return 1
  [[ "$(git config --file "$home/.gitconfig" user.email)" = "grace@example.com" ]] || return 1
}
check "eval_write_gitconfig writes default and custom git identities" t_write_gitconfig

[[ ${#failed[@]} -eq 0 ]] || { printf 'FAILED: %s\n' "${failed[@]}"; exit 1; }
echo "ALL EVAL SCAFFOLD TESTS PASSED"
