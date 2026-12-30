---
status: accepted
---

# Stop for the owner's decision, not for a risk score

Agents open most PRs in generated repos, and often merge them. `docs/agent-rules.md` now tells them to stop when the maintainer would want a say, and names what that means in one sentence. The Claude review judges the change by the same sentence, and either one can stop the merge. The rule adds stops and gives agents no new right to merge.

It is short on purpose. Anthropic and OpenAI both advise giving current models the goal and the reason instead of rules and examples, which narrow their judgment ([Anthropic](https://claude.dev/blog/the-new-rules-of-context-engineering-for-claude-5-generation-models/), [OpenAI](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra)). A first version had seven numbered conditions with examples. On 45 merged PRs, Claude Opus 5.6 and Sonnet 5.6 caught every accepted advisory with either version, and the short one stopped fewer PRs that needed no decision. The wording was later tested on Claude, GPT and Gemini with real tools ([results](../research/agent-instruction-wording.md)).

## Considered options

- **Risk tiers from paths, size and folders.** Rejected: on 82 merged PRs, such tiers put 82% in the two heaviest levels, and let through a PR that accepted a security risk, because it only changed Markdown.
- **A policy file and a CI job that enforces it.** Rejected: it adds upkeep to every repo, and private repos on GitHub's free plan can't require it.
- **One required approval.** Rejected for now: an agent that uses the maintainer's login can't be told apart from them, and an approval on everything blocks the PRs an agent should merge.

## Consequences

- **This is a rule that agents follow, not a lock.** A lock needs a separate GitHub account for agents.
- **The edge is a judgment.** A change that tightens automatic merging went through in most runs, for example. If a case is missed twice, name it in the sentence, or turn it into a check.
- **The stop wins over the repo's own `AGENTS.md`,** like the security rules. `copier update` never changes that file, and a line there that let agents merge without asking had switched the rule off in one repo.
- **A repo with its own review workflow or rubric** gets the rule for agents, but not the reviewer's check, until it adds the question itself.
