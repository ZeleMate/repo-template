---
name: repo-template-update
description: Pull a newer version of the repo-template Copier template into a repo generated from it (copier update), answer any new template questions, resolve the merge conflicts with the repo's own changes, verify, and open a PR. Use whenever a "Repo template update available" issue appears, someone asks to update/sync/upgrade a repo from the template, wants the latest CI/security/workflow pins from the template, or asks what changed in the template since their repo was created.
---

# Update a repo from the template

Copier keeps the template version a repo was generated from in `.copier-answers.yml` (`_commit`) and where it came from (`_src_path`). `copier update` re-renders the old version and the new one with the same answers and applies the difference as a 3-way merge, so local edits survive and only real overlaps conflict.

Three things hold in every step, also when you work in a clone whose Claude Code rules aren't loaded:

- Never force-push, in any form (`--force`, `-f`, `--force-with-lease`, `+<ref>`). If the branch is behind, merge `main` into it and push normally.
- Never merge the PR or turn on automerge. A person merges.
- Never change secrets or rulesets.

In a rollout (the `repo-template-maintain` skill), the user's yes to its plan is the go-ahead for the push and the PR.

## 1. Preconditions

- `.copier-answers.yml` exists. If it doesn't, the repo was never generated from the template: use the `repo-adopt` skill instead.
- Clean working tree, on a new branch: `git switch -c chore/template-<new-tag>`. Copier refuses to update a dirty tree, and the branch keeps the update reviewable.
- `_src_path` resolves from this machine. If it's a local path that doesn't exist here, read the `repo-new` skill's `references/template-source.md` (in this plugin's `skills/` folder) and ask the user which remote to point it at.
- Is the repo active again? A quiet repo has `quiet: true` in `.copier-answers.yml`. If so, ask, and on a yes add `-d quiet=false` to the update. A repo from before that question (up to v3.0.1) has its weekly template check switched off by hand instead. Read the check's state:

  ```bash
  gh api 'repos/{owner}/{repo}/actions/workflows/template-update.yml' --jq .state
  ```

  On `disabled_manually`, ask whether the repo is active again, and only on a yes run `gh workflow enable template-update.yml`. On a no, add `-d quiet=true` if the new version has the question. In a rollout, don't ask, because a security fix mustn't make a quiet repo active: keep it quiet. `disabled_inactivity` is GitHub's doing, after 60 idle days, and doesn't mean quiet: offer to enable the check. If the state can't be read (no remote, no `gh` login), say so and go on.

## 2. See what's coming

```bash
current=$(grep '^_commit:' .copier-answers.yml | awk '{print $2}')
src=$(grep '^_src_path:' .copier-answers.yml | awk '{print $2}' | sed 's|^gh:|https://github.com/|')
git ls-remote --tags --refs "$src" | sed 's|.*refs/tags/||' | sort -V
```

Pick the newest tag unless the user wants a specific one. Then read the release notes, which are the tag messages, of every version after `$current` up to the new one, and what changed in the questions:

```bash
scratch=$(mktemp -d); echo "$scratch"   # steps 2 and 3 use this folder
git clone --quiet --bare --filter=tree:0 "$src" "$scratch/template.git"
git -C "$scratch/template.git" for-each-ref --sort=-v:refname --format='## %(contents:subject)%0a%0a%(contents:body)' refs/tags/<tag> [refs/tags/<tag> ...]
git -C "$scratch/template.git" diff "$current" <new-tag> -- copier.yml
```

A release's `Action needed: ` line says what the repo needs beyond the update. Releases up to v2.1.2 don't have the line: read their notes for it. The `copier.yml` diff tells you about **new questions**: `copier update --defaults` would silently answer them with defaults, so read each new one's help text and ask the user, then pass the answers with `-d key=value`.

## 3. Update

```bash
tools=.copier; [ -d .copier ] || tools=.github/tools   # up to template v2.3.0
uv run --no-build --project "$tools" copier update --trust --defaults --conflict inline --vcs-ref <new-tag> [-d new_key=value ...]
```

This runs the Copier version locked in the repo's `.copier/uv.lock`, which Dependabot keeps current, so every update of the repo uses a known Copier. Up to template v2.3.0 the lock is in `.github/tools`, where Dependabot can't update it. The update to a newer release moves it to `.copier` and keeps its versions. That update deletes `.github/tools/pyproject.toml` without a conflict, so if it lists more than `copier`, first move the other tools to a folder outside `.github/`, with their own lock and Dependabot entry. A repo generated before template v0.4.0 has neither folder: use `uvx --no-build --exclude-newer "7 days" copier@9.19.1 update` with the same flags for that one update, which brings the lock in.

`--defaults` reuses every previous answer (Copier would otherwise re-ask them all); `--trust` allows the template's local tasks; `--conflict inline` writes `<<<<<<<`/`>>>>>>>` markers into files rather than `.rej` side files, which are easier to review.

To change an existing answer (say, the repo went public), pass it with `-d` too; the update then also re-renders everything that answer controls.

**Write-once files don't follow.** The update never touches `AGENTS.md`, `README.md`, `CHANGELOG.md`, `SECURITY.md`, `docs/THREAT_MODEL.md`, `docs/agent-policy.md`, `docs/slo.md` and `ci-local.yml` once they exist (from the first release after v3.0.1). So change by hand what the answer changes in them. When a repo goes public, `SECURITY.md` must point to private vulnerability reporting instead of an email address.

### Marking a repo quiet

`-d quiet=true` rewrites the template's own `dependabot.yml` entries. Give each entry the repo added itself the same `interval: monthly` and the same `ignore` for majors. `-d quiet=false` is the way back: undo those too.

### Turning releases on or off

A repo with a managed language from before the `releases` question keeps its release workflow. If that workflow is disabled by hand (`gh api 'repos/{owner}/{repo}/actions/workflows/release.yml' --jq .state` says `disabled_manually`), suggest `-d releases=false` to the user: it removes the workflow, the release-please files, `CHANGELOG.md` and the token requirement. Restore `CHANGELOG.md` if the repo writes its own (`git checkout HEAD -- CHANGELOG.md`). In a rollout, only suggest it.

To turn releases on, pass `-d releases=true`. After the merge the user creates `RELEASE_PLEASE_TOKEN` and runs the bootstrap again, which adds the release-tag ruleset. If the repo has released before, set its current version in `.release-please-manifest.json` first. Change by hand what `SECURITY.md` says about supported versions.

### Go

- **Raise the Go floor** with `-d go_version=1.N`, which rewrites `go.mod`'s `go` line and CI's version list together, then run `go mod tidy`. Never edit `go.mod`'s `go` line alone: CI's first leg runs that exact floor with `GOTOOLCHAIN=local` and fails.
- **v2 and later:** follow the generated `CONTRIBUTING.md`, "Releasing a new major version" (`-d go_module=<path>/v2`, then rewrite the imports).

### TypeScript

- **Re-lock after every update that changes `package.json` or `pnpm-workspace.yaml`**, even without a conflict: run the `lock` command from `.github/language-profiles.json`. `copier update` doesn't do it, and CI's `pnpm install --frozen-lockfile` fails on a stale lock.
- **v2.0.0 drops the `minimatch` override.** A repo that stays on ESLint also runs `pnpm update --lockfile-only eslint @eslint/js typescript-eslint cross-spawn`, because a plain re-lock keeps the old, vulnerable versions.
- **Switch the linter** with `-d ts_linter=oxlint` (the default for new repos) or `-d ts_linter=eslint`. An update without it keeps the recorded linter. The switch swaps `eslint.config.js` and `.oxlintrc.json`, so carry the repo's own rules over, re-lock, and fix what `pnpm run lint` finds.

### The first update past v3.0.1: `docs/agent-rules.md`

The template's checks, conventions and security rules moved from `AGENTS.md` to `docs/agent-rules.md`, which every later update keeps current. `AGENTS.md` is the repo's own from then on, and this update leaves it as it is, with the old rules still in it. In the same PR:

- Remove from `AGENTS.md` each rule and command that `docs/agent-rules.md` now has. Keep every one the repo added or worded differently on purpose.
- Compare the previous render with the new one (step 5). Old template checks such as `pnpm run format` were repairs. Drop those duplicates when the managed file lists the checking form (`pnpm run format:check`) and the optional repair. Keep extra project checks such as `pnpm run test:e2e`, their setup and any stricter local rules. Check the final instructions for contradictory commands.
- Link a proven example or existing runbook for exercising the project when available. Skip placeholders.
- Add the paragraph that points to `docs/agent-rules.md`, with its two rules, from the template's new `AGENTS.md` (in the new render that step 5 makes).
- Check that `CLAUDE.md` imports both files. If the repo has its own `CLAUDE.md`, add `@docs/agent-rules.md` under `@AGENTS.md`.
- If the repo keeps its own `claude-review.yml`, name `docs/agent-rules.md` next to `AGENTS.md` in its prompt.

### Adding a language

Pass every language the repo should have, not only the new one: `-d 'languages=[typescript, rust]'`. The languages it already has stay where they are, a repo's first language goes at the root, and the others get their own folder. The update writes the new language's lockfile, or prints the command to run when its toolchain isn't installed.

- **First check that the new version has the `root_language` question** (`git -C "$scratch/template.git" show <new-tag>:copier.yml | grep '^root_language:'`). Up to v3.0.1 it doesn't, and adding a language to a repo with one moves that one: Copier deletes its files at the root, edits included, without a conflict. Don't do it there; wait for a newer release. Up to v3.0.1 the lockfile isn't written either, so run the language's `lock` command yourself.
- **Leave `root_language` out.** The update works it out, also for a repo from before the question existed. An answer that would move a language is refused, because Copier would delete the edits in its old folder.
- **`.release-please-manifest.json` conflicts once the repo has made a release.** Keep the repo's version for each language it had, and `0.1.0` for the new one. Never take `0.1.0` for a language that has released.
- **In a baseline repo, files it already had get conflict markers** where the template now writes one too: `CONTRIBUTING.md`, `package.json`, `src/`. Its own `README.md` is left alone. Combine them, and move jobs that the language's CI now covers out of `ci-local.yml`.
- **Remove an `extra_ecosystems` entry that the new language covers in its own folder,** if the repo no longer has that manifest at the root.
- **Re-apply the GitHub settings after the merge** (`repo-github-setup`): the release-tag ruleset covers the new language's tags only then.

### Removing a language, especially down to `[]`

Copier deletes every file the old answers rendered and the new ones don't, even when the repo has rewritten it. Moving a repo to a baseline (`languages: []`) therefore deletes its `package.json` or `pyproject.toml`, `README.md`, `CONTRIBUTING.md`, `docs/dependencies.md`, `docs/runbooks/` and `.claude/rules/<language>.md`. Right after the update, list the deletions and restore the project's own files:

```bash
git status --short | awk '$1 == "D" {print $2}'
git checkout HEAD -- <each file the project still needs>
```

The removed language's lockfile stays behind, because the template never rendered it. Delete it, unless the project still uses it: OSV-Scanner would go on scanning it.

Then follow the `repo-adopt` skill's rule for `ci-local.yml`: move the repo's own CI jobs out of the old `ci.yml` into it, and take the template's `ci.yml` whole (and `security.yml`, up to v3.0.1). If the repo has no `.pre-commit-config.yaml`, copy the rendered one in, because the central `repo-lint` job runs it; exclude recorded output and other files the repo keeps byte-for-byte.

## 4. Resolve conflicts

```bash
git status --short; grep -rln '^<<<<<<< ' . --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.venv
```

For each conflict, understand both sides before choosing:

- The template side is usually a pin bump (action SHA, hook rev, scanner checksum) or a hardening change. Keep it, except where the repo's pin is a newer version of the same action or hook: Dependabot moves pins between template releases, so keep the newer one. Compare the version comments, and keep pins as full SHAs with those comments.
- The repo side is usually a deliberate local change (an extra CI job, a project-specific ignore). Keep it too; combine rather than pick one.
- In `.claude/settings.json`, keep the repo's own rules, including a template rule it removed on purpose to switch a guard off, and add the template's new ones. If the update deletes `.claude/hooks/guard.sh`, check that no `PreToolUse` entry still runs it, or every command reports a missing hook.
- If a local change and a template change contradict each other (for example the template now forbids something the repo relies on), ask the user. If they keep the local way, suggest an ADR in `docs/decisions/` so the next update's reviewer knows it's on purpose.

Lockfiles: don't hand-merge them. Take one side and regenerate it with the language's `lock` command, run in its `dir`, both in `.github/language-profiles.json`.

## 5. Read what both sides changed

A merge can be clean and still wrong, and nothing marks those files. After the conflicts are resolved and before committing, run this in the repo:

```bash
bash <this skill's base directory>/scripts/compare-update.sh
```

It renders the version before the update and the one after it, each with its own recorded answers, and prints where the two renders are (`<old>` and `<new>` below). If it exits with an error, nothing was compared: fix the cause and run it again.

**The files that both the template and the repo changed.** A write-once file on the list wasn't updated: read what the template changed in it, and take what applies by hand. Read the whole diff of each other listed file (`git diff HEAD -- <file>`), not only where it conflicted, against what the template changed in it (`diff <old>/<file> <new>/<file>`).

**The template's permission rules that the repo doesn't have in the same list.** Each line is either a choice the repo made earlier or a mistake to fix. It's a choice if the repo already had the rule that way before the update (`git show HEAD:.claude/settings.json`) or its docs or decision records say so. A rule that is new in this update can't be one: put it in the template's list. This happens without a conflict marker when a repo has turned the template's `ask` list into `allow`, because the template's new `ask` rule then lands under `allow`. Name every line in the PR and in your reply: the rules you moved, and the ones the repo keeps different on purpose.

## 6. Verify and open a PR

```bash
bash <plugin root>/skills/repo-new/scripts/verify-generated.sh .
```

The plugin root is two levels above this skill's base directory.

The script runs only the template's checks. Then run the repo's own: every check command in `AGENTS.md` that `docs/agent-rules.md` doesn't have word for word. A template command with other flags is the repo's own too, and the script passing says nothing about it. Run each one like this, because a pipe to `tail` or `grep` replaces its exit code and can cut off the error:

```bash
log=$(mktemp); <command> >"$log" 2>&1; echo "exit $?"; head -n 20 "$log"; echo ...; tail -n 20 "$log"
```

- Any exit code but 0 is a failure, also when the output only says that no tests ran. Find the error that caused it in the log.
- Skip a command only if it needs a service or a secret you don't have.
- If one fails on a clean checkout of `main` too, leave it as it is.
- List every one of these commands in the PR and in your reply, with its result: passed, failed (with the error, and whether `main` fails too) or skipped (and why).

Fix failures caused by the update. If the template itself is broken, report it upstream (the `repo-template-maintain` skill covers fixing it) rather than patching around it here, or the next update conflicts again.

Commit as `chore: update repo template to <new-tag>`. With the user's go-ahead, push and open a PR. Its body has:

- the release notes of every version in between, and each action needed: done, or left for the maintainer
- new answers given, and how each conflict was resolved
- what step 5 found, including the permission rules the repo keeps different on purpose
- what blocks the merge, if anything
- whether the GitHub settings may need re-applying after the merge. They may if the update changed `docs/SETUP.md`, `.github/settings-requirements.json` or `scripts/bootstrap-github.sh` (the `repo-github-setup` skill's audit shows it). Say it in your reply too
- `Closes #<n>` for an open "Repo template update available" issue, and the PR it supersedes, if there is one

If the repo restricts GitHub Actions to an allowlist (`gh api repos/<owner>/<repo>/actions/permissions` shows `allowed_actions: selected`), it must allow every pattern under `patterns_allowed` in the updated `.github/settings-requirements.json`, or workflows such as `ci.yml` fail at startup with no logs. Through template v3.0.1 that list is incomplete, and older templates have no such file: then also allow everything else outside `actions/*` and `github/*` in the `uses:` lines of the repo's workflows and of the central workflows they call, and `oven-sh/setup-bun@*` for the Claude review. Changing the list is a repo setting: ask first. The `repo-github-setup` audit checks it.

## 7. Wait for CI

Local checks don't replace CI: `verify-generated.sh` skips tools that aren't installed. Wait for every check to finish, for example with `gh pr checks <pr> --watch` in the background (right after the push it can say that no checks are reported: start it again).

- Fix what the update caused, and push again.
- A check that also fails in `main`'s latest run, or on a clean checkout of `main` if that run is older than the cause (such as a new advisory), isn't the update's fault. Name it in the PR as what blocks the merge, and leave the fix to the maintainer. Don't accept a security risk to get past it, such as renewing an expired vulnerability ignore.
- Read the Claude review's comment too, if the repo has that review. Fix what the update got wrong, and list the rest in the PR, because the review is advisory.

The PR is ready to merge when `ci-ok` is green, it has no conflict with `main`, and step 5 is done. Otherwise its body says what blocks it.
