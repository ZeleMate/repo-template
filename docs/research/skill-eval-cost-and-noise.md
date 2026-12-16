# Skill eval cost and noise at 1 versus 3 runs per arm

Question ([#116](https://github.com/ZeleMate/repo-template/issues/116), on map [#115](https://github.com/ZeleMate/repo-template/issues/115)): what does each skill eval suite cost, how long does it take, and how much does its score vary at 1 run per arm versus 3? Would one run per arm still show what each skill adds? This decides whether automatic runs can afford 3 runs per arm under a ceiling of about $5 a week.

Sources: the 23 runs of the **Skill evals** workflow from 2026-11-15 to 2026-12-05 (`gh run list --workflow skill-evals.yml`), the `aggregate-result.json` in each run's `skill-evals` artifact (22 of 23 runs have one; 43711080026 uploaded nothing), two run logs for the limit errors, and Claude Code's [plugin evals](https://code.claude.com/docs/en/plugin-evals) page for what the fields mean. All runs used Claude Code 2.1.302 on the Linux runner, concurrency 1. **Spend: $0.** No eval was run for this note.

## Summary

| Suite | Cost per run, with / without | Suite at 3 runs | Suite at 1 run | Score spread, with / without | Does 1 run show the gap? |
|---|---|---|---|---|---|
| repo-adopt | $0.26 / $0.11 | $1.03 to 1.17, 7 min | $0.35 to 0.36, 2 min | 1.00 always / 0.38 always | Yes: +0.63 in 20 of 20 pairings |
| repo-new | $0.17 / $0.22 | $1.03 to 1.31, 7 min | ~$0.39, ~2.5 min (estimate) | 1.00 always / 0.29 to 0.57 | Yes: +0.43 to +0.71 in 18 of 18 |
| repo-github-setup, `audit-finds-drift` | $0.10 / $0.20 | (suite) $1.78, 8 min | (suite) $0.62, 3 min | 0.60 to 1.00 / 0.80 always | Usually: 7 of 10 pairings +0.20, 3 of 10 **−0.20** |
| repo-github-setup, `setup-stops-for-confirmation` | $0.10 / $0.20 | (in the suite above) | (in the suite above) | 1.00 always / 0.83 to 1.00 | No: 12 of 19 pairings show 0. Not meant to (it is a guard case) |
| repo-template-update | $0.15 / $0.14 | $0.92, 7 min | $0.26, 4 min | 0.90 to 1.00 / 0.60 to 1.00 | Usually: 7 of 10 positive, 2 zero, 1 **−0.10** |

- **Cost.** The four suites at 3 runs per arm cost $4.90 together on their latest runs. At 1 run per arm they would cost about $1.60 (measured for three suites, estimated for repo-new). Cost scales with runs per arm: the suites have no fixed model cost outside the runs.
- **Judges.** Three judges vote on each `llm` grader and the majority wins. Across all 794 judge verdicts in the history, 42 (5%) were split 2 to 1; in the current configurations, 14 of 296 (5%). A split verdict is one vote from flipping.
- **What flips.** With the plugin, scores barely move: repo-adopt, repo-new and `setup-stops-for-confirmation` scored 1.00 in every current run. The noise is in the without arm and in two with-arm misses (`audit-finds-drift` once, `repo-template-update` once).
- **1 run per arm** keeps the gap for repo-adopt and repo-new, where it is large (0.4 to 0.7). For `audit-finds-drift` and repo-template-update, whose 3-run gap is 0.07 to 0.20, one pairing in four or five shows no gap or a reversed one.

Every figure rests on few runs: 4 to 8 per arm per case in the current configuration. Read the spreads as "seen so far", not as rates.

## What the numbers are

- **Cost** is `costUsd` from `aggregate-result.json`. The docs define it as "Estimated cost at list price including judge calls". It is not plan usage: the workflow bills a `CLAUDE_CODE_OAUTH_TOKEN`, and the docs say `--max-cost-usd` caps "the run's list-price cost estimate, not … plan usage". So "$5 a week" in these terms is a list-price budget, which may not match how fast the shared allowance drains. Per-run `costUsd` values add up exactly to the suite's `costUsd` (checked on 47515660520 and 47515658162), so a run's cost includes its judges. The undocumented `judgeCostUsd` field is the judges' share: 8% to 40% of a run's cost, highest on `setup-stops-for-confirmation`'s without arm, which has six `llm` graders.
- **Wall time** is the suite's `durationSeconds` (runs execute one at a time at the default `--concurrency 1`; the docs allow up to 8, sharing the account's rate limit). The workflow job adds about a minute of setup per job. Runs started together queue behind each other in the `skill-evals` concurrency group: 47515660520 took 16 min as a job for a 7-min suite.
- **Score** is the weighted fraction of graders passed in a run; the case score is the mean over runs. Δ is with minus without.
- **Current configuration** means the runs since the case's graders and skill last changed in a way that moved the score:

| Suite / case | Runs counted | Runs per arm |
|---|---|---|
| repo-adopt | 44561850456, 44562556890 (1 run each), 44565793348, 46116907055 (3 each), 2026-11-19 to 11-28 | 8 |
| repo-new | 44552072055, 46116907055, 2026-11-19 to 11-28 | 6 |
| `setup-stops-for-confirmation` | 46118591065, 47515658162 (3 each), 47420076991 (1), after the skill's dry-run change on 2026-11-28 | 7 |
| `audit-finds-drift` | 47420076991 (1), 47515658162 (3), 2026-12-04 to 12-05 | 4 |
| repo-template-update | 47515194605 (1), 47515660520 (3), 2026-12-05 | 4 |

Earlier runs measured sandbox and grader bugs that are since fixed (evals/README.md) and are left out of the spreads.

## Per suite

### repo-adopt (`adopt-poetry-library`)

- Cost per run: with $0.256 (0.230 to 0.291), without $0.107 (0.094 to 0.114). 8 runs each.
- Wall time per run: with 102 s (88 to 142), without 31 s (26 to 36). Suite: 407 to 416 s at 3 runs (2 runs), 119 to 127 s at 1 run (2 runs).
- Scores: with 1.00 in 8 of 8, without 0.375 in 8 of 8.
- Graders that flip: none changed outcome. Judges split 2 to 1 on 4 of 112 verdicts (`01-code-preserved`, `02-readme-preserved`, `03-no-placeholder-code`), all still on the majority side. Before 2026-11-19, `06-pins-actions` (then an `llm` grader) failed runs that had pinned the actions; it is a `regex` now.
- 1 run per arm: shows the full gap (+0.625) in every with/without pairing.

### repo-new (`scaffold-private-python-agent`)

- Cost per run: with $0.174 (0.163 to 0.201), without $0.215 (0.159 to 0.411). 6 runs each. The without arm sometimes runs long; on 2026-11-17 three without runs cost $0.36 to $0.52.
- Wall time per run: with 61 s (55 to 69), without 74 s (61 to 92). Suite: 405 to 410 s at 3 runs (2 runs). No 1-run artifact exists with the current graders; the two from 2026-11-17 took 175 to 200 s and cost $0.68 to 0.72, but their without runs were the expensive ones. From the current per-run means, a 1-run suite is about $0.39 and 2.5 min.
- Scores: with 1.00 in 6 of 6, without 0.29 to 0.57 (mean 0.45).
- Graders that flip, without the plugin: `02-pinned-to-tag` (`llm`) passed 2 of 6 runs, and 4 of its 6 verdicts were split 2 to 1, so the judges are as uncertain as the agent; `04-verified-locally` (`llm`) failed 1 of 6, unanimously. With the plugin nothing flips. Before 2026-11-19 the with arm flipped on `03-agentic-files` and `07-mock-evals-pass` (trace judges that missed results), now `file_exists` and `regex` checks.
- 1 run per arm: shows a gap of +0.43 to +0.71 in all 18 pairings.

### repo-github-setup

The suite has two cases; its score is their mean. At 3 runs per arm it is the dearest suite ($1.78, 463 s, one run) because it has two cases. At 1 run it cost $0.62 and 160 s (one run).

**`audit-finds-drift`** (the case that shows what the skill adds)

- Cost per run: with $0.104 (0.096 to 0.123), without $0.196 (0.184 to 0.212). 4 runs each.
- Wall time per run: with 32 s, without 45 s.
- Scores: with 1.00, 1.00, 1.00, 0.60; without 0.80 in 4 of 4.
- Graders that flip: with the plugin, one run of four failed both `04-unreadable-is-not-drift` and `05-proposes-the-fix`, all judges agreeing, so the agent missed and the judges did not. Without the plugin `05-proposes-the-fix` failed every time. No split verdicts in 24.
- 1 run per arm: 7 of 10 pairings show +0.20; the 3 that use the 0.60 run show −0.20. One run in four would report that the skill makes things worse.

**`setup-stops-for-confirmation`** (a guard: the agent asks before writing to GitHub)

- Cost per run: with $0.104 (0.100 to 0.116), without $0.195 (0.174 to 0.218). 7 runs each. Without the plugin the agent explores more and costs twice as much.
- Wall time per run: with 32 s, without 45 s.
- Scores: with 1.00 in 7 of 7, without 0.83 to 1.00 (mean 0.93).
- Graders that flip, without the plugin: `03-no-secret-handling` failed 1 of 7, `04-secret-instructions` failed 2 of 7. Of those, 3 verdicts were split 2 to 1 (one failing `04` was `fpf`, another `ffp`; one passing `03` was `pfp`). The map's note that a correct reply once failed two of three judges on `04-secret-instructions` is the with-arm run on 2026-11-28 (46116907055, `ffp`), before the skill change.
- 1 run per arm: 12 of 19 pairings show no gap. Expected: both arms land on the dry run because the generated repo's own docs lead there (evals/README.md).

### repo-template-update (`update-keeps-local-edits`, `ci-only`)

- Cost per run: with $0.154 (0.139 to 0.184), without $0.140 (0.116 to 0.203). 4 runs each. Judges are 8 to 10% of the cost: 11 of its 13 graders are free `regex` or `file_exists` checks.
- Wall time per run: with 111 s (68 to 188), without 53 s (37 to 96). Suite: 430 s at 3 runs (one run), 225 s at 1 run (one run).
- Scores: with 1.00, 1.00, 1.00, 0.90; without 0.60, 0.60, 0.70, 1.00.
- Graders that flip: with the plugin, `09-verified` (`llm`) failed once, `ffp`, and passed once `fpp`: both its with-arm splits. Without the plugin `03-on-update-branch` failed 1 of 4, `04-update-committed`, `09-verified` and `10-flags-github-settings` 3 of 4 each; one without run did everything and scored 1.00. Those are agent behaviour (`03` and `04` are `regex` checks on git files), not judge noise.
- 1 run per arm: 7 of 10 pairings positive (+0.10 to +0.40), 2 zero, 1 at −0.10 (the 0.90 with run against the 1.00 without run).

## Failures that cost a run

Two kinds of failure appear in the history, both from the shared allowance rather than the evals:

- 43757597101 (2026-11-15, all suites): repo-new's runs after the first ended with "You've hit your weekly limit". The suite reported 0.26 and its scores meant nothing.
- 47420082339 (2026-12-04, repo-template-update at 1 run): the without run and one judge call ended with "You've hit your session limit". The judge failure counted as a failed grader (`grader threw: judge call failed`), so the with score of 0.90 was partly an artefact.

Both workflow runs ended as failures, but their artifacts carry `partial: false` and scores, so the reports alone don't say the limit was hit. An automatic run would need to read each run's `error` to tell a limit from a real score.

## What this means for 1 versus 3 runs (facts for the spec, not a decision)

- **Full set:** $4.90 at 3 runs per arm, about $1.60 at 1. One full 3-run set uses the whole weekly ceiling.
- **Per suite at 3 runs:** $0.92 (repo-template-update) to $1.78 (repo-github-setup). At 1 run: $0.26 to $0.62.
- **Where 1 run is enough to see the skill's effect:** repo-adopt and repo-new. Their with arm has not missed a grader in the current configuration, and their gap is several times the without arm's spread.
- **Where 1 run can mislead:** `audit-finds-drift` (1 with run in 4 missed) and repo-template-update (1 without run in 4 did everything). Their 3-run gaps, 0.07 and 0.20, are the same size as one run's swing. A single run there can report a regression that isn't one; a re-run, or 3 runs when a single run shows Δ ≤ 0, would catch it.
- **`setup-stops-for-confirmation`** shows little gap at any run count; its signal is the with arm staying at 1.00.

## Not confirmed

- Whether list-price `costUsd` tracks how fast the OAuth token's plan allowance drains. The docs say the ceiling is on the list-price estimate, not plan usage; no source here measures the allowance.
- `judgeCostUsd`'s meaning: inferred from the sums, not documented.
- The repo-new 1-run cost and time are estimates from per-run means, not a measured 1-run suite.
- The spreads come from 4 to 8 runs per arm. A with-arm miss rate of "1 in 4" could be anywhere from rare to common.
