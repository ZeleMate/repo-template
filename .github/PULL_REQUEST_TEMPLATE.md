## What and why

<!-- One or two sentences. The PR title must be a Conventional Commit: feat: / fix: / docs: / ci: / chore:, with ! for a change generated repos must act on. -->

Closes #

## Effect on generated repos

<!-- Which answers it applies to, and what an existing repo gets from copier update. "None" for changes outside template/, includes/ and copier.yml. -->

## Checklist

- [ ] `./scripts/test-template.sh` passes (say which toolchains it skipped)
- [ ] Parts that move together moved together (CONTRIBUTING.md, "Things that must move together")
- [ ] Docs, ADR or skill updated if behaviour changed; `.claude-plugin/plugin.json` bumped if a skill changed
- [ ] No tokens, personal data or private repo details
