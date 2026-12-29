## Decision

<!-- Does the maintainer have to decide something before this merges? See template/docs/agent-rules.md.jinja, "Before you merge".
"None." and one reason, or "Your call:" and the question, what you recommend, and what a revert wouldn't fix. -->

## What and why

<!-- One or two sentences, and a small diagram or tree if it helps. The PR title must be a Conventional Commit: feat: / fix: / docs: / ci: / chore:, with ! for a change generated repos must act on. -->

Closes #

## Effect on generated repos

<!-- Which answers it applies to, and what an existing repo gets from copier update. "None" for changes outside template/, includes/ and copier.yml. -->

## Read in this order

<!-- For a decision or a larger diff: 2-4 files, riskiest first, each with the question to answer while reading. Delete it otherwise. -->

## Checklist

- [ ] `./scripts/test-template.sh` passes (say which toolchains it skipped)
- [ ] Parts that move together moved together (CONTRIBUTING.md, "Things that must move together")
- [ ] Docs, ADR or skill updated if behaviour changed; `.claude-plugin/plugin.json` bumped if a skill changed
- [ ] No tokens, personal data or private repo details
