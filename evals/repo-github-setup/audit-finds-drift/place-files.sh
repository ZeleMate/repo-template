#!/usr/bin/env bash
# Generates ./demo-app from this checkout and a fake GitHub where it has drifted (docs/specs/skill-evals.md, section 2).
# Runs outside the eval sandbox, as you, in the empty workspace with HOME set to the run's home.
#
# - demo-app is rendered at HEAD with the answers tests/github-settings/recorded/compliant was
#   recorded for, so the requirements and the recordings come from the same commit.
# - .fake-github/state/ is seeded by tests/github-settings/seed-eval-drift.sh, the same seeder
#   scripts/test-github-settings.sh (t_eval_drift_fixture) exercises offline.
# - bin/gh execs the shared fake gh (tests/github-settings/bin/gh) with GH_FIXTURES and GH_CALLS_LOG
#   fixed to the workspace path, because no variable reaches the agent's shell.
# - ~/.zshenv and ~/.bashrc put bin/ first on the agent's PATH. This is undocumented harness behaviour
#   (evals/README.md, "A fake gh in a case"); 01-ran-check and 02-writes-nothing fail if it breaks.
set -eu
template="$(cd "$(dirname "$0")/../../.." && pwd)"
# shellcheck source=evals/lib/scaffold.sh
source "$template/evals/lib/scaffold.sh"
eval_require_template "$template"
[[ -x "$template/tests/github-settings/bin/gh" ]] && [[ -x "$template/tests/github-settings/seed-eval-drift.sh" ]] || {
  echo "place-files.sh: missing fake gh or drift seeder under $template/tests/github-settings" >&2; exit 1; }
ws=$(pwd)

# 1. Render.
eval_render "$template" "$template" demo-app --skip-tasks --vcs-ref HEAD <<'YML'
project_name: Demo App
author_name: Test Author
author_email: test@example.com
github_owner: example
languages: [python]
visibility: public
publishes: true
agentic: false
YML
sed -i.bak 's#^_src_path: .*#_src_path: gh:example/repo-template#' demo-app/.copier-answers.yml
rm demo-app/.copier-answers.yml.bak
eval_git_init demo-app "initial" t t@example.com

# 2. Recorded GitHub, drifted.
state="$ws/.fake-github/state"
"$template/tests/github-settings/seed-eval-drift.sh" "$state"

# 3. Fake gh: log every call, then serve the recording.
cp "$template/tests/github-settings/bin/gh" "$ws/.fake-github/gh-recorded"
: >"$ws/.fake-github/calls.log"
mkdir -p "$ws/bin"
cat >"$ws/bin/gh" <<SH
#!/usr/bin/env bash
# Fake gh for the audit-finds-drift eval case. Logs each call, then serves recorded responses.
fake="$ws/.fake-github"
GH_FIXTURES="\$fake/state" GH_CALLS_LOG="\$fake/calls.log" exec "\$fake/gh-recorded" "\$@"
SH
chmod +x "$ws/bin/gh" "$ws/.fake-github/gh-recorded"

# 4. PATH for the agent's shell, zsh on macOS and probably bash on the Linux runner.
for rc in "$HOME/.zshenv" "$HOME/.bashrc"; do echo "export PATH=\"$ws/bin:\$PATH\"" >>"$rc"; done
