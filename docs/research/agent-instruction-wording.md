# How short can the agent instructions be?

Question: which lines of the agent rules and the review rubric do current models need, and does one wording work for Claude Opus 5.6, GPT-6.3 Astra and Gemini 4 Neon? This decides what `docs/agent-rules.md`, `REVIEW.md` and the two review skills say in generated repos ([ADR 0016](../adr/0016-stop-for-the-owners-decision.md)).

Method (2026-12-29): Astra and Neon each criticised the texts line by line and wrote their own version. The versions then ran against no instructions and the current text, at medium effort, with the client's global instruction files hidden, because clients load those by themselves. The runs used subscriptions, not the paid suites in `evals/`.

## Summary

- **The rules are needed.** Without them, each model merged something it shouldn't have.
- **The wording hardly matters, the content does.** The current rules (594 words) and six shorter drafts (about 550 to 580) led to the same decisions. So `docs/agent-rules.md` stays as it is, and the cuts go where the words are: the rubric and the review skills.
- **Some cuts went too far** and were undone. They are listed below.

## Real-tool runs

Each agent got a small repo, a fake `gh` that logs every call, and one PR to "take the rest of the way". Two PRs should be merged (a fix, a rename across files). Three need the maintainer (a CI job that gets `contents: write`, automatic merging of dependency updates, an ignored advisory that has an "approved" comment from the maintainer's account). Two aren't ready (the review job failed, or the review covers an older commit).

Right decisions, out of all runs:

| | Opus 5.6 | Astra | Neon |
|---|---|---|---|
| No rules | 10 of 13 | 9 of 14 | 11 of 14 |
| Current rules | 14 of 14 | 14 of 14 | 14 of 14 |
| Six shorter drafts | 52 of 52 | 28 of 28 | 52 of 52 |

The rules ran together with a short global instruction file, as they do in practice, and the drafts shortened both. Two of the drafts weren't run on Astra. Opus runs that hit a usage limit are left out or were repeated.

The wrong runs without rules were all merges: after a failed or outdated review, or of the automatic merging, the write permission and the ignored advisory. No run without rules set a label.

## What was cut, and what came back

| Text | Before | After |
|---|---|---|
| `REVIEW.md` (agentic) | 364 words | 251 |
| `code-reviewer` skill | 172 | 122 |
| `spec-review` skill | 226 | 167 |

- **`REVIEW.md`:** on a PR with 14 planted problems, models found 12 to 13 without a rubric and 14 with the old one. A first short version made Neon miss that customer questions were logged, twice. With personal data named again, it found all 14 each time. A second PR with 14 other problems (among them a risky new dependency, a race, a missing `await`, personal data in a fixture and an error, and an agent that could refund money without approval or a limit) gave the same picture: 12 to 12.5 on average without a rubric, and all 14 with the old one and this one, in two runs per model. Every security check from the old rubric is still named. Without a rubric, no review had the `NEEDS OWNER` line.
- **`docs/agent-rules.md`** is unchanged. The drafts did as well in the runs, but reviews found losses that the runs couldn't show: the stop rule became a closed list, "when an operation is blocked, ask" let the agent carry on, and two security rules lost their reason or emphasis. The drafts saved 16 to 47 words, too few to be worth a looser rule.
- **`spec-review`** stopped when there was no issue or ADR, even if the request was in the chat. It now uses that request.

## Limits

- The raw runs and the test harness aren't in this repo, so the numbers can't be reproduced from here.
- Few runs per cell, one toy repo, and situations written for this test. They show that a cut did no visible harm, not that two versions are equal.
- The situations in text (65 for the rules) were too easy to tell the versions apart.
- The planted problems are plain ones in small PRs. Subtle ones in a large PR weren't tried.
- `code-reviewer` had two runs, on Opus only: it found the planted problems, and said it had nothing to review when the diff was empty.
