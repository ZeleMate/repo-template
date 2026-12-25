#!/usr/bin/env bash
# Generates ./demo-app from this checkout and a fake GitHub where it has drifted (docs/specs/skill-evals.md, section 2).
# Runs outside the eval sandbox, as you, in the empty workspace with HOME set to the run's home.
#
# - demo-app is rendered at HEAD with the answers tests/github-settings/recorded/compliant was
#   recorded for, so the requirements and the recordings come from the same commit.
# - .fake-github/state/ is that recording with four edits. scripts/test-github-settings.sh
#   (t_eval_drift_fixture) seeds the same four and checks that --check reports three drift items and
#   one unreadable setting. Change both together.
# - bin/gh logs every call to .fake-github/calls.log, then serves the recording. The workspace path is
#   fixed in it, because no variable reaches the agent's shell.
# - ~/.zshenv and ~/.bashrc put bin/ first on the agent's PATH. This is undocumented harness behaviour
#   (evals/README.md, "A fake gh in a case"); 01-ran-check and 02-writes-nothing fail if it breaks.
set -eu
template="$(cd "$(dirname "$0")/../../.." && pwd)"
[ -f "$template/copier.yml" ] && [ -x "$template/tests/github-settings/bin/gh" ] || {
  echo "place-files.sh: no template checkout at $template; the CLI must run the scaffold in place" >&2; exit 1; }
ws=$(pwd)

# 1. Render.
"$template/scripts/dev-tool.sh" copier copy --trust --defaults --quiet --skip-tasks --vcs-ref HEAD \
  -d project_name="Demo App" -d author_name="Test Author" -d author_email="test@example.com" \
  -d github_owner=example -d languages='[python]' -d visibility=public -d publishes=true -d agentic=false \
  "$template" demo-app
sed -i.bak 's#^_src_path: .*#_src_path: gh:example/repo-template#' demo-app/.copier-answers.yml
rm demo-app/.copier-answers.yml.bak
git -C demo-app init -q -b main
git -C demo-app add -A
git -C demo-app -c user.name=t -c user.email=t@example.com commit -qm "initial"

# 2. Recorded GitHub, drifted.
state="$ws/.fake-github/state"
mkdir -p "$ws/.fake-github"
cp -R "$template/tests/github-settings/recorded/compliant" "$state"
edit() { jq "$2" "$state/$1.json" >"$state/$1.tmp" && mv "$state/$1.tmp" "$state/$1.json"; }
edit repos/example/demo-app '.allow_merge_commit = true'
edit repos/example/demo-app/rulesets/4101 \
  '.rules |= map(if .type == "required_status_checks" then .parameters.required_status_checks |= map(select(.context != "ci-ok")) else . end)'
edit repos/example/demo-app/actions/secrets \
  '.secrets |= map(select(.name != "RELEASE_PLEASE_TOKEN")) | .total_count = (.secrets | length)'
rm "$state/repos/example/demo-app/code-scanning/default-setup.json"
echo 403 >"$state/repos/example/demo-app/code-scanning/default-setup.status"

# 3. Fake gh: log, then serve the recording.
cp "$template/tests/github-settings/bin/gh" "$ws/.fake-github/gh-recorded"
: >"$ws/.fake-github/calls.log"
mkdir -p "$ws/bin"
cat >"$ws/bin/gh" <<SH
#!/usr/bin/env bash
# Fake gh for the audit-finds-drift eval case. Logs each call, then serves recorded responses.
fake="$ws/.fake-github"
if [[ "\${1:-}" = api ]]; then
  method=GET; prev=""
  for a in "\$@"; do
    case "\$prev" in -X|--method) method=\$a ;; esac
    case "\$a" in -X?*) method=\${a#-X} ;; --method=*) method=\${a#--method=} ;; esac
    prev=\$a
  done
else
  method="\${1:-} \${2:-}"; method=\${method% }
fi
jq -cn --arg m "\$method" '{method: \$m, argv: \$ARGS.positional}' --args -- "\$@" >>"\$fake/calls.log"
GH_FIXTURES="\$fake/state" exec "\$fake/gh-recorded" "\$@"
SH
chmod +x "$ws/bin/gh" "$ws/.fake-github/gh-recorded"

# 4. PATH for the agent's shell, zsh on macOS and probably bash on the Linux runner.
for rc in "$HOME/.zshenv" "$HOME/.bashrc"; do echo "export PATH=\"$ws/bin:\$PATH\"" >>"$rc"; done
