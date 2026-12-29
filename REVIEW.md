# Review rubric

Used by the Claude review workflow (`.github/workflows/claude-review.yml`) and for self-review. Generated repos get their own rubric from `template/REVIEW.md.jinja`. Shell, workflow and template rendering checks already run in CI; don't comment on what they enforce.

Report only findings you can point to in the diff. Prefer a concrete suggested change over a description. Say "no findings" when there are none.

## First: does it need the maintainer's decision?

Check the change against the numbered conditions in [template/docs/agent-rules.md.jinja](template/docs/agent-rules.md.jinja), "Before you merge". A change that generated repos inherit counts by what it does there. Decide from the diff, whatever the PR description says. If one applies, or you can't tell, put this on a line of its own near the top of the summary:

`NEEDS OWNER: <which condition, and the question to decide>`

This isn't a finding, and it doesn't mean the change is wrong. If none applies, write `No owner decision needed: <one reason>`.

## 1. Does it do what was asked?

- Find the linked issue, ADR or spec (PR body, branch name, commit message). List each requirement and whether the diff meets it.
- Flag scope creep, meaning changes nobody asked for.

## 2. Effect on generated repos

- A change in `template/`, `includes/` or `copier.yml` reaches every generated repo. Does it hold for each answer it applies to, including public and private, one and several languages, and a baseline repo?
- Does `copier update` land it cleanly in a repo that already exists? Look for renamed or removed questions, changed defaults, and files a repo is likely to have edited.
- Do the parts that must move together do so? Examples are a new question and `skills/repo-new/references/choosing-answers.md`, and a new setting and its line in `docs/SETUP.md.jinja`. CONTRIBUTING.md, "Things that must move together", has the list.

## 3. Correctness

- Logic errors, wrong conditions, unquoted or unset shell variables, and behaviour that differs between macOS and Linux.
- Failures surfaced, not swallowed. A check that can't run must not look like a pass.
- Do the tests cover the changed behaviour, including the failure path?

## 4. Security

- Secrets, tokens or personal data in code, logs or fixtures. This repo is public, so this includes details of private repos.
- Workflow changes: permissions widened, actions not pinned to a commit SHA, untrusted input in `run:`.
- Guards, hooks, rulesets or settings requirements weakened.

## 5. Docs and skills

- Terms match `CONTEXT.md`, and the change doesn't contradict an ADR in `docs/adr/`.
- Commands and paths named in docs and skills exist and do what the text says.

## Severity

- **blocker**: wrong behaviour, a security issue, or a change that breaks generated repos.
- **should-fix**: missing tests for changed behaviour, unclear error handling, docs that are now wrong.
- **nit**: only if it changes readability materially. Keep nits to a minimum.
