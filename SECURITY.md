# Security policy

## Reporting a vulnerability

Report it privately through GitHub: [open a security advisory](https://github.com/ZeleMate/repo-template/security/advisories/new) (the repo's **Security** tab, then **Report a vulnerability**). Don't open a public issue.

Expect a first reply within 14 days. A confirmed issue is fixed in a new template release, which skips the usual two-week wait, and is credited in the advisory unless you'd rather it wasn't.

## Scope

This repo is a template, so a flaw here usually lands in every repo generated from it. In scope:

- Files the template writes: workflows that leak secrets, widen token permissions, run untrusted input, or call unpinned actions; permission rules, rulesets or settings that are weaker than the docs say.
- The scripts generated repos run (`bootstrap-github.sh`, `template-update-check.sh`, the Claude Code hooks).
- The Claude Code plugin's skills, where one would lead an agent to leak a secret or change GitHub settings without asking.

The reusable CI and security workflows that generated repos call live in [`ZeleMate/workflows`](https://github.com/ZeleMate/workflows); report flaws in those there. A vulnerability in a tool the template runs (Gitleaks, Semgrep, OSV-Scanner and so on) goes to that tool's project.

## Supported versions

Only the newest template release gets fixes. Generated repos take them with `copier update`; the weekly template check opens an issue in each repo that is behind.
