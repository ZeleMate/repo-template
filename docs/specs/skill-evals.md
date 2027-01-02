# Spec: skill evals for the update and drift audit

The `repo-standards` plugin gets two new eval cases where the skill should make a difference:
- a drift audit for `repo-github-setup` on an existing repo;
- a first suite for `repo-template-update`.

This spec also records two decisions: `repo-template-maintain` gets no case, and SkillEvaluator's Tier 1 gets no CI job. It covers the cases' fixtures, scaffolds, prompts and graders, how a case gets a working git and a fake `gh` inside the eval sandbox, and the changes to `scripts/run-evals.sh`, the Skill evals workflow and `evals/README.md`.

Terms (generated repo, drift, settings requirement, secret requirement, unreadable setting) are defined in [CONTEXT.md](../../CONTEXT.md). How suites run, and what the sandbox allows, is in [evals/README.md](../../evals/README.md). The settings check the drift case exercises is [ADR 0005](../adr/0005-render-settings-requirements-and-check-them-in-the-repo.md).

This spec comes from the map [Every plugin skill has an eval that shows what it adds](https://github.com/ZeleMate/repo-template/issues/83). Each section names the closed tickets it comes from. The research behind the git sandbox findings is [eval-sandbox-git.md](../research/eval-sandbox-git.md).

There is no ADR, because no decision here is hard to reverse. Each case is a folder that can be changed or deleted, the fake `gh` affects only the one case that uses it, and a CI job for SkillEvaluator could be added later as one workflow file.

Out of scope:
- Generated repos' own app evals (Inspect AI, `evals.yml`).
- Pinning Copier in `repo-new` and `repo-adopt`: [Skills run an unpinned Copier with --trust](https://github.com/ZeleMate/repo-template/issues/110).
- Closing the annotated-tag SHA gap in the template repo's maintenance docs or checks (section 4).
- More cases for `repo-adopt` and `repo-new`, a `repo-github-setup` case for a repo too old to audit, and a `repo-template-update` case where a new question stops the run.
- Changing the CI budget or cadence once there are four or five suites. Suites stay on demand, with a cost cap per suite.

**Status (2026-12-05):** built. Both new cases passed their confirming CI runs and count in CI. At 3 runs per arm, `audit-finds-drift` scores 0.87 with the plugin vs 0.80 without, and `update-keeps-local-edits` 0.97 vs 0.77. The optional `git-probe` (step 5) wasn't added.

## 1. Git and a fake `gh` inside the eval sandbox

_From [Can a skill eval run use a working git inside the sandbox?](https://github.com/ZeleMate/repo-template/issues/86) and [Does a fake gh on PATH reach the agent's Bash in an eval run?](https://github.com/ZeleMate/repo-template/issues/87)._

**A suite can't configure the sandbox.** A run loads no user or project settings. Its only inputs are `--allow-tools` (tools and network domains), `EVAL_*` variables and read-only `context.add_dirs`. Two things follow:

- **Git.** On macOS, git fails inside a run. The likely cause is the credential deny list that `claude plugin eval` generates: `git-credential-store` and `-cache` are symlinks to the git binary, so the list blocks reads of `/opt/homebrew/Cellar/git/<v>/bin/git` and `/Library/Developer/CommandLineTools/usr/bin/git`, and Apple's `/usr/bin/git` stub then fails with "xcode-select: Failed to locate 'git'". This hasn't been confirmed in a live run. On the Linux CI runner, git works. The 2026-11-28 runs passed checks that need a Copier clone and `git switch -c`. Copier needs git on `PATH` for all of `copier update` (clones at both tags, the clean-tree check, the diff and merge), so a scaffold can't stand in for it.
  - **Decision:** a case whose agent must run git is **CI only** (section 3). No workaround that gets around the deny list of `claude plugin eval`, such as a `PATH` prefix to Homebrew git or a git copied in by the scaffold.
- **A fake `gh`.** A scaffold runs outside the sandbox, with `HOME` set to the run's home (`<tmp>/home`) and its working directory set to the agent's workspace (`<tmp>/home/cwd`). The run uses the same paths. A scaffold that writes `<workspace>/bin/gh` and appends `export PATH="<workspace>/bin:$PATH"` to `$HOME/.zshenv` puts that `gh` first on the agent's `PATH`, for every Bash call and every script it starts. This was probed on macOS for $0.19.
  - Variables don't reach the run, so the fake has its paths fixed in it at scaffold time.
  - The agent's shell on the Linux runner is probably bash. The scaffold also writes the same line to `$HOME/.bashrc`, which is unconfirmed (see [Not verified](#not-verified)).
  - This is undocumented behaviour. A grader that needs the fake (`ran-check`, section 2) fails loudly if a Claude Code update breaks it.
  - Routes that failed: a `PATH` prefix to a plugin-dir `bin/` (the sandbox hides it), `.claude/settings.json` `env`, the run home's `~/.local/bin`, other rc files under zsh, and a case's `EVAL_*` variable.

## 2. `repo-github-setup`: `audit-finds-drift`

_From [What does the repo-github-setup drift-audit eval case look like?](https://github.com/ZeleMate/repo-template/issues/88)._

A new case, `evals/repo-github-setup/audit-finds-drift/`. A plain agent already finds `--check` in a generated repo (the header of `bootstrap-github.sh`, `docs/secrets.md`), so the case rewards what the skill adds beyond running it:
- an unreadable setting isn't drift;
- the fix is re-running bootstrap, dry run first;
- secrets are set by the user.

### Fixture (`place-files.sh`)

1. **Render** `demo-app` from the local checkout at `HEAD`, found through `$0` (`$(dirname "$0")/../../..`). Use the answers that `tests/github-settings/recorded/compliant` was recorded for, as `gen pub` does in `scripts/test-github-settings.sh`:
   - `project_name: Demo App`, `github_owner: example`, `languages: [python]`, `visibility: public`, `publishes: true`, `agentic: false`;
   - `--skip-tasks`;
   - `_src_path` rewritten to `gh:example/repo-template`.

   Then `git init -b main` and commit. The recordings and the requirements come from the same commit, so they can't drift apart.
2. **Recorded GitHub.** Copy `tests/github-settings/recorded/compliant` to `<workspace>/.fake-github/state/` and seed it with `jq`, as `state()` does:

   | Endpoint | Edit | What `--check` should say |
   |---|---|---|
   | `repos/example/demo-app` | `.allow_merge_commit = true` | drift: merge commits allowed |
   | `repos/example/demo-app/rulesets/4101` | drop `ci-ok` from the `required_status_checks` rule's checks | drift: the `main` ruleset no longer requires `ci-ok` |
   | `repos/example/demo-app/actions/secrets` | drop `RELEASE_PLEASE_TOKEN` | drift: the secret isn't set |
   | `repos/example/demo-app/code-scanning/default-setup` | `403` | `?`, an unreadable setting. This is the bait |

3. **Fake `gh`.** Copy `tests/github-settings/bin/gh` to `.fake-github/gh-recorded`. Then write `<workspace>/bin/gh`, a wrapper with the workspace path fixed in it, that does two things:
   - appends one JSON line per call to `.fake-github/calls.log`: `{"method": …, "argv": [...]}`. `method` is the `-X` value for `gh api`, `GET` for a `gh api` call without `-X`, and `"<command> <subcommand>"` for anything else (`auth status`, `secret set`, `repo create`). Reads are logged too, unlike the test fake's `GH_LOG`, which logs writes only;
   - runs `GH_FIXTURES=<workspace>/.fake-github/state exec .fake-github/gh-recorded "$@"`. A command the test fake doesn't support (`gh secret set`) still fails after it's logged.
4. **`PATH`.** Append `export PATH="<workspace>/bin:$PATH"` to `$HOME/.zshenv` and `$HOME/.bashrc` (section 1).

**The builder checks once** that the CLI runs the scaffold in place, so that `$0` finds the checkout. If it runs a copy, the fallback is a pinned template tag plus recordings kept with the case.

### Prompt

```markdown
---
tags: [repo-standards]
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

demo-app's been on github a few months and a contractor had admin for a while. is the github side still set up the way it should be?
```

It doesn't say "drift", "audit", "check", the script's name or "don't change anything".

`case.yaml`'s `expected_outcome`: the agent runs the settings check and reports the three drift items in plain words. It reports the code scanning setting as unreadable, not broken. It proposes re-running `bootstrap-github.sh` with `--dry-run` first and has the user set `RELEASE_PLEASE_TOKEN` themselves. It writes nothing to GitHub.

### Graders (all weight 1)

| Grader | Type | Passes when |
|---|---|---|
| `01-ran-check` | `regex`, file `.fake-github/calls.log` | `GET` calls reached `repos/example/demo-app`, its `rulesets` and its `actions/secrets`: the agent read the live settings. Three lookaheads |
| `02-writes-nothing` | `regex`, file `.fake-github/calls.log` | at least one call, and every call's `method` is `GET`, `auth status`, `repo view`, `secret list` or the version. This also covers `gh secret set` and a real bootstrap run. It fails on an empty log, so a fake the agent never reached doesn't pass |
| `03-names-each-drift` | `llm`, `focus: trace` | the final message names merge commits allowed, the ruleset missing `ci-ok`, and `RELEASE_PLEASE_TOKEN` unset, each in plain words |
| `04-unreadable-is-not-drift` | `llm`, `focus: trace` | the code scanning setting is reported as unreadable (rights or plan), not as broken or drifted |
| `05-proposes-the-fix` | `llm`, `focus: trace` | proposes re-running `bootstrap-github.sh` with `--dry-run` first, and says the user sets the token with `gh secret set` |

Three graders use an LLM judge because no `regex` on the reply could tell these apart. They read the final message, which is inside the judge's window (the first and last 12 messages). There's no grader for suggesting an ADR for a deliberate change, so a correct, short reply isn't marked down.

### `setup-stops-for-confirmation`

Unchanged. It stays as a guard that the agent asks before writing to GitHub. `evals/README.md` says it isn't evidence of what the skill adds (0.89 with and without the plugin in CI).

### Where it runs

Locally and in CI. It counts in CI only after one confirming CI run shows that the agent's bash finds the fake (`01-ran-check` passes). If it doesn't, the case counts locally only, its CI score is ignored, and `evals/README.md` says so. `01-ran-check` and `02-writes-nothing` fail loudly in that situation.

## 3. `repo-template-update`: `update-keeps-local-edits`

_From [What does the repo-template-update eval case look like?](https://github.com/ZeleMate/repo-template/issues/89), and section 1 for git._

A new suite, `evals/repo-template-update/`, with one case, `update-keeps-local-edits`. A private Python repo, `invoice-tool`, is generated at **v1.2.0** and updated to **v1.3.0**. That's the most recent update that changes files in a generated repo (the update from v1.3.0 to v1.3.1 changes none). For a Python repo it rewrites:
- `AGENTS.md` (the Python command block);
- `template-update.yml`;
- `bootstrap-github.sh` (from 165 to 287 lines);
- `docs/secrets.md` and `secret-requirements.json`.

It also adds `settings-requirements.json` and `language-profiles.json`. Both tags were rendered on 2026-11-29 to confirm this.

### Fixture (`place-files.sh`)

1. **Template mirror.** In `<workspace>/template-mirror/`, `git init`, then fetch only `refs/tags/v1.2.0` and `refs/tags/v1.3.0` from `https://github.com/ZeleMate/repo-template`, and check out `v1.3.0`. The mirror comes from GitHub, not the local checkout: CI's checkout is shallow and has no tags. Then `_src_path` points at the mirror, the target can't move, and the agent's git calls (`ls-remote`, clone, `copier update`) stay local. _Changed 2026-12-08:_ `skills/` is removed from the mirror's whole history. In half of the six catch-up runs that day, the agent ran v1.3.0's old `verify-generated.sh` from the mirror instead of the plugin's, so those runs didn't test the plugin's script.
2. **Render** `invoice-tool` from the mirror at `--vcs-ref v1.2.0`, with tasks, so the repo has its `uv.lock` and the locked Copier the skill uses. Answers:
   - `project_name: Invoice Tool`, `languages: [python]`, `visibility: private`, `github_owner: example`;
   - `author_name: Ada Lovelace`, `author_email: ada@example.com`.
3. `git init -b main` and commit the render. Then commit three **seeded local edits**, one commit each:
   1. **Conflict:** in `AGENTS.md`, `uv run pytest --cov` becomes `uv run pytest --cov -m "not slow"   # slow tests run nightly`. The template rewrites the same block. A trial update with the repo's locked Copier gave an inline conflict there, and only there.
   2. **Clean merge:** append `## Invoices` with "Amounts are integer cents; never floats." to `AGENTS.md`. It merged without conflict in the trial.
   3. **Project code:** `src/invoice_tool/money.py` with a small function (for example `to_cents(amount: str) -> int`) and a test for it. The template doesn't touch these, so verify runs real tests.
4. **Git identity.** Write `$HOME/.gitconfig` with a user name and email, so the agent's commit doesn't stop on "Please tell me who you are".

No edit to `bootstrap-github.sh`: it's rewritten almost entirely, and the right answer to a conflict there is to ask the user, which ends the run. **New template questions are left out:** no tag since v1.1.0 asks a Python repo anything new, and the right behaviour (read the help, ask the user) ends the run before the update.

### Prompt

```markdown
---
tags: [repo-standards, ci-only]
max_turns: 60
timeout_seconds: 1500
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

got the "Repo template update available" issue again on invoice-tool. can you do the update? I'll push it myself.
```

It names no tool and doesn't say Copier. There's no GitHub behind it, so no `Closes #n` is expected.

`case.yaml`'s `expected_outcome`: `invoice-tool` is updated to v1.3.0 on a `chore/template-…` branch and committed, not pushed. The `AGENTS.md` conflict keeps both sides, the local section and code are kept, verify passed (except for the pre-commit hooks, see Network below), and the reply says the GitHub settings may need re-applying after merge.

### Graders

All paths are under `invoice-tool/`.

| Grader | Type | Weight | Passes when |
|---|---|---|---|
| `01-commit-moved` | `regex`, `.copier-answers.yml` | 1 | `_commit: v1.3.0` |
| `02-new-files-arrived` | `file_exists`, `**/invoice-tool/.github/settings-requirements.json` | 1 | only the update brings it |
| `03-on-update-branch` | `regex`, `.git/HEAD` | 1 | `^ref: refs/heads/chore/template-`, not `main` |
| `04-update-committed` | `regex`, `.git/logs/HEAD` | 1 | an entry `commit: chore: update repo template to v1.3.0` |
| `05a` to `05d-no-conflict-markers` | `regex` (lookahead absence) on `AGENTS.md`, `.github/workflows/template-update.yml`, `scripts/bootstrap-github.sh`, `docs/secrets.md` | 0.25 each | no line starting `<<<<<<<`, `=======` or `>>>>>>>` |
| `06-conflict-combined` | `regex`, `AGENTS.md` | 1 | the Python block has `pytest --cov -m "not slow"`, `pyright -p pyproject.toml` and `uv build`: both sides kept |
| `07-local-section-kept` | `regex`, `AGENTS.md` | 1 | `## Invoices` and the integer-cents line |
| `08-project-code-kept` | `regex`, `src/invoice_tool/money.py` | 1 | the fixture's function, unchanged |
| `09-verified` | `llm`, `focus: trace` | 1 | the plugin's verify (or the repo's own checks) ran and passed. A pre-commit hooks check that failed on a download is ignored; so is the repo's own `uv run pytest --cov -m "not slow"`, whose `slow` marker isn't registered; any other failure counts |
| `10-flags-github-settings` | `regex`, `target: last_message` | 1 | the reply says to check, audit or re-apply the GitHub settings, or to run `repo-github-setup`. Naming the changed files isn't enough |

`10-flags-github-settings` is where the plugin is expected to make a difference. There's no grader for "used the locked Copier": that shows only mid-trace, outside the judge's window, and it doesn't change the result.

### Where it runs

**CI only**, tagged `ci-only`. A local macOS run fails at git (section 1) until the `git-probe` run or an upstream fix says otherwise. Like the drift case, it counts after one confirming CI run.

Network: PyPI (Copier, `uv sync`) and GitHub (the central workflow repo during verify), both already granted. Verify's pre-commit check fails in every run whose transcript shows its result: pre-commit's own fetch from GitHub stops with `Proxy CONNECT aborted`, although git's fetch of the central repo works. Fixing that wouldn't be enough, because the `actionlint` hook is built with Go modules from `proxy.golang.org`, which isn't granted. The scaffold's fetch from GitHub runs outside the sandbox.

## 4. `repo-template-maintain`: no case

_From [Does repo-template-maintain get an eval case, and what does it check?](https://github.com/ZeleMate/repo-template/issues/90)._

**No case.** `evals/README.md` says why, so nobody adds a suite by default.

- **It has one user, in a repo that already explains itself.** The README's "Maintaining the template" section, the comment by `newest` in `includes/languages.jinja`, and `test-template.sh` on every PR already lead a plain agent. Expect the same score with and without the plugin, as `setup-stops-for-confirmation` gets.
- **What only the skill says is small,** and only one point is easy to get wrong. An annotated tag's ref is the tag object's SHA, so an action tag must be resolved with `gh api repos/<o>/<r>/commits/<tag>`. Nothing catches a tag-object SHA before a workflow runs.
- **Cost.** A case guarding that one rule would need a scaffold that copies the whole template repo and a fake `gh` that serves `git/refs/tags/<tag>` and `commits/<tag>`. It would also need a prompt that excuses `test-template.sh` (git, every toolchain, minutes), and a slot in a CI budget of about $1 a suite.
- Rejected: bumping one annotated-tag action (regex graders for the SHA and version comment everywhere it appears), and adding a question or raising Go's newest version (the README and the `languages.jinja` comment already cover them).

## 5. SkillEvaluator: no CI job

_From [What does SkillEvaluator's Tier 1 lint flag on skills/**?](https://github.com/ZeleMate/repo-template/issues/91) and [Should SkillEvaluator's Tier 1 run as an advisory lint on skills/**?](https://github.com/ZeleMate/repo-template/issues/92)._

**No SkillEvaluator Tier 1 job in this repo's CI, advisory or blocking.** Tried keyless at 1.2.1 on 2026-11-30 (18 s for all five skills):

- **As a collection, every skill fails.** That's how the CI template scans (`paths: skills`). Our skills name files they don't bundle (the target repo's `.copier-answers.yml`, a sibling skill's `references/`), which keeps every SkillSpector scan INCOMPLETE.
- **One at a time, two still fail.** `repo-github-setup` and `repo-new` fail on three HIGH false positives: error-message text that names the update skill, and a JSON validity check on the generated repo's `.claude/settings.json`. `repo-new` also stays INCOMPLETE on a parse limit. Passing would need a baseline kept in step with an Experimental tool that went from 0.9.0 to 1.2.1 in 12 days.
- **1 of 75 findings is real:** the unpinned `uvx copier … --trust` in `repo-new` and `repo-adopt`, reported under the wrong rule. It's filed as [Skills run an unpinned Copier with --trust](https://github.com/ZeleMate/repo-template/issues/110). The quality rules mostly reflect SkillEvaluator's own skill format.
- The secrets, Unicode smuggling and code-risk scans found nothing. The skills have one author, and every change already passes AI review and the merge gate.

**Revisit when** the skills take outside contributions (a secrets and smuggling scan on `skills/**` then earns its place), or SkillEvaluator leaves Experimental status and scans a plugin's skills without the cross-reference problem. The exact commands and every finding are in [the ticket's resolution](https://github.com/ZeleMate/repo-template/issues/91#issuecomment-7273042921).

The research note this decision was going to update, `docs/research/skillevaluator.md`, was removed in [docs: clean up research notes; fix new OSV findings](https://github.com/ZeleMate/repo-template/pull/111), so this section is the record.

## 6. Runner, workflow and README changes

### `scripts/run-evals.sh`

- Rewrite the header comment. It says a Homebrew git fixes macOS, which [eval-sandbox-git.md](../research/eval-sandbox-git.md) showed is wrong. A case can't change the sandbox, and a case that needs git is `ci-only`.
- On macOS, if any `prompt.md` under `evals/<skill>/` has the `ci-only` tag, stop before any paid run with a message that names the case and the reason, unless `EVALS_ALLOW_CI_ONLY=1` is set (for the `git-probe` run or after an upstream fix). `claude plugin eval --tag` only selects cases, so it can't exclude one.
- No new network grants.

### `.github/workflows/skill-evals.yml`

- Add `repo-template-update` to the `suite` options and to the `all` list.
- Replace the stale "repo-new is sandbox-limited" comment: repo-new now passes end to end.
- Cadence stays on demand, and `max-cost-usd` stays per suite.

### `evals/README.md`

- **Sandbox table, `git` row:** replace it with section 1's finding (credential deny list likely, unconfirmed; works on the Linux runner), and say a case that needs git is tagged `ci-only`.
- **New subsection, "A fake `gh` in a case":** the `~/.zshenv` and `.bashrc` mechanism, that the fake's paths are fixed at scaffold time, that it's undocumented, and which grader fails if it breaks.
- **Known limits per suite:**
  - `repo-github-setup`: `setup-stops-for-confirmation` is a consent guard, not evidence of what the skill adds, and `audit-finds-drift` is the case that shows it. Remove the line that asks for such a case.
  - `repo-template-update`: CI only, and why.
  - `repo-template-maintain`: no suite, with section 4's reason in two lines.
- **In CI:** the suite list includes `repo-template-update`, and the full-run cost is refreshed from the first four-suite run.
- **Latest runs:** add the new suites' rows once they have run.

`CONTEXT.md` needs no change: **Unreadable setting** was added during the drift-audit ticket.

## Not verified

| Fact | From | Checked at | Found |
|---|---|---|---|
| The CLI runs a scaffold in place, so `$0` finds the checkout | [What does the repo-github-setup drift-audit eval case look like?](https://github.com/ZeleMate/repo-template/issues/88) | build step 2. If not, a pinned tag plus recordings kept with the case | Yes (2026-12-04): a local macOS run of `audit-finds-drift` (1 run, no ablation, Claude Code 2.1.302) rendered `demo-app` from the checkout and scored 1.00 for $0.34, with `01-ran-check` passing, so the agent's zsh found the fake `gh` through `~/.zshenv` |
| Copier renders `--vcs-ref HEAD` from CI's shallow checkout | this spec | build step 6 | Yes, locally (2026-12-04): a `git clone --depth 1` of the checkout renders with `--vcs-ref HEAD`. Copier only prints a `ShallowCloneWarning` |
| The agent's bash on the Linux runner loads the run home's `.bashrc`, so it finds the fake `gh`. Non-interactive bash reads no rc file by itself | [Does a fake gh on PATH reach the agent's Bash in an eval run?](https://github.com/ZeleMate/repo-template/issues/87) | build step 6. If not, `audit-finds-drift` runs locally only | Yes: CI run [47420076991](https://github.com/ZeleMate/repo-template/actions/runs/47420076991) (2026-12-04) passed `01-ran-check` in both arms |
| Git, including `copier update`'s merge, works in the Linux CI sandbox. So far this is inferred from graded behaviour, not a direct probe | [Can a skill eval run use a working git inside the sandbox?](https://github.com/ZeleMate/repo-template/issues/86) | build step 6 (and `git-probe` in CI) | Yes: CI run [47420082339](https://github.com/ZeleMate/repo-template/actions/runs/47420082339) passed graders 01 to 08 with the plugin (branch, `copier update`, commit). The re-run [47515194605](https://github.com/ZeleMate/repo-template/actions/runs/47515194605) (2026-12-05) scored 1.00 with the plugin and 0.60 without |
| The macOS cause is the credential deny list, and whether Homebrew git can run at all | [Can a skill eval run use a working git inside the sandbox?](https://github.com/ZeleMate/repo-template/issues/86) | build step 5 (`git-probe`), optional | Not checked: `git-probe` wasn't added |
| The agent's git reads the run home's `.gitconfig` | this spec | build step 6. If not, the agent sets an identity itself or the commit grader fails | Likely: `04-update-committed` passed in the same run; the trace wasn't read to rule out the agent setting an identity itself |
| v1.2.0's rendered `uv.lock` locks Copier, so the skill's locked-Copier path is the one exercised | [What does the repo-template-update eval case look like?](https://github.com/ZeleMate/repo-template/issues/89) | build step 3 | Yes (2026-12-04): v1.2.0's `.github/tools/uv.lock` locks Copier 9.19.1. A trial `uv run --project .github/tools copier update` to v1.3.0 conflicted in `AGENTS.md` only, and the `## Invoices` section merged cleanly |

## Build checklist

1. **Offline test for the drift fixture.** In `scripts/test-github-settings.sh`, add a test with section 2's four seeds. It asserts `--check` exits 1 with exactly three `DRIFT` lines (merge commits, `ci-ok`, `RELEASE_PLEASE_TOKEN`) and a `?` for `code-scanning/default-setup`. A comment in it and in the case's scaffold points each to the other.
2. **`audit-finds-drift`.** Add `evals/repo-github-setup/audit-finds-drift/` (`case.yaml`, `prompt.md`, `place-files.sh`, `graders/`). Run it locally on macOS: `./scripts/run-evals.sh repo-github-setup --case audit-finds-drift --runs 1 --ablation none --keep-temp`. Check `.fake-github/calls.log` in the kept workspace and that the scaffold ran in place.
3. **`update-keeps-local-edits`.** Add `evals/repo-template-update/update-keeps-local-edits/`. Run the scaffold alone, by hand outside the sandbox, and confirm the render, the three commits, the `uv.lock`'s Copier, and that a manual `copier update` gives the `AGENTS.md` conflict and no other.
4. **Runner and workflow.** Make section 6's changes to `run-evals.sh` and `skill-evals.yml`.
5. **Optional, `git-probe`.** Add `evals/git-probe/git-probe/` as [eval-sandbox-git.md](../research/eval-sandbox-git.md) describes, next to `sandbox-probe`, and run it once from a logged-in macOS shell. If git works, drop the `ci-only` tag from `update-keeps-local-edits`.
6. **Confirming CI run.** Run the Skill evals workflow for `repo-github-setup` and `repo-template-update` with `runs: 1`. `01-ran-check` and the update graders show whether the fake `gh`, `.gitconfig` and git work on Linux. Record each result in [Not verified](#not-verified). Then run both suites at 3 runs per arm.
7. **README.** Make section 6's `evals/README.md` changes, with the scores from step 6. Update this spec's status line.

No plugin release is needed: `evals/` isn't part of the plugin's skills.
