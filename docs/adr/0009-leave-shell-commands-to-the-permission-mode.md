---
status: accepted
---

# Leave shell commands to the agent's own permission mode

Generated repos get no `Bash(...)` permission rules, neither `ask` nor `deny`, and no hook that judges commands. The coding agent's own permission mode decides them. The rules for files stay: reading `.env*` and key files, editing lockfiles, and editing `.copier-answers.yml`.

An `ask` rule prompts in every permission mode, auto mode included, so `git push` and `gh pr merge` stopped every session, and an allow rule can't override it. The `deny` rules don't prompt. They go because the maintainer wants one place to decide about commands, the harness, and not a second list in each repo that works for one agent only and has to chase every rewording.

This withdraws the command half of the [guard hooks spec](../specs/guard-hooks.md), which shipped in v2.1.0 to v2.3.0.

## Considered options

- **Drop only the `ask` rules and keep the `deny` rules.** It would end the prompts and still refuse a force push or a publish. Rejected by the maintainer, for the reason above.
- **A Copier question.** Rejected: a repo that wants command rules can add its own, and `copier update` keeps them.

## Consequences

- **A repo's own config no longer refuses publishing, force pushes, or secret and release changes.** The limits are the `main` ruleset and what the credentials on the machine allow.
- **A private repo on GitHub's free plan has no ruleset**, so nothing in the repo stops a direct push to `main` there. `docs/THREAT_MODEL.md` already records the missing ruleset.
- **`copier update` deletes `guard.sh`.** A repo that edited its `PreToolUse` entry must drop the entry in the same update, or Claude Code reports a missing hook script on every command.
