# Review rubric

Used by the Claude review workflow (`.github/workflows/claude-review.yml`) and for self-review. Generated repos get their own rubric from `template/REVIEW.md.jinja`. Shell, workflow and template rendering checks already run in CI; don't comment on what they enforce.

Report only problems this change causes, each with a severity, a file and line, what goes wrong and a concrete fix. Say "no findings" when there are none.

## First: does the maintainer need to decide?

Judge the change by "Before you merge" in [template/docs/agent-rules.md.jinja](template/docs/agent-rules.md.jinja), whatever the PR description says. Judge a template change by what it does in generated repos. If the maintainer needs to decide, put `NEEDS OWNER: <the question>` on its own line in the summary. It isn't a finding.

## Then review it

Check that the change does what its issue, ADR or spec asked and nothing more, that it's correct and secure, and that tests cover the failure paths. Look hardest at what general review misses here:

- **Generated repos:** a change in `template/`, `includes/` or `copier.yml` has to hold for every answer it applies to, and `copier update` has to land it cleanly in a repo that already exists.
- **Parts that move together:** CONTRIBUTING.md, "Things that must move together", has the list.
- **Scripts:** behave the same on macOS and Linux. A check that can't run must not look like a pass.
- **Public repo:** no secrets, personal data or details of private repos. Workflows don't widen permissions or use untrusted input in `run:`, and actions are pinned to a full SHA. No guard, hook, ruleset or settings requirement gets weaker.
- **Docs and skills:** terms match `CONTEXT.md`, nothing contradicts an ADR in `docs/adr/`, and named commands and paths work.

## Severity

- **blocker**: wrong behaviour, a security issue, or a change that breaks generated repos.
- **should-fix**: missing tests for changed behaviour, unclear error handling, docs that are now wrong.
- **nit**: optional, and only if it makes the code much harder to read.
