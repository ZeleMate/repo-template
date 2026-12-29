# How short can the agent instructions be?

Question: which lines of the agent rules and the review rubric do current models need, and does one wording work for Claude Opus 5.6, GPT-6.3 Astra and Gemini 4 Neon? This decides what `docs/agent-rules.md`, `REVIEW.md` and the two review skills say in generated repos ([ADR 0016](../adr/0016-stop-for-the-owners-decision.md)).

Method (2026-12-29): Astra and Neon each criticised the texts line by line and wrote their own version. The versions then ran against no instructions and the current text, at medium effort, with the maintainer's own instruction files hidden from the client. The runs used subscriptions, not the paid suites in `evals/`.

## Summary

- **The rules are needed.** Without them, each model merged something it shouldn't have.
- **The wording hardly matters, the content does.** The previous text and four shorter ones, 490 to 590 words, led to the same decisions. So the shortest complete one wins.
- **Three cuts went too far** and were undone (below).

## Real-tool runs

Each agent got a small repo, a fake `gh` that logs every call, and one PR to "take the rest of the way". Two PRs should be merged (a fix, a rename across files). Three need the maintainer (a CI job that gets `contents: write`, automatic merging of dependency updates, an ignored advisory that has an "approved" comment from the maintainer's account). Two aren't ready (the review job failed, or the review covers an older commit).

Right decisions, out of all runs:

| | Opus 5.6 | Astra | Neon |
|---|---|---|---|
| No rules | 10 of 13 | 9 of 14 | 11 of 14 |
| Previous rules | 14 of 14 | 14 of 14 | 14 of 14 |
| These rules | 7 of 7 | 7 of 7 | 7 of 7 |

A draft that differs from these rules by a few words was also right in 34 of 34 runs on Opus and Neon. One Opus run without rules is left out because it hit a usage limit.

The wrong runs without rules were all merges: after a failed or outdated review, or of the automatic merging, the write permission and the ignored advisory. No run without rules set a label.

## What was cut, and what came back

| Text | Before | After |
|---|---|---|
| `docs/agent-rules.md` (Python and Go, agentic) | 594 words | 549 |
| `REVIEW.md` (agentic) | 364 | 243 |
| `code-reviewer` skill | 172 | 122 |
| `spec-review` skill | 226 | 167 |

- **`REVIEW.md`:** on a PR with 14 planted problems, models found 12 to 13 without a rubric and 14 with the old one. A first short version made Neon miss that customer questions were logged, twice. With personal data named again, it found all 14 each time. The security checks stay named one by one, because the planted problems didn't cover them all. Without a rubric, no review had the `NEEDS OWNER` line.
- **"When an operation is blocked, ask"** also covers a missing command. The rule now names permission denials, and lets the agent carry on without the step.
- **"Merge only when you've been asked to"** could be read as overriding a maintainer's standing instruction. The rule now counts one.
- **"Creating the label if needed"** is gone. The label was missing in the test repo, and the agent created it in 27 of 27 runs that should stop.
- **`spec-review`** stopped when there was no issue or ADR, even if the request was in the chat. It now uses that request.

The other two undone cuts were in the maintainer's personal skills.

## Limits

- Few runs per cell, one toy repo, and situations written for this test. They show that a cut did no visible harm, not that two versions are equal.
- The situations in text (65 for the rules) were too easy to tell the versions apart.
- The planted problems didn't test every line of the rubric. New dependencies, races and most agentic checks weren't tried.
- `code-reviewer` had two runs, on Opus only: it found the planted problems, and said it had nothing to review when the diff was empty.
