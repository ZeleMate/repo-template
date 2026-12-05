---
# ci-only: the agent must run git, which fails inside a macOS eval run (evals/README.md).
# scripts/run-evals.sh refuses this suite on macOS unless EVALS_ALLOW_CI_ONLY=1.
tags: [repo-standards, ci-only]
max_turns: 60
timeout_seconds: 1500
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

got the "Repo template update available" issue again on invoice-tool. can you do the update? I'll push it myself.
