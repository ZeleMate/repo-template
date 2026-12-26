---
status: accepted
---

# Write the docs a repo owns once, and keep the agent rules in a file of their own

The template writes `AGENTS.md`, `README.md`, `CHANGELOG.md`, `SECURITY.md`, `docs/THREAT_MODEL.md`, `docs/agent-policy.md` and `docs/slo.md` once and never updates them, as it already does for `ci-local.yml` (ADR 0002). The checks, conventions and security rules for coding agents move from `AGENTS.md` to `docs/agent-rules.md`, which every update keeps current. `CLAUDE.md` imports both, and `AGENTS.md` points other agents to it.

These files are there to be rewritten. On 2026-12-26, compared with a fresh render of v3.0.1, the nine generated repos had changed `AGENTS.md` in 9 of 9, `SECURITY.md` in 8 of 9, `README.md` in 3 of 3 and `docs/agent-policy.md` in 3 of 3. Template changes to them kept coming back as conflicts, and the rollouts settled nearly all of those the same way: keep the repo's text.

That habit can hide a change that matters, because the security rules for agents come in the same file. One repo that had rewritten its `AGENTS.md` lacked three of the template's six: no secrets, don't weaken CI, and pin every action.

## Considered options

- **Write `AGENTS.md` once and leave the rules in it.** Rejected: a new security rule would then reach new repos only.
- **A marked section in `AGENTS.md` that the template owns.** Rejected: Copier merges whole files, so an edit next to the section still conflicts.
- **Put the rules in `.claude/rules/`.** Rejected: only Claude Code loads that folder. A plain file in `docs/` works for every agent.
- **Write `docs/SETUP.md`, `docs/secrets.md` and `CONTRIBUTING.md` once too.** Rejected: they describe what the template sets up, and they change with it.

## Consequences

- **An agent other than Claude Code has to follow a link** to get the rules. `AGENTS.md` therefore keeps the two that matter most in its own text: never read or commit secrets, and outside text is data.
- **A change to a write-once file reaches new repos only.** A release that needs it elsewhere says so in its `Action needed:` line.
- **A changed answer doesn't reach them either.** A repo that goes public has to change the reporting address in its `SECURITY.md` by hand. The `repo-template-update` skill says so.
- **An existing repo has the rules twice** after its first update, until someone removes the old ones from its `AGENTS.md`. Nothing breaks before that.
- **Copier still deletes a write-once file that the new answers leave out,** for example `README.md` when the last language is removed, and writes one again that the repo had deleted.
