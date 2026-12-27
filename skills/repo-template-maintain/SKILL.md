---
name: repo-template-maintain
description: Maintain the repo-template Copier template itself. Bump pinned GitHub Action SHAs, pre-commit hook revs, checksum-verified scanner binaries and tool versions; add or change template questions and files using its [[ ]] / [% %] delimiters; run scripts/test-template.sh across every language combination; cut a template release, and roll it out to the generated repos as update PRs. Use whenever someone works inside the template repo (copier.yml, template/, test-template.sh), wants to fork it as their own org's template, add a language/tool/workflow/question to it, do the quarterly pin refresh, fix a bug found in a generated repo at the source, release a new template version, or roll out the new template version (also to continue a rollout that was interrupted).
---

# Maintain the template

Generated repos only improve when the template does, and they only see a change once it's tagged and rolled out. This skill keeps changes to the template safe: rendered correctly for every answer combination, pinned, tested, released, and brought to each active repo as a PR.

Work in the template repo (the folder with `copier.yml`, `template/`, `scripts/test-template.sh`). If the user is working from this plugin's installed copy, that's read-only cache: have them clone the template repo (or their fork) and work there.

## How the template is put together

- `copier.yml`: questions, computed values (`previous_dir`, `lang_dir`, `baseline`, `is_public`, `has_governance`, `is_oss`), and the post-generation `_tasks`. `lang_dir` maps each managed language to its folder (`lang_dir.python` is `python` or `.`). Never derive the layout from how many languages there are: one can sit at the root next to others in folders, so ask `lang_dir.<id> != '.'` (ADR 0012). Computed values aren't saved in `.copier-answers.yml`, so renaming one needs no migration.
- `includes/languages.json`: the language profiles, one object per managed language (display name, newest known version, toolchain, lock command and lockfile, registry, release-please type, Dependabot entry, and the checks AGENTS.md documents). Templates import them from `includes/languages.jinja`, whose header lists the fields; shell reads the JSON with `jq`. Each generated repo gets its own slice as `.github/language-profiles.json`, which `verify-generated.sh` runs (ADR 0006). Change a dev command, registry or ecosystem there and nowhere else.
- Delimiters are `[[ var ]]`, `[% block %]`, `[# comment #]`, chosen so GitHub Actions' `${{ }}` needs no escaping. Never use `{{ }}` for template logic.
- Only files ending in `.jinja` are rendered; the suffix is stripped. A file containing template tags but without `.jinja` is copied verbatim and ships unrendered tags (the test script catches this).
- Conditional files and folders use the tag in the *name*: `[% if agentic %]evals[% endif %]`. An empty rendered name means the file is skipped.
- `trim_blocks` and `lstrip_blocks` are on, so a `[% if %]` on its own line leaves no blank line. Use `[%+ ... %]` or `+%]` where you need to keep the whitespace (see `docs/SETUP.md.jinja`).
- `template/docs/SETUP.md.jinja` is the manual checklist. A GitHub setting is one entry in `template/.github/settings-requirements.json.jinja` (its header lists the fields), plus its line in SETUP.md: `template/scripts/bootstrap-github.sh.jinja` reads the rendered JSON to apply it, and to check it with `--check`, which the `repo-github-setup` audit runs (ADR 0005). Keep settings in the requirements file. The template embeds the validation and comparison functions from `includes/github-settings.jq` in the bootstrap script. A secret is one entry in `includes/secrets.jinja` and nothing else; SETUP.md, secrets.md and `.github/secret-requirements.json`, which bootstrap reads, are rendered from it (ADR 0003). `scripts/test-github-settings.sh` runs bootstrap's apply, dry run and check against recorded GitHub API responses in `tests/github-settings/`; a new kind of entry or a new API answer needs a test there.

- `template/scripts/template-update-check.sh` is the weekly check: `template-update.yml` only runs it. It copies tag messages into an issue in each repo that is behind, so it depends on their form ("Release" below). `scripts/test-template-update-check.sh` runs it offline, with a local template and the fake `gh` in `tests/template-update-check/`. A change to what it writes needs a test there.

## Changing things

**Adding a question:** add it to `copier.yml` with `help`, a sensible `default` (often derived from `visibility`), and `when` if it only applies to some languages. Existing repos get it on their next `copier update` with the default unless they pass `-d`, so pick a default that keeps today's behaviour. Document it in the README "Questions" table and in `skills/repo-new/references/choosing-answers.md`.

**Changing a write-once file** (`_skip_if_exists` in `copier.yml`: `AGENTS.md`, `README.md`, `SECURITY.md` and others, ADR 0013): the change reaches new repos only. A rule that every repo has to get goes in `template/docs/agent-rules.md.jinja`. If an existing repo needs the change to a write-once file too, say so in the release's `Action needed:` line.

**Adding a managed language:** start with its profile, one object in `includes/languages.json`. Its key is the language's id, which is also its `languages` choice, its folder when it isn't at the root, its CI job id and its release-please component, so pick one that works as all four. The profile gives it its AGENTS.md commands, its verify checks, its Dependabot entry, its lock step at copy, the deny rule against hand edits to its lockfile, its release-please type and its registry in SETUP.md. What stays per-language by necessity: its questions in `copier.yml` (with `when: "[[ '<id>' in languages ]]"`), the starter files under `template/[% if '<id>' in languages %][[ lang_dir.<id> ]][% endif %]/`, its `.claude/rules/` file, its job in `ci.yml.jinja` (a central workflow with its own inputs), its publish job in `release.yml.jinja`, its pre-commit hooks, `.gitignore` block and `format.sh` arm, and the prose in README, `docs/dependencies.md` and `docs/verify.md`. Then add an answer set for it: a row in the `ANSWER_SETS` table at the top of `test-template.sh`.

**Adding a workflow job:** `permissions: {}` at the workflow level, the narrowest per-job permissions, no job that both runs the project's code and holds credentials (ADR 0008), `persist-credentials: false` on checkout, a `timeout-minutes`, every action pinned to a full SHA with a `# vX.Y.Z` comment, no `pull_request_target`, no `${{ }}` of untrusted input inside `run:` (pass it through `env:`). If the job should block merges, add it to `ci-ok`'s `needs`. zizmor and actionlint enforce most of this.

**Bumping pins** (quarterly, or when a security fix lands):

```bash
bash <this skill's base directory>/scripts/list-pins.sh <template root>
```

It lists every pinned action, hook, scanner binary, `uvx`/`pnpm dlx` tool version and toolchain default, with the latest upstream release and an `<- update` marker. For each one you bump:

- Development tools live in `scripts/dev-tools.json`. Update the skills’ standalone PyYAML and Copier pins in the same change. `./scripts/test.sh tools` checks them.
- Actions: `scripts/action_pins.py` in this skill reads each external `uses:` line for the inventory, validation and central pin updates. Keep the SHA and exact version comment on that line. To refresh, resolve the tag to its commit, `gh api repos/<owner>/<repo>/commits/<tag> --jq .sha` (this dereferences annotated tags; the tag object SHA is not what `uses:` needs). Replace every occurrence and the version comment. Read the release notes for breaking input changes.
- pre-commit hooks: same SHA lookup; keep the `# frozen: vX` comment format. Update both the root `.pre-commit-config.yaml` and `template/.pre-commit-config.yaml.jinja` where the hook appears in both.
- Gitleaks / OSV-Scanner (in `ZeleMate/workflows`, `security.yml`): update `*_VERSION` and `*_SHA256` together, taking the hash from the release's published checksums file for the exact asset the workflow downloads, never from hashing a download yourself without comparing.
- Copier: generated repos run it from `.copier` (`template-update.yml`, and `copier update` in the `repo-template-update` skill), locked in their own `uv.lock`, which Dependabot moves. What the template controls is the floor, `copier>=X` in `template/.copier/pyproject.toml.jinja`: raise it to the newest release that's past the cooldown, so new repos' locks and the oldest version Dependabot can leave behind stay current. The skills pin the Copier they run themselves (`uvx ... copier@X.Y.Z` in `repo-new`, `repo-adopt`, and `repo-template-update`'s pre-v0.4.0 fallback, which is also in its `scripts/compare-update.sh`): move them all to the same release in the same pass, and keep them at or above the floor. Raise `_min_copier_version` in `copier.yml` only when the template starts using a newer Copier feature, and never above that floor, or repos on the floor can't update.
- Eval script (`template/[% if agentic %]evals[% endif %]/run.py`): its dependencies are hash-locked in `run.py.lock` next to it, which neither `list-pins.sh` nor Dependabot tracks. Re-lock it each pin refresh with `uv lock --script run.py --upgrade` (it keeps a 7-day cooldown), bump the `inspect-ai` pin there if needed, and let `test-template.sh` run the mock evals against the new lock. An unlocked script once broke when a transitive dependency shipped an incompatible major version.
- Central workflows (`ZeleMate/workflows`): the CI and security jobs, their action pins, the Gitleaks and OSV-Scanner checksums and the pre-commit/diff-cover/Semgrep lock live in that repo, not here. Change them there, cut a central release, then run `./scripts/bump-central-pin.sh vX.Y.Z` here. Move the template's pin only for a central major, or when the template writes an input that only a newer central release accepts; Dependabot carries generated repos through the rest. A central major needs a template release with the caller edits, because Dependabot ignores majors of `ZeleMate/workflows`.
- Keep the standalone actionlint version in this repo's CI in sync with its pre-commit hook. Verify the Linux amd64 archive against the upstream release checksums and update both the version and SHA256.
- Central Go pins (in `ZeleMate/workflows`): golangci-lint's `GOLANGCI_LINT_VERSION` and `GOLANGCI_LINT_SHA256` in `go.yml`, like Gitleaks and OSV-Scanner, and govulncheck and gocover-cobertura in `tools/go/go.mod`, which Dependabot keeps current there. The template's own CI installs the same golangci-lint (`list-pins.sh` shows it as a `binary` row): keep the two equal.
- Newest known versions (Python and Go): one edit each, the `newest` value in `includes/languages.json`, e.g. `"go": {"newest": "1.28"}`. That moves the top of the generated CI version list, the Go that builds release binaries, the template's own CI Go and the `test-template.sh` expectations; `list-pins.sh` shows both as `default` rows. Nothing else restates them, so don't add a copy: Jinja imports them from `includes/languages.jinja`, and shell reads the JSON with `jq`.
- **At each Go release, in this order:** first move the central golangci-lint pin to a build made with the new Go (its release notes say which Go built it) and cut a central release; only then raise Go's `newest`. The other way round turns every Go repo's CI red, because golangci-lint can't lint code for a Go newer than it was built with.
- Respect the same cooldown the template imposes on generated repos: don't adopt a release younger than about 7 days unless it's a security fix.

## Test

```bash
./scripts/test.sh
./scripts/test-template.sh <outdir>
./scripts/test-compatibility.sh <separate-outdir>
```

`test.sh` runs every quick offline test at once: start there. `test-template.sh` generates every answer set in the `ANSWER_SETS` table at its top from `HEAD`, and runs `skills/repo-new/scripts/verify-generated.sh` on each: the same checker the skills run on a real repo (actionlint, zizmor, pre-commit, the merge gate, Semgrep, osv-scanner, unrendered tags and the real toolchains). On top of that it asserts things about the template itself, copier-updates the rows flagged `update` from the newest tag and compares them with a fresh copy, and checks that verify fails on a deliberately broken repo. Each answer set is one row and nowhere else: assertions name a set through `at <name>`, which stops the script on a name the table doesn't declare, and loops over all sets read the table. Put checks that apply to real generated repos in the verifier. For template-only checks, use `tests/template/check_rendered.py` for read-only assertions across answer sets and `test-template.sh` for probes that edit a copy. `tests/template/test_runner.sh` tests argument handling and failed workers. The full suite needs Python 3.10+, uv, pnpm, node and jq; cargo, go, golangci-lint, actionlint, zizmor and osv-scanner are optional and skipped when missing — say which were skipped when reporting, because a skipped Rust or Go run proves nothing about that language.

The coverage check reads the rendered answers and conditional paths. Cover new choices and both sides of each conditional question and file name in the answer sets. The compatibility script runs the current verifier on the latest two releases, upgrades a generated repo with local edits and migrates an older answer file. Use a full clone with tags. See the compatibility policy in CONTRIBUTING.md.

## Release

A tag means a template release: `copier update` and the weekly check in each generated repo both look for a newer tag.

### When

- **It needs something worth taking:** at least one change to what a generated repo does or is protected from. The user decides, when releasing. Comments, docs, lint fixes and pins that Dependabot already moves wait on `main` for the next release.
- **At most one every two weeks,** counted from the newest tag. Two things skip the wait: an exploitable flaw in a copied file, and a template bug that breaks generated repos (it fails their checks, blocks their updates or breaks a script they run). A new feature or language doesn't.
- **An early release takes everything** that is waiting on `main`, and the two weeks start again.
- **A change to the plugin only gets no tag.** Bump `version` in `.claude-plugin/plugin.json` with it. The plugin's version and the template's are independent. Skills therefore reach users ahead of the template, so a skill change must work with the newest tagged template, not only with `main`.

### How

1. Commit with Conventional Commits (`feat:` new capability, `fix:` bug in generated output, `chore:` pins). A change that needs action in generated repos beyond `copier update` (a new secret, a renamed question) is breaking: `feat!:`, and it goes in the tag's action line. A major needs nothing else.
2. Write the tag message in this form, because the weekly check copies it into issues in other repos:

   ```text
   v2.2.0: <summary>

   Action needed: none

   - <change> (ZeleMate/repo-template#151).
   ```

   - The action line is exactly one line and starts with `Action needed: `. It says what a generated repo needs beyond the update itself (a new secret, a re-lock), or `none`.
   - Write PRs and issues in full, `ZeleMate/repo-template#151`. A bare `#151` would link to the generated repo's own issue.
   - Put names that start with `@`, such as `` `@eslint/js` ``, in backticks, or the issue mentions a GitHub user.
3. With the user's go-ahead, tag semver from the latest tag, `git tag -a vX.Y.Z -F <message file>`, and push the tag.
   Then publish it as a GitHub release with the same notes: `gh release create vX.Y.Z --verify-tag --notes-from-tag --title "$(git tag -l vX.Y.Z --format='%(contents:subject)')"`. Mark it latest; the release page is where people outside the generated repos read what changed.
4. Roll it out, as below. The weekly check only catches a rollout that was skipped.

## Roll out a release

The last step of a release: after one yes from the user, bring each active repo, one at a time, to an update PR that is ready to merge. A person merges. Run it from the template repo. Nothing is stored: read what is left from GitHub each time, so to continue an interrupted rollout, start it again.

### 1. Find the repos

```bash
gh repo list <owner> --source --no-archived --limit 1000 --json nameWithOwner --jq '.[].nameWithOwner' | while read -r r; do
  answers=$(gh api "repos/$r/contents/.copier-answers.yml" -H 'Accept: application/vnd.github.raw' 2>&1) ||
    { case "$answers" in *"HTTP 404"*) ;; *) echo "$r can't be read: $answers" ;; esac; continue; }
  grep -qE '^_src_path: .*[:/]<owner>/repo-template(\.git)?$' <<<"$answers" || continue
  if grep -qx 'quiet: true' <<<"$answers"; then echo "$r $(sed -n 's/^_commit: //p' <<<"$answers") quiet"; continue; fi
  echo "$r $(sed -n 's/^_commit: //p' <<<"$answers") $(gh api "repos/$r/actions/workflows/template-update.yml" --jq .state 2>&1)"
done
```

It prints each generated repo, its template version, and `quiet` or the state of its weekly check, which says whether the repo is active:

| State | Meaning |
|---|---|
| `active` | Active repo: in the rollout |
| `quiet` | Quiet repo (its `quiet` answer): left out, unless the release fixes an exploitable flaw that affects it |
| `disabled_manually` | Quiet repo from before that question: left out, unless the release fixes an exploitable flaw that affects it |
| `disabled_inactivity` | GitHub switched the schedule off after 60 idle days, which doesn't mean quiet. In the rollout, and the plan offers to enable the check again |
| anything else, or an error | Unknown: list it in the plan and ask the user |

Leave out the repos that are already on the new release. A repo with an open PR to it was reached by an earlier run of this rollout: finish that PR if it needs it, and don't replace it.

### 2. Show one plan and wait for a yes

- **What is behind:** active repos with an overdue release (two weeks after the tag date of the oldest release the repo hasn't taken), and update PRs that haven't been merged.
- **Each repo in the rollout:** its version now and after, active or quiet, and the action needed.
- **The release notes** of every version in between.
- **New template questions,** with a suggested answer for each repo, or "none".
- **Open update PRs that will be replaced** (step 3).
- **For a security fix:** which quiet repos have the flaw, and how you know. The user confirms the list.

The yes covers a branch, ordinary pushes and a PR in each listed repo, plus the replaced PRs and re-enabled checks the plan names. It doesn't cover merging, GitHub settings, secrets, or a repo that isn't listed. The yes to push the tag was a separate one.

### 3. Update each repo, one at a time

Work in a fresh clone in a scratch folder, not in the user's own checkout. That session doesn't load the repo's Claude Code rules, so first read its `AGENTS.md` and its decision records, which say what the repo keeps out of the template on purpose. Then follow the `repo-template-update` skill, whose limits (never force-push, merge, or change secrets or rulesets) hold here too.

- **You may** resolve conflicts, re-lock dependencies, run the local checks, wait for CI, and fix failures the update caused.
- **You may not** fix what already fails on `main`, or accept a security risk, such as renewing an expired vulnerability ignore.
- **An older update PR is still open:** replace it, so that each repo has at most one. Start the new branch from the old PR's last commit, which keeps its conflict decisions, merge `main` into it, and update to the new release. The new PR says what it supersedes. Then close the old one with a link to it.
- **A quiet repo with the flaw** gets the full update, not a hand-patched fix, which would conflict with its next update. Keep it quiet: pass `-d quiet=true` if the new release has that question and the repo hasn't recorded it.

When an update gets stuck:

| Cause | How to tell | What to do |
|---|---|---|
| A conflict you can't settle | The repo and the template contradict each other, and neither the repo's docs nor its decision records say which wins | Ask the user. Never push conflict markers. Go on with the other repos |
| `main` was already red | The same check fails in `main`'s latest run, or on a clean checkout of `main` if that run is older than the cause, such as a new advisory | Open the PR, name the blocker in it, and leave the fix to the user. Go on with the other repos |
| The template itself is wrong | The failure comes from a file as the template wrote it, so other repos would hit it too | Stop the whole rollout. Leave the PRs it opened open, each with a new first line that says not to merge it and why. The fix goes out as an early release, whose rollout replaces them |

### 4. Report

One line per repo: the PR, ready or blocked and by what, and what the user still has to do (merge, an action from the tag message, re-apply the GitHub settings). Name the repos you didn't reach.

## Forking for another org

Someone adopting this for their own org should fork it, and fork `ZeleMate/workflows` too if they want to own their CI code. Then: point the central workflow calls at their copy (the `uses:` lines in `template/.github/workflows/ci.yml.jinja`, the `ZeleMate/workflows*` patterns in `template/.github/dependabot.yml.jinja`, and the `ZeleMate/*` entry of the action allowlist in `template/.github/settings-requirements.json.jinja`), change the canonical source in `skills/repo-new/references/template-source.md` and the marketplace/plugin manifests in `.claude-plugin/`, revisit defaults in `copier.yml` (visibility, reviewers, quality platform), run `test-template.sh`, and tag a first release. Generated repos record the fork as `_src_path`, so updates come from the fork from then on.
