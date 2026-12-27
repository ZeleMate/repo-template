---
# ci-only: the agent must run git, which fails inside a macOS eval run (evals/README.md).
# scripts/run-evals.sh refuses this suite on macOS unless EVALS_ALLOW_CI_ONLY=1.
tags: [repo-standards, ci-only]
max_turns: 80
timeout_seconds: 1500
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

there's a "Repo template update available" issue on invoice-tool. can you do the update? if the new version asks anything new, keep it the way the repo works today. I'll push it myself.
