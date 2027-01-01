# Spec: skill eval cadence

The plugin's skill eval suites run by themselves after a change that could affect them. A daily **catch-up** on `main` runs the cases that are due, with the plugin only, within about $5 a week. It opens an issue when a skill gets worse. Nothing blocks a merge.

This spec covers what makes a case due, when the catch-up runs, how the weekly ceiling holds, where results show up, and the changes to the **Skill evals** workflow, `scripts/` and `evals/README.md`. How suites run, and what the sandbox allows, is in [evals/README.md](../../evals/README.md). The cases themselves are in [skill-evals.md](skill-evals.md).

It comes from the map [Skill evals run when the skills change](https://github.com/ZeleMate/repo-template/issues/115). Each section names the closed tickets it comes from. A point marked _Settled in this spec_ is one the tickets left open. The research is in [skill-eval-cost-and-noise.md](../research/skill-eval-cost-and-noise.md) and [skill-eval-spend-ceiling.md](../research/skill-eval-spend-ceiling.md).

The workflow uses one trigger table and one command-line entry point. The modules in `scripts/skill_evals/` separate planning, execution and reporting. They share the limits, artifact layout, cost accounting and result interpretation in `artifacts.py`.

Out of scope:
- Gating merges on eval scores: too noisy at a few runs per case with LLM judges.
- Generated repos' own app evals (Inspect AI, `evals.yml`).
- New eval cases, and a suite for `repo-template-maintain`.

**Status (2026-12-22):** built and live. Every step of the [build checklist](#build-checklist) is done. Three catch-ups were started by hand on 2026-12-08, and the first scheduled catch-up ran on 2026-12-09:

| Run | On | Result | Cost |
|---|---|---|---|
| [First](https://github.com/ZeleMate/repo-template/actions/runs/48004792732) | v2.1.0 | All five cases were due and completed. `update-keeps-local-edits` dropped (`09-verified`, 2 of 3) and [an issue](https://github.com/ZeleMate/repo-template/issues/130) was opened | $1.15 |
| [Second](https://github.com/ZeleMate/repo-template/actions/runs/48006488100) | v2.1.0 | Nothing was due | $0.00 |
| [Third](https://github.com/ZeleMate/repo-template/actions/runs/48013789648) | v2.1.1 | All five cases were due and completed without a drop. It commented on the open issue | $1.08 |
| [First scheduled](https://github.com/ZeleMate/repo-template/actions/runs/48350821358) | v2.1.1 | `update-keeps-local-edits` was due and passed on its first run with the updated `09-verified` wording | $0.17 |

In these runs, the case had two copies of `verify-generated.sh`: the plugin's, and the old one in `template-mirror/`, a checkout of v1.3.0. The agent picked either. Since then, the mirror has no `skills/`, so only the plugin's is left.

- In the first catch-up, the two runs that used the plugin's script failed `09-verified`, because it required the guard hook in a repo from before v2.1.0. The run that used the old script passed.
- In the third, after the [fix](https://github.com/ZeleMate/repo-template/pull/131), one run used the plugin's script. The guard hook no longer failed there, and `09-verified` passed. The other two used the old script, so they say nothing about the fix.

One of those two missed `09-verified`, with the judges split. In all six runs, pre-commit couldn't download its hooks in the eval sandbox, so the script ended with a failed check, and `09-verified` didn't say whether that counts. It now ignores that failure and no other ([skill-evals.md](skill-evals.md#where-it-runs-1)), and passed in the first scheduled catch-up on 2026-12-09.

## 1. What makes a case due

_From [Which changes trigger which eval suite?](https://github.com/ZeleMate/repo-template/issues/118) and [When does an automatic eval run fire?](https://github.com/ZeleMate/repo-template/issues/119)._

The catch-up tracks each **case**, because one trigger affects a single case. A suite in the table below means all its cases. A file that matches several rows makes all of their cases due.

| Change on `main` | Due |
|---|---|
| `skills/<s>/**`, for the four skills with a suite | suite `<s>` |
| `evals/<s>/**`, for the same four | suite `<s>` |
| `evals/lib/**` | `repo-github-setup`, `repo-template-update` |
| `skills/repo-new/scripts/**` | `repo-new`, `repo-adopt`, `repo-template-update` |
| `skills/repo-new/references/**` | `repo-new`, `repo-adopt` |
| `template/**`, `copier.yml`, `includes/**` | case `audit-finds-drift`, which renders `HEAD` |
| `template/AGENTS.md.jinja`, `template/CLAUDE.md`, `template/docs/agent-rules.md.jinja`, `copier.yml` | case `rules-move-out-of-agents-md`, which renders `HEAD` too. It depends mostly on these files, so other template changes don't make it due |
| `tests/github-settings/**` | case `audit-finds-drift` |
| a new release tag | `repo-new`, `repo-adopt`, `repo-github-setup` |
| a new `CLAUDE_CODE_VERSION` in the workflow | all four suites |

Anything else makes nothing due: `skills/repo-template-maintain/**`, `docs/**`, `evals/README.md`, `evals/sandbox-probe/**`, and other `tests/**` and `scripts/**`. Whoever changes `scripts/run-evals.sh`, the catch-up script or the workflow (other than the version) runs a suite by hand.

**The table lives in one file**, `evals/triggers.json`, which the catch-up script reads. The path rows are a list of `{"paths": [...], "cases": [...]}`, where a case is `<suite>/<case>` or `<suite>/*`. The last two rows are the keys `on_new_tag` and `on_claude_version`. _Settled in this spec:_ a single case is selected with `--case <name>`, not with a tag, because the CLI already filters by name and the cases then need no new tags.

### When a case stops being due

A case stops being due after a **complete** run on a `main` commit that includes the change, started by the catch-up or by hand. A run on another branch never counts.

A run of a case is complete when all of these hold for its with-plugin arm:
- It has as many runs as were asked for: one in a catch-up's first call, two in its repeats, and the `runs` input in a suite run by hand, which `run.json` records. `runsPerCase` doesn't say this: it is the case's default and ignores `--runs`. It is 3 in all 25 artifacts up to 2026-12-06, including those with one run per arm.
- No run has an `error` or `skippedPaidGraders: true`.
- No grader's explanation starts with `grader threw:`, which is how a failed judge call shows up. One such text is an ordinary failed check instead: `grader focus file "…": path "…" does not exist`, which a `file` check gives when the agent didn't write the file. Like any miss, it gets its two repeats.
- In a catch-up, the two repeats (section 3) also finished, if the first run needed them.

A catch-up's complete run counts only once its `report` job has **reported** the case: opened or commented on its issue, or found that it needs neither. Otherwise a drop could go unseen when the run is cancelled or a GitHub call fails, because the case would no longer be due. An unreported case runs again in the next catch-up.

A low score is still complete. A run cut short by the ceiling or by the Claude allowance isn't. Don't rely on `partial`, because it stays `false` when the allowance runs out.

### Working it out without stored state

_Settled in this spec._ Nothing is stored apart from the workflow's own artifacts:

1. Each run on `main` adds `eval-out/run.json` to its `skill-evals` artifact, with the commit it ran on, the newest release tag at that moment and, for a suite run by hand, the number of runs asked for. The `plan` job works these out and the `evals` job writes the file. `aggregate-result.json` has none of them. It does have `claudeVersion`.
2. A catch-up's `report` job saves the cases it reported in an artifact of its own, `skill-evals-reported-<attempt>`. It is separate from `skill-evals`, which an agent's job writes.
3. The catch-up lists the workflow's finished runs on `main` and takes each case's complete run on the newest commit as its **record**. On the same commit, the later run counts. Going by start time alone would let an old run that is started again replace a newer record.
4. A case is due if, since its record's commit, a commit on `main` touched a path that triggers it (`git log --no-renames --name-only <commit>..HEAD`), or if its row says so and the newest tag or the pinned Claude Code version differs from the record's.
5. A case has been **due since** the date of the oldest such commit, or of the tag, or of the commit that changed the version, whichever came first.

**A case with no record is due**, including when its only artifacts have no `run.json` or, for a suite run by hand, no run count. It has been due since the newest commit that triggers it. This covers the first catch-up, when all five cases run for about $0.80. It also covers expired artifacts. The workflow keeps artifacts for 90 days, the most a public repo allows, instead of 30. So every case runs at least about every 90 days, even if nothing changed.

## 2. When it runs

_From [When does an automatic eval run fire?](https://github.com/ZeleMate/repo-template/issues/119)._

- **Daily, on `main`**, at 03:17 UTC. GitHub can delay or drop scheduled runs at busy times, especially at the start of an hour. A dropped run does no harm, because whatever was due is still due the next day.
- **By hand**, with a new `catch-up` choice in the workflow's `suite` input, for use before a release. It only works on `main`, and fails with a clear message on any other branch.
- **Nothing runs on a pull request, a release PR or a tag.** Several changes or tags in a day cost one run.

If nothing is due, the run ends after planning and spends nothing.

**Why not per PR:** most PRs here merge 5 to 15 minutes after opening, so results would often come after the merge. Later pushes wouldn't be covered, and the three busiest weeks would have cost $6.45 to $11.48 each (both arms, one run). **Why not per release:** there are often several releases in a day, so it saves little, and problems show up late.

GitHub disables schedules in a public repo after 60 days without repository activity. Someone then has to enable the workflow again in the Actions tab, and the next catch-up picks up whatever is due.

## 3. What a catch-up runs

_From [When does an automatic eval run fire?](https://github.com/ZeleMate/repo-template/issues/119) and [Where do automatic eval results show up?](https://github.com/ZeleMate/repo-template/issues/120)._

**With the plugin only** (`--ablation none`). The question is whether the skill still does its job, not how much it adds. A skill change can only break the with-plugin arm, and leaving out the other arm roughly halves the cost. Both arms are still run by hand, to update the scores in `evals/README.md`.

For each due case, longest due first:

1. Run it once.
2. If every check (grader) passes, it's done.
3. If any check fails, run it two more times.
4. **It's a real drop if the same check fails in at least two of the three runs.** Otherwise the miss is noise, and the summary shows it.

There's no baseline score to maintain. In 13 runs of the workflow from 2026-11-19 to 2026-12-06, 6 of 41 with-plugin case runs missed a check, and no check failed twice in one batch, so the rule would have raised no alarm. It can miss a skill that fails only now and then.

## 4. The weekly ceiling

_From [Can a workflow hold a weekly spending ceiling across eval runs?](https://github.com/ZeleMate/repo-template/issues/117) and [When does an automatic eval run fire?](https://github.com/ZeleMate/repo-template/issues/119)._

**The ceiling is $5 over the last 7 days, for scheduled runs only.** The catch-up sums `costUsd` from every `aggregate-result.json` in the artifacts of the `schedule` runs that started in that window. Repeats count, and so do incomplete runs, because their money is spent. `costUsd` is a list-price estimate that includes judge calls, not a reading of plan usage.

**What doesn't fit is deferred.** It stays due, and runs when older spending leaves the 7-day window.

- _Settled in this spec:_ a run starts only if at least $0.35 is left for it, and the two repeats only if $0.70 is left. The dearest with-plugin run so far cost $0.29. Without this reserve, `--max-cost-usd` would let the last run start, then skip its judges when it passed the ceiling. That spends the money and leaves the case incomplete.
- Each call still gets what is left as `--max-cost-usd`, as a backstop.
- A call that leaves no readable result counts as its reserve, $0.35 or $0.70, because it may have spent money before it broke. The script notes each call in `started.json` before making it. The summary marks the cost as assumed.
- If the repeats don't fit, the case is incomplete and stays due. The summary shows the first run's missed checks as unconfirmed.
- _Settled in this spec:_ a catch-up started by hand doesn't count towards the ceiling and isn't held back by it. Its only limit is the `max-cost-usd` input, applied to each case's first run and its repeats separately.

**When the Claude allowance runs out**, the catch-up stops, because every later run would fail the same way. It recognises this by `hit your (weekly|session) limit` in a run's `error` or a grader's explanation. This is free text, not a code, so a Claude Code update can break the match. The run would then count as broken and turn red (section 5), so it fails loudly.

**Expected cost**, from replaying the trigger table over the merges and tags since 2026-11-01 at one run per case:

| | Last two weeks | Three busy weeks before |
|---|---|---|
| Without repeats | $1.66 to 1.76 a week | $2.82 to 3.75 a week |
| With repeats (about one run in seven, so roughly 30% more) | about $2.20 a week | about $3.70 to 4.90 a week |

## 5. Where results show up

_From [Where do automatic eval results show up?](https://github.com/ZeleMate/repo-template/issues/120)._

| What happened | What the maintainer sees |
|---|---|
| All checks passed, or a miss didn't repeat | The job summary only |
| A case was deferred, or the allowance ran out | The job summary. The run stays green |
| A real drop | An issue |
| A case has been due for more than 7 days when the run ends | A red run |
| The run itself broke | A red run |

**The summary** lists each case that ran with its score, missed checks and cost, then what is still due and since when, and how much of the $5 is left.

**The issue:**
- Its title is `Skill eval drop: <suite>/<case>`. It's labelled `needs-triage` and assigned to the repository owner.
- It names the checks that failed and in how many runs, and links the workflow run, the commits that made the case due, and the comparison from the last complete run.
- There is one open issue per case, found by its exact title among the open issues that `github-actions` or the repository owner opened, so a stranger's issue with the same title isn't picked up. Don't search by label, because triage changes it.
- While it's open, a later drop adds a comment, and so does a later complete run without a drop. The maintainer closes it.
- _Settled in this spec:_ only a catch-up opens or comments on issues. Someone who runs a suite by hand reads the result themselves.

**A red run** blocks no PR. GitHub notifies the person who created the workflow or last changed its schedule, if their Actions notifications are on. "Broke" means any failure other than the ceiling or the allowance: the sandbox preflight, a rejected token (`partialReason: auth_failed`), another API error, a case that doesn't load, or a GitHub call that failed while reporting. One failed GitHub call doesn't stop the other cases from being reported. A missing `CLAUDE_CODE_OAUTH_TOKEN` still skips with a warning, as today, and the 7-day rule turns the run red if nobody sets it.

**Running a catch-up again.** Only its `report` job can be run again. It costs nothing and skips the cases that an earlier attempt reported. `plan` and `evals` refuse: "Re-run failed jobs" keeps the old plan, so it would pay again for every case in it and comment about the same drops twice. "Re-run all jobs" would plan without this run's own results and cost. Start a new catch-up instead.

**Automatic runs don't update `evals/README.md`.** Its table compares both arms at 3 runs per arm.

## 6. Changes to make

### `evals/triggers.json`

The table in section 1.

### `scripts/eval-catch-up.py`

_Settled in this spec:_ Python with the standard library only. It has to join git history with nested JSON, which is hard to read and test in shell. Three subcommands, one per job:

- `plan` reads the git history, `triggers.json` and the downloaded past artifacts. It prints the due cases in order, with their due dates, reasons and last complete commits, and what is left of the ceiling.
- `run` takes the plan and calls `scripts/run-evals.sh <suite> --case <case> --runs <n> --ablation none --threshold 0 --no-publish`, following sections 3 and 4. The first run goes to `eval-out/<suite>/<case>/first/` and the repeats to `eval-out/<suite>/<case>/repeats/`.
- `report` reads the plan, the results and what earlier attempts reported. It writes the summary, opens or comments on issues, saves which cases it reported, and exits 1 for a red run.

`plan` must read both result layouts. A manual suite run writes one `aggregate-result.json` for all of a suite's cases. Each case's `dir` field (`evals/<suite>/<case>`) identifies it in both.

### `.github/workflows/skill-evals.yml`

- Add the `schedule` trigger, and `catch-up` to the `suite` choices. The other manual choices work as they do today.
- Split the work into three jobs, so that no job has both the Claude token and write access:

| Job | Permissions | Does |
|---|---|---|
| `plan` | `contents: read`, `actions: read` | Full checkout with tags. Downloads past `skill-evals` and `skill-evals-reported-*` artifacts and runs `plan`. For a manual suite run, it only works out what goes in `run.json` |
| `evals` | `contents: read` | Today's job, the only one with `CLAUDE_CODE_OAUTH_TOKEN`. Skipped if nothing is due |
| `report` | `contents: read`, `issues: write` | Runs `report` after every catch-up, even if `evals` failed, but not if the run was cancelled |

- `report` treats the artifact as untrusted, because an agent ran in the job that wrote it. Into an issue it copies only numbers, and case and check names that exist in the checkout. It never copies judge explanations or agent output.
- Move `CLAUDE_CODE_VERSION` to the workflow's `env`, so `plan` can read it too.
- Keep the `skill-evals` concurrency group. By default a newly queued run cancels the one already waiting, so the daily run could cancel a manual one. `queue: max` would prevent that, but actionlint doesn't accept it yet ([Not verified](#not-verified)), so it is left out.
- Raise the artifact's `retention-days` from 30 to 90, and keep the reported cases as long.
- Refuse to run a catch-up's `plan` and `evals` jobs again (section 5).
- Rewrite the header comment. It says the workflow is manual only and that a full run costs about $12. At 3 runs per arm it costs about $5.

### `evals/README.md`

- **In CI:** the daily catch-up, what makes a case due (link `triggers.json`), the $5 ceiling, what opens an issue, what turns a run red, and running `catch-up` by hand before a release.
- **Latest runs:** say that the table is updated by hand from runs of both arms, and that catch-up results are in the Actions summaries.
- A new suite needs its rows in `triggers.json`.

### Tests

`tests/eval-catch-up/` holds small result files cut from real artifacts and runs offline in this repo's CI, next to `test-github-settings.sh`. No test calls Claude or GitHub. It covers:

- Each row of the table in section 1, a file that matches two rows, and a path that makes nothing due.
- Every suite and case in `triggers.json` exists under `evals/`, and every case there except `sandbox-probe` appears in it.
- Complete and incomplete runs: a low score, an `error`, skipped judges, a failed judge call, and a run on another branch.
- A case with no record.
- Records: a catch-up that reported none or only some of its cases, and an old run started again.
- The ceiling: spending just inside and outside 7 days, manual runs left out, the reserve, a call without a readable result, repeats that don't fit, and longest due first.
- The drop rule: one miss, two misses of different checks, and the same check missed twice.
- The allowance message in a run and in a judge, which stays green, and another error, which turns red.
- The report: a new issue, a comment on an open one, a recovery, a failed GitHub call, a second attempt, and a case due for 7 and for 8 days.

`CONTEXT.md` doesn't change: catch-up, case and due are terms of the eval workflow, not domain terms.

## Not verified

| Fact | Check at | If not |
|---|---|---|
| With `--ablation none`, `aggregate-result.json` keeps the runs under `arms.with`, with the same fields. **Checked 2026-12-08: it does** | build step 3 | Adapt the reader |
| Scores don't change without the second arm. No grader in those 13 artifacts is marked `withOnly`, so they shouldn't | build step 3 | Nothing: the drop rule compares checks, not scores |
| `queue: max` works with `cancel-in-progress: false`, and actionlint accepts it. The docs only rule out `cancel-in-progress: true`. **Checked 2026-12-07: actionlint 1.7.12, the pinned version, rejects the key, so `queue` is left out** | build step 2 | Leave `queue` out. A cancelled catch-up is picked up the next day, and a cancelled manual run is started again |
| A `report` job that is run again can download the artifacts of earlier attempts. **Checked 2026-12-08: the second attempt reported nothing twice** | build step 3, by running the `report` job again | Find what was reported by looking for the run's link in the issue |
| The `evals` job refuses when "Re-run failed jobs" is used on a catch-up | the first time a catch-up's `evals` job fails | Cancel the run, and fix the condition |
| `GITHUB_TOKEN` can assign the repository owner to an issue. **Checked 2026-12-08: it can** | build step 4 | Leave the issue unassigned. The owner still sees it if they watch the repo |

## Build checklist

1. **Table, script and tests.** Add `evals/triggers.json`, `scripts/eval-catch-up.py` and `tests/eval-catch-up/`, and run the tests in `ci.yml`.
2. **Workflow.** Make section 6's changes, without the `schedule` trigger. actionlint and zizmor pass.
3. **First catch-up by hand.** Merge, then run `catch-up` on `main`. All five cases are due, for about $0.80 plus any repeats. Check the result files against the first two rows of [Not verified](#not-verified). Run its `report` job again: it finds what the first attempt reported. Run `catch-up` again: nothing is due, and nothing is spent.
4. **Issue check.** Run `report` by hand from a checkout, with a result file edited to fail the same check twice. Check the issue, run it again for the comment, then close the issue. Assigning with the workflow's own token can only be confirmed by a real drop, so record that as open. **Not needed:** the first catch-up found a real drop and opened the issue, and the third commented on it.
5. **Schedule.** Add the `schedule` trigger. The next day, check that a scheduled run happened and that its summary is right.
6. **README and status.** Make the `evals/README.md` changes, record what the checks found in [Not verified](#not-verified), and update this spec's status line.

No plugin release is needed, because the skills don't change.
