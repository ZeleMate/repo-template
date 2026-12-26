#!/usr/bin/env bash
# Shared by every test that renders the template. The caller supplies TEMPLATE and OUT.
gen() { # dir, extra copier args... (REF=<tag> renders that template version instead of HEAD)
  local dir=$1; shift
  rm -rf "${OUT:?}/$dir"
  "$TEMPLATE/scripts/dev-tool.sh" copier copy --trust --defaults --quiet --vcs-ref "${REF:-HEAD}" \
    -d project_name="Demo App" -d author_name="Test Author" -d author_email="test@example.com" \
    -d github_owner=example "$@" "$TEMPLATE" "$OUT/$dir" >"$OUT/.gen-$dir.log" 2>&1 || { cat "$OUT/.gen-$dir.log"; return 1; }
  git -C "$OUT/$dir" init -q -b main
}

# Run in a generated repo: name, extra copier args... Check ADR 0010's migration without leaving a .venv in the old folder.
update_generated() {
  local name=$1 tools=.copier; shift
  if [[ ! -f $tools/pyproject.toml ]]; then tools=.github/tools; fi
  cp "$tools/uv.lock" "$OUT/.lock-$name" &&
    UV_PROJECT_ENVIRONMENT="$OUT/.venv-$name" uv run --no-build --locked --project "$tools" \
      copier update --trust --defaults --quiet --conflict inline --vcs-ref HEAD "$@" &&
    cmp "$OUT/.lock-$name" .copier/uv.lock &&
    uv lock --check --project .copier
}
