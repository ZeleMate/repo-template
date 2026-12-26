---
status: accepted
---

# Releases are opt-in, and the defaults follow what repos use

A new answer, `releases`, decides whether the template releases a repo. It's off by default. Without it a repo gets no `release.yml`, release-please files, changelog, token requirement or release-tag ruleset. `publishes` is asked only when it's on, and turns it on when given alone. Two other defaults change: `agentic` is off, and `ai_reviewers` is Claude only.

Until v3.0.1 every repo with a managed language got the release workflow. It needs a token that a person creates by hand, and fails on every push to `main` until then, so a new repo started out red. On 2026-12-26 three of the nine generated repos had the workflow, and two of those had switched it off by hand. One of the two had still made five releases, all by hand.

The recorded answers of the nine repos:

| Answer | Old default | Repos that use it |
|---|---|---|
| `ai_reviewers` has CodeRabbit | yes, for public repos | 0 of 9 |
| `agentic` | yes | 3 of 9 |
| `quality_platform` is SonarQube Cloud | yes, for public repos | 7 of 9 |
| `visibility` is private | yes | 0 of 9 |

## Considered options

- **Keep the workflow, and let it pass with a warning without the token.** Rejected: a repo that wants releases would then not notice that it has none.
- **One question with three answers: none, releases, publish.** Rejected: `publishes` is recorded in existing repos, and replacing it would need a migration.
- **Make `visibility` public by default.** Rejected, although every repo is public. A repo made private by mistake is easy to fix. One made public by mistake may already have been copied. The `repo-new` skill always asks.
- **Turn SonarQube Cloud off by default too.** Rejected: most repos use it.

## Consequences

- **An existing repo keeps its release workflow** and its recorded answers. The update works this out from its previous answers. A repo that had switched the workflow off can now drop it with `-d releases=false`.
- **Turning releases on later is an answer change,** followed by the token and another run of the bootstrap.
- **`SECURITY.md` says that only the latest commit is supported** in a repo without releases, which is what the generated repos had written by hand.
- **A script that relied on the old defaults** has to pass `releases`, `agentic` or `ai_reviewers` itself.
