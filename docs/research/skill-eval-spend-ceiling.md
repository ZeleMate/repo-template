# Can a workflow hold a weekly spending ceiling across eval runs?

Question ([#117](https://github.com/ZeleMate/repo-template/issues/117), on map [#115](https://github.com/ZeleMate/repo-template/issues/115)): can the **Skill evals** workflow keep a weekly spending ceiling across separate runs of `claude plugin eval`? What cost figure does a run report and where, does `--max-cost-usd` stop a run mid-suite, which durable store could hold a running weekly total (with its limits and race behaviour under the workflow's `concurrency` group), and how exactly does a run fail when the Claude allowance runs out. This note recommends a mechanism and leaves the policy to the map.

**Short answer.** Yes, within limits.

- Every suite run already writes its estimated cost, judge calls included, as `costUsd` in `eval-out/<suite>/aggregate-result.json`, and that file goes into the run's `skill-evals` artifact. The summary line in the log carries the same figure (`1 case(s) · … · $0.92`).
- `--max-cost-usd` is checked before each agent run starts. Runs already started still finish, and the command then exits 2 with `partial: true`. So the ceiling stops the suite part way through, but it can overshoot by the cost of the runs in flight. With the default `-j 1` that is one run, at most $0.29 in past logs.
- The simplest durable "store" is no store: before it runs, the workflow sums `costUsd` from the artifacts of the past seven days of Skill evals runs. It needs only `actions: read`. The `concurrency` group already runs one at a time, so there's no race. A repository variable or a state branch also works. The Actions cache is the weakest fit.
- A run that hits the Claude allowance doesn't stop and isn't marked partial. Each affected run ends with `error: exit 1: You've hit your weekly limit · resets <time> (UTC)` (or `session limit`), scores 0 without grading, and the command exits **1**. The only way to tell this from a real failure is that message, in the run's `error` field.
- The dollar figure is a list-price estimate, not plan usage. The OAuth token also shares the allowance with the maintainer's own sessions. So a dollar tally can hold the evals' own share of the budget, but it can't predict when the allowance runs out.

Sources: Claude Code docs, [Test plugins with evals](https://code.claude.com/docs/en/plugin-evals) (fetched 2026-12-05). Claude Code 2.1.302 locally and in CI: `claude plugin --help`. The full `claude plugin eval --help` output couldn't be captured in this session, so the flag behaviour below comes from the docs page. Past Skill evals run logs (runs listed below). The GitHub docs linked in each section. Checked 2026-12-05 against `origin/main` at `c213b33`. No eval was run for this note.

## 1. What cost figure a run reports, and where

The docs say `COST`/`costUsd` is "a list-price estimate of the model calls". The JSON field is "Estimated cost at list price including judge calls" ([JSON result](https://code.claude.com/docs/en/plugin-evals#json-result)). With a claude.ai subscription token, the calls draw on plan usage limits, not on an API bill ([Prerequisites](https://code.claude.com/docs/en/plugin-evals#prerequisites)). The figure is a dollar proxy for that usage, not a reading of it.

Where a workflow can read it:

| Place | Form | Notes |
|---|---|---|
| `--output-dir`/`aggregate-result.json` | `costUsd` (suite total), `durationSeconds`, `claudeVersion`, `partial`, `partialReason`, per-run `cases[].arms.{with,without}[].error` | `schemaVersion: 1`, camelCase. New fields get added and none get renamed. The workflow already passes `--output-dir eval-out/$s`, so the file exists for every suite. It is uploaded in the `skill-evals` artifact (`if: always()`, `retention-days: 30`). For example, run 47515660520's artifact is 157 KB and expires 2027-01-04. |
| `--json [path]` | the same document on stdout or in a file | Quiet mode: no progress lines or table. The workflow doesn't use it, and doesn't need to, because of the row above. |
| Log, per-run progress line | `<case> run 2/3 [with]: score 0.75  $0.24` | Per agent run. |
| Log, case and suite lines | `✓ <case> with … (6 runs)  $1.12`, the `COST` column, `1 case(s) · mean Δ +0.54 · 1001s · $1.12` | Suite total, the same as `costUsd`. |
| `report.html` | rendered from the same data | For people, not for parsing. |

Suite totals from past CI runs (summary lines): $1.12, $0.85, $0.26 (2026-11-15, run 43757597101); $1.17, $0.94, $1.03 (2026-11-28, 46116907055); $0.90 (46118591065); $0.62 (47420076991); $0.13 (47420082339); $0.26 (47515194605); $1.78 (47515658162); $0.92 (47515660520). Per-run costs topped out at $0.29.

A run that dies on a usage limit still reports what it spent before the error: `$0.09` on the first failing run of 2026-11-15, then `$0.00` for the runs after it.

## 2. Does `--max-cost-usd` cut a run short?

Yes, between agent runs, not inside one. From the [options table](https://code.claude.com/docs/en/plugin-evals#command-options):

> A ceiling on the run's list-price cost estimate, not on plan usage. Checked before each run starts. Once spent, nothing further starts; runs that already started finish, so spend can pass the ceiling by those runs. If any run is left unstarted, the command exits 2 with partial results

And from the exit-code table ([Run evals in CI](https://code.claude.com/docs/en/plugin-evals#run-evals-in-ci)): exit **2** means "Partial run: the `--max-cost-usd` ceiling was hit, or your credential was rejected before or at the first run", and the result is still written with `partial: true` and the reason (`partialReason: cost_ceiling`). A run whose judge graders the ceiling skipped carries `skippedPaidGraders: true`, and its score isn't comparable.

What this means for the workflow:

- The ceiling applies to one `claude plugin eval` call, so here it applies per suite. The workflow passes the same `MAX_COST` (default 8) to every suite in its loop. A weekly budget can be held by passing the *remaining* budget as each suite's ceiling and subtracting each suite's `costUsd` before starting the next one.
- Overshoot is bounded by the runs in flight. At `-j 1`, the default and what the workflow uses, that is one agent run plus its judges, $0.29 at most so far. With `-j n` it is up to n runs.
- None of the past CI runs hit the ceiling (8 per suite against $0.13 to $1.78), so exit 2 hasn't been seen live here.

## 3. Where to keep a running weekly total

The workflow sets `concurrency: { group: skill-evals, cancel-in-progress: false }`. GitHub guarantees "at most one running job or workflow in a concurrency group at any time". With the default `queue: single`, at most one run waits: a newly queued run cancels the waiting one and takes its place ([workflow syntax, `concurrency`](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#concurrency)). Two things follow for every option below:

- **No lost updates**, as long as every workflow that spends from the budget uses the same group name. A read, run, write sequence inside one job runs serially. A future automatic trigger in a separate workflow file needs `group: skill-evals` too.
- **Queued runs get dropped**, not raced. A third trigger while one run is going and one is waiting cancels the waiting one. `queue: max` keeps up to 100 waiting. That is a trigger-design question for the map, not a store question.

| Store | How | Permissions | Limits | Race behaviour | Trade-offs |
|---|---|---|---|---|---|
| **Derive from past artifacts** (no stored total) | Before spending: list the Skill evals runs created in the last 7 days (`GET /repos/{o}/{r}/actions/workflows/skill-evals.yml/runs?created=>=…`), download each run's `skill-evals` artifact, sum `costUsd` over `*/aggregate-result.json` | `actions: read` on `GITHUB_TOKEN` | Artifact retention is 90 days by default, settable 1 to 90 on a public repo ([repo Actions settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)). The workflow keeps them 30, which is more than a week. Cross-run download needs `github-token` and `run-id` on `actions/download-artifact` ([action README](https://github.com/actions/download-artifact)). Artifact storage quota by plan ([limits](https://docs.github.com/en/actions/reference/limits)) | Nothing to race: each run only reads finished runs' immutable artifacts. The group keeps a run from starting while another is still spending | No new credential and no new state to drift or repair. A rolling window, not a calendar week, follows from listing by date. Misses spend from a run that died before its upload step (the step is `if: always()`, so only a runner loss would do it; a CI timeout exits 143 with partial results written). Costs a few API calls and small downloads per run. Doesn't count the maintainer's local `run-evals.sh` runs |
| **Repository variable** | `GET`/`PATCH /repos/{o}/{r}/actions/variables/{name}` holding e.g. `{"week":"2026-W49","usd":3.21}` ([REST: variables](https://docs.github.com/en/rest/actions/variables)) | Fine-grained "Variables" repository permission: read for GET, **write** for PATCH ([fine-grained permissions](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens)). Classic tokens need `repo`. `GITHUB_TOKEN` **can't** write it: the `permissions` key has no `variables` scope | 48 KB per variable, 500 per repo ([variables reference](https://docs.github.com/en/actions/reference/workflows-and-actions/variables)) | Read-modify-write with no ETag or compare-and-swap (PATCH returns 204 with no body). Safe only because of the concurrency group. Read it through the API at the time of the check rather than through `${{ vars.X }}`, which this note didn't confirm is read late enough | Small and readable in the UI. Needs a new long-lived secret (a PAT or GitHub App key) that can write repo variables. Keep it out of the job that holds `CLAUDE_CODE_OAUTH_TOKEN` and runs plugin code (a separate job using `needs:`). Adds rotation work |
| **State branch** | Commit a small `spend.json` to e.g. `eval-spend` and push | `contents: write` on `GITHUB_TOKEN` | The repo's `main` ruleset targets `main`. A separate branch name avoids it. Pushes made with `GITHUB_TOKEN` don't start other workflows ([GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token)) | `git push` refuses a non-fast-forward, so the ref update is compare-and-swap even without the group | Full history of spend for free. Gives `contents: write` to a workflow that today has `contents: read`. Like the variable, the push belongs in a separate job from the one that runs plugin code. Adds noise commits to a public repo |
| **Actions cache** | Save a file under key `spend-<week>-<run_id>`, restore with prefix `spend-<week>-` | `actions/cache` needs none. Deleting needs `actions: write` ([manage caches](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manage-caches)) | Keys are immutable ("You cannot change the contents of an existing cache"). Entries not accessed for 7 days are evicted, and the oldest go first past 10 GB per repo. A run restores only caches from its own branch or the default branch ([dependency caching](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching)) | A restore-keys prefix match returns the most recently created entry, so a new key per run works serially. Without the group, two runs could each write their own total and one would be lost | Built for speed-ups, not state: eviction can silently reset the total, and a run dispatched from a branch writes a cache that `main` can't see. Not recommended |

## 4. How a run fails when the allowance runs out

Seen in two CI runs, both on Claude Code 2.1.302:

- **Run 43757597101 (2026-11-15), weekly limit.** `repo-new`'s first run finished (score 1.00, $0.17). Then:
  ```
  scaffold-private-python-agent run 2/3 [with]: score 0.00  $0.09  error: exit 1: You've hit your weekly limit · resets 10pm (UTC)
  scaffold-private-python-agent run 3/3 [with]: score 0.00  $0.00  error: exit 1: You've hit your weekly limit · resets 10pm (UTC)
  … (the three [without] runs, the same, about 1 s apart)
  ✓ scaffold-private-python-agent  with 0.33  Δ — (a run ended on an API error and was not graded)  (6 runs)  $0.26
  ⚠ 5 runs ended on an API error and scored 0 without grading (each run's error is on its progress line above, or in its `error` field under --json); fix the cause and re-run — the suite exits non-zero regardless of scores
  ```
  The `NOTES` column repeats `exit 1: You've hit your weekly limit · resets 10pm (UTC)`. The suite exited **1**, the step failed with `Process completed with exit code 1.`, and the artifact upload still ran.
- **Run 47420082339 (2026-12-04), session limit.** The `[with]` run scored 0.90 at $0.13, but one judge grader failed with `✗ 10-flags-github-settings (weight 1): grader threw: judge call failed: You've hit your session limit · resets 12am (UTC)`. The `[without]` run then failed with `error: exit 1: You've hit your session limit · resets 12am (UTC)`. Again exit **1**.

The docs agree ([Runs fail with a usage-limit or rate-limit error partway through](https://code.claude.com/docs/en/plugin-evals#runs-fail-with-a-usage-limit-or-rate-limit-error-partway-through)): such runs "score 0 without grading, and the command exits non-zero. The suite still finishes and isn't marked `partial`."

How a workflow can tell this apart. The workflow passes `--threshold 0`, so exit 1 never means a low score.

| Exit | Meaning in this workflow | How to tell |
|---|---|---|
| 0 | Finished, no API errors | none needed |
| 1 | An API error in some run (usage limit, rate limit, other HTTP error), *or* a load or start failure (bad case file, no cases, trust, bad option, unwritable JSON) | Read `aggregate-result.json`. A usage limit shows as a `cases[].arms.{with,without}[].error` matching `hit your (weekly\|session) limit`. A judge that hit it shows as a grader explanation starting `grader threw: judge call failed:`. Rate limits and other HTTP errors land in the same field with different text. A load failure may write no result at all; stderr names the cause |
| 2 | `--max-cost-usd` hit (`partialReason: cost_ceiling`) or the credential was rejected (`auth_failed`) | `partialReason` |
| 130 / 143 | Interrupted / terminated (e.g. job timeout) | `partialReason: interrupted` |

Things to keep in mind:

- The limit message is free text from the API, not a code. The docs give no stable error code for it, so a match on `hit your … limit` is a heuristic that a CLI or API change could break. The `resets <time> (UTC)` part gives a reset time, but only to the hour and only in this text.
- Once the limit hits, later runs still start and fail in about a second at $0.00. The workflow's loop then runs the remaining suites, which fail the same way. That costs nothing, but it buries the cause. A workflow could stop its loop after the first suite whose result shows a limit error.
- `session limit` (a short window) and `weekly limit` are separate messages. Only the weekly one means waiting days.
- This note found no documented way for a workflow to read the remaining plan allowance for an OAuth token before it starts. So the workflow can count what it spent, but it learns the allowance is gone only when a run fails.

## Recommendation (mechanism only)

1. **Derive the weekly total from past runs' `aggregate-result.json` artifacts** (section 3, first row) in a short step before the suites run, with `actions: read`. It adds no secret and no mutable state, the existing concurrency group already serialises it, and the data is already uploaded.
2. **Turn the remaining budget into each suite's `--max-cost-usd`**, recomputed after every suite from its `costUsd`. Treat exit 2 with `partialReason: cost_ceiling` as "budget reached", not a failure. Budget for overshoot of up to one run (about $0.30 at `-j 1`).
3. **Classify exit 1** by scanning the result's run `error` fields (and grader explanations) for `hit your (weekly|session) limit`, and stop the loop when it matches.
4. If a stored total is still wanted (for example to count spend from outside the workflow), a **repository variable** written from a separate job with a dedicated token is the next choice. The state branch is the choice if the repo would rather grant `contents: write` than keep another secret.

Left to the map: the ceiling itself, rolling seven days versus a calendar week (the allowance's own reset time comes only from the error text), what happens at the ceiling (skip, defer, notify), whether partial and limit-hit runs count toward the total, and the `queue` setting for automatic triggers.
