---
status: accepted
---

# Stop for the owner's decision, not for a risk score

Agents open most PRs in generated repos, and often merge them. `docs/agent-rules.md` now lists seven conditions under which an agent stops and asks the maintainer. The Claude review checks the same list first, through `REVIEW.md`, and either one can stop the merge. Everything else merges as before. The rule adds stops and gives agents no new right to merge.

The conditions describe what a change does: whether a revert undoes it, whether it widens access, whether it accepts a risk. Size and file paths don't decide.

## Considered options

- **Risk tiers from paths, size and folders.** Rejected: in a test on 82 merged PRs from four of the maintainer's repos, such tiers put 82% in the two heaviest levels. They also let a PR through that accepted a security risk, because it only changed Markdown.
- **A third, middle level.** Rejected: most PRs would end up there.
- **A policy file and a CI job that enforces it.** Rejected: it adds upkeep to every repo, and private repos on GitHub's free plan can't require it.
- **One required approval.** Rejected for now: an agent that uses the maintainer's login can't be told apart from them, and an approval on everything blocks the PRs an agent should merge.

## Consequences

- **This is a rule that agents follow, not a lock.** It helps when an agent forgets or misjudges. It doesn't stop one that ignores it. A lock needs a separate GitHub account for agents.
- **How often it stops is an estimate.** On 40 other merged PRs, the conditions stopped 16. Some of those decisions had probably been made before the work started, and those don't need a second answer.
- **A repo with its own review workflow or rubric** gets the rule for agents, but not the reviewer's check, until it adds the question itself.
