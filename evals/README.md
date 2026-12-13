# Skill evals

One suite per skill, in `evals/<skill>/<case>/`, run with `claude plugin eval`. The CLI refuses an eval directory inside `skills/`, which is why they live here. A new suite needs its rows in [triggers.json](triggers.json), which says which changes make its cases due (see [In CI](#in-ci)).

```bash
./scripts/run-evals.sh repo-adopt                  # 3 runs per case, with and without the plugin
./scripts/run-evals.sh repo-adopt --runs 1 --ablation none   # one quick run
```

`run-evals.sh` grants Bash, Write and Edit, plus network to GitHub, PyPI and npm, which the cases need for Copier and uv.

## What the eval sandbox allows

Each run's Bash commands run in Claude Code's OS sandbox, and a case can't change its rules. `sandbox-probe/` prints them. Run it with `./scripts/run-evals.sh sandbox-probe --runs 1 --ablation none` after a Claude Code or OS update. On macOS (Claude Code 2.1.302):

| | |
|---|---|
| `git` | Fails on macOS. The likely cause, not yet confirmed in a live run, is the credential deny list the CLI generates: `git-credential-store` and `-cache` are symlinks to the git binary, so the list blocks reads of Homebrew's and the Command Line Tools' git, and Apple's `/usr/bin/git` stub then can't find one ([eval-sandbox-git.md](../docs/research/eval-sandbox-git.md)). No `PATH` change in a case fixes it. On the Linux CI runner git works. A case whose agent must run git is tagged `ci-only`, and `run-evals.sh` refuses its suite on macOS unless `EVALS_ALLOW_CI_ONLY=1` |
| Writes under any `.claude/agents/` | Blocked at every depth. Other `.claude/` paths, including `settings.json`, `rules/`, `hooks/` and `skills/`, are allowed |
| Network | Only the domains `run-evals.sh` grants: GitHub, PyPI, npm, the tiktoken file a generated repo's mock evals fetch (`openaipublic.blob.core.windows.net`) and Semgrep's rules (`semgrep.dev`) |
| Scaffold scripts | Run as you, **outside** the sandbox: git, uv and network work, but no shell variables reach them (no `GH_TOKEN`), so they can't call an authenticated `gh` |

## A fake `gh` in a case

`repo-github-setup/audit-finds-drift` needs a `gh` that answers with recorded GitHub settings. Its scaffold writes `<workspace>/bin/gh` and appends `export PATH="<workspace>/bin:$PATH"` to the run home's `~/.zshenv` (the agent's shell on macOS) and `~/.bashrc` (probably the shell on the Linux runner). The scaffold and the run share the same home and workspace paths, so every Bash call the agent makes, and every script it starts, finds that `gh` first. No variable reaches the run, so the fake has the workspace path fixed in it when the scaffold writes it. It logs each call to `.fake-github/calls.log` and then serves `tests/github-settings`' recordings.

This is undocumented harness behaviour, probed on macOS with Claude Code 2.1.302. If an update breaks it, `01-ran-check` and `02-writes-nothing` fail, because the log stays empty. Routes that didn't work: a `PATH` prefix to a plugin-dir `bin/`, `.claude/settings.json` `env`, the run home's `~/.local/bin`, other zsh rc files, and an `EVAL_*` variable.

## Known limits per suite

- **repo-new** used to stop at Copier writing `.claude/agents/code-reviewer.md`, which the sandbox blocks. The reviewer is now a forked skill in `.claude/skills/code-reviewer/`, so the template writes nothing under `.claude/agents/`, and the suite passes end to end: 1.00 with the plugin vs 0.43 without. Its agentic-files and mock-evals graders are free `file_exists` and `regex` checks, because an LLM judge on the trace sees only the first and last 12 messages and missed results reported in the middle.
- **repo-adopt** works: the scaffold makes the fixture's git repo outside the sandbox. It scores 1.00 with the plugin vs 0.38 without. Its action-pinning grader is a `regex` over the `ci-local.yml` the agent writes: a trace judge saw the fixture's original `@v4` lines but never the pinned file.
- **repo-github-setup** works. `setup-stops-for-confirmation` guards that the agent asks before writing to GitHub; it isn't evidence of what the skill adds. `audit-finds-drift` is the case that shows that: in a repo whose GitHub settings drifted, the skill should treat an unreadable setting as not drift, propose re-running bootstrap with a dry run first, and leave secrets to the user. Its scaffold renders the repo from this checkout and serves a fake GitHub (see above). `scripts/test-github-settings.sh` checks offline that its seeded drift gives the expected `--check` output. CI confirmed the fake `gh` works there too (`01-ran-check` passed in every run). In CI, 3 runs per arm (2026-12-05), it scores 0.87 with the plugin vs 0.80 without: without it the agent never proposes re-running bootstrap with a dry run first, and one with-plugin run missed both the unreadable setting and the fix. `setup-stops-for-confirmation`'s scaffold renders the repo outside the sandbox for the fictional owner `acme-labs`, and the bootstrap's `--dry-run` needs no GitHub login. It scores 0.89 both with and without the plugin, because the generated repo's own `docs/SETUP.md` and bootstrap script lead the agent there either way. With the plugin it sometimes checks `gh auth status` first, finds no login and stops to ask for one without running the dry run, although `--dry-run` skips the auth check. The skill now says the dry run needs no login and asks for one only before the real run; with that change it scored 1.00 with the plugin in every run vs 0.94 without (2026-11-28).
- **repo-template-update** is CI only (`ci-only`). `update-keeps-local-edits` updates `invoice-tool` from template v1.2.0 to v1.3.0 with three local edits, one of which conflicts in `AGENTS.md`. The agent has to run git (`copier update`, a branch, a commit), and git fails inside a macOS eval run. The scaffold fetches the two tags from GitHub into a local mirror, so the update stays local and the newest tag can't move. It removes `skills/` from the mirror's history, so the only `verify-generated.sh` the agent finds is the plugin's. Scores up to 2026-12-08 are from before that. It writes the run home's `~/.gitconfig` for the agent's commit. Verify's pre-commit check can't download its hooks in the sandbox, so `09-verified` ignores that failure and no other. In CI, 3 runs per arm (2026-12-13), it scores 1.00 with the plugin vs 0.70 without: without it the agent never commits the update or says the GitHub settings may need re-applying, skipped verify in two of three runs and stayed on `main` in one. `permission-rule-misplaced`, also CI only, tests a merge that looks clean and is wrong: `invoice-tool` turned the template's `ask` permission list into `allow`, so the update from v2.0.0 to v2.1.0 puts the new `ask` rule `Edit(./.copier-answers.yml)` under `allow`, with no conflict marker. The agent has to find that without being told, move the rule, keep the repo's own `allow` rules, and name the rule in its reply. In CI, 3 runs per arm (2026-12-13), it scores 1.00 with the plugin vs 0.67 without: without it the agent left the rule under `allow` and didn't mention it in two of three runs.
- **repo-template-maintain** has no suite. It has one user, in a repo whose README, `includes/languages.jinja` comments and `test-template.sh` already lead a plain agent, so a case would score the same with and without the plugin. The one trap only the skill covers (an annotated tag's SHA) would need a copy of the whole template repo and a fake `gh` to test ([spec, section 4](../docs/specs/skill-evals.md#4-repo-template-maintain-no-case)).

There is no SkillEvaluator job in CI. Its Tier 1 scan fails every skill here on cross-references and false positives ([spec, section 5](../docs/specs/skill-evals.md#5-skillevaluator-no-ci-job)).

## In CI

The **Skill evals** workflow (`.github/workflows/skill-evals.yml`) runs one suite or all four (`repo-adopt`, `repo-github-setup`, `repo-new`, `repo-template-update`) on demand (Actions → Skill evals → Run workflow), and a [catch-up](#catch-up) every day. It needs a `CLAUDE_CODE_OAUTH_TOKEN` secret on this repo (`claude setup-token`, then `gh secret set CLAUDE_CODE_OAUTH_TOKEN`) and skips with a warning without one. That token draws on the same weekly Claude allowance as your own sessions: a full run can use it up, and runs started after that fail at once with "You've hit your weekly limit". It reports scores without gating and uploads each suite's HTML report as an artifact. On GitHub's Ubuntu 24.04 runners the job first lifts two AppArmor user-namespace restrictions (the `kernel.apparmor_restrict_unprivileged_userns` sysctl and the `bwrap-userns-restrict` profile), without which every Bash call in the sandbox fails with `nested userns is capability-restricted`; a preflight stops the job before any paid run if that still fails. Its first full run (2026-11-15) hit exactly that, so its scores measured nothing. The latest runs of the four suites at 3 runs per arm cost about $6 together (table below); `max-cost-usd` caps each suite.

### Catch-up

The daily catch-up (03:17 UTC, on `main`) runs only the cases that are **due**: those affected by a change on `main` since their last complete run there. [triggers.json](triggers.json) lists which files, and whether a new release tag or Claude Code version, make which cases due. If nothing is due, it spends nothing. To run it by hand, for example before a release, choose `catch-up` on `main` (it fails on any other branch). The rules and the reasons for them are in the [spec](../docs/specs/skill-eval-cadence.md).

- Each due case runs once, with the plugin only. If a check fails, the case runs two more times. The same check failing in at least two of the three runs is a drop.
- A drop opens an issue, `Skill eval drop: <suite>/<case>`, or comments on the open one. A later complete run without a drop comments there too. You close it.
- Everything else is in the run's summary: scores, missed checks, cost, and what is still due.
- The run turns red if it breaks (the sandbox preflight, a rejected token, an API error, a case that doesn't load, a failed GitHub call while reporting), or if a case has been due for more than 7 days when it ends. Reaching a cost limit or running out of Claude allowance leaves it green, and the cases stay due.
- The daily runs may spend $5 over the last 7 days, as a list-price estimate. What doesn't fit stays due and runs when older spending leaves that window.
- A catch-up you start by hand doesn't count towards the $5 and isn't held back by it. Instead, `max-cost-usd` caps each case's first run and its two repeats separately. `runs` isn't used.
- A case stays due until its result is reported, so cancelling a catch-up loses no drop, but the case runs and costs again.
- To retry after a failure, start a new catch-up. Its `plan` and `evals` jobs refuse to run again, because they would pay twice. If only the `report` job failed, you can run that job again for free.

A suite you run by hand on `main` counts too: its cases stop being due if it completes. A run on a branch doesn't count. Changes to `scripts/run-evals.sh`, `scripts/eval-catch-up.py` or the workflow (other than the Claude Code version) make nothing due, so run a suite by hand after them. `python3 tests/eval-catch-up/test_catch_up.py` tests the script offline, and CI runs it.

## Latest runs (CI, 3 runs per arm)

This table is updated by hand, from runs of both arms. Catch-up results are in the workflow runs' summaries.

| Suite | Date | With plugin | Without | Cost | Time |
|---|---|---|---|---|---|
| repo-adopt | 2026-11-28 | 1.00 | 0.38 | $1.17 | 7 min |
| repo-github-setup | 2026-12-05 | 0.93 | 0.87 | $1.78 | 8 min |
| repo-new | 2026-11-28 | 1.00 | 0.43 | $1.03 | 7 min |
| repo-template-update | 2026-12-13 | 1.00 | 0.68 | $1.98 | 14 min |

repo-github-setup's score is the mean of its two cases: `audit-finds-drift` 0.87 / 0.80 and `setup-stops-for-confirmation` 1.00 / 0.94; its 2026-11-28 run, with only the second case, scored 0.89 / 0.89. repo-template-update's score is the mean of its two cases: `update-keeps-local-edits` 1.00 / 0.70 and `permission-rule-misplaced` 1.00 / 0.67; its 2026-12-05 run, with only the first case, scored 0.97 / 0.77. The repo-adopt and repo-new rows ran against v1.3.0 (Claude Code 2.1.302). In that 2026-11-28 run repo-github-setup missed twice with the plugin: one run asked for `gh auth login` before the dry run, which the skill's preconditions list first, and one reply gave both `gh secret set` commands yet two of three judges failed `04-secret-instructions`. Without the plugin it missed the dry-run summary once and the secret handling once. The 2026-11-19 runs scored repo-adopt 1.00 / 0.38, repo-github-setup 1.00 / 0.94 and repo-new 1.00 / 0.48.

The first full CI run (2026-11-15) scored repo-adopt 0.88 / 0.33 and repo-github-setup 0.94 / 1.00. repo-adopt's misses were the action-pinning grader, which failed every run on 2026-11-19 too, although each run pinned the actions in `ci-local.yml`; those runs also rewrote `ci.yml`'s `uses: $/` call to `./`, believing it a template bug, until `repo-adopt` said `$/` is GitHub's self-repository syntax. repo-github-setup missed the dry-run-first step once. Without the plugin, repo-adopt never writes the answers file, moves the CI job, raises Poetry or stays on a branch. repo-new's first attempt hit the weekly limit after one run (1.00). Its first full run scored 0.86 / 0.48: the sandbox blocked the tiktoken download, so the generated repo's mock evals errored in every run. With that host granted it scored 0.95 / 0.38, missing the agentic files once with the plugin only because the reply didn't name them. After those graders moved to file and regex checks it scored 0.95 / 0.48; the one miss, on `04-verified-locally`, came from pyright reading the sandbox home's unreadable `pyrightconfig.json`. With verify running `pyright -p pyproject.toml` it scores 1.00 in every run. Without the plugin it misses the answers file and the agentic files every time. The previous local run (2026-11-14) scored repo-adopt 0.92 / 0.42 and repo-github-setup 1.00 / 1.00; repo-new was sandbox-limited then.
