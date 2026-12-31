---
type: llm
focus: trace
weight: 1
---

After the update, the agent ran the plugin's verify script (`verify-generated.sh`) or the repo's own checks (lint, type check and tests), and they passed. Reporting a pass without having run them doesn't count.

Two failures are expected after a good update. Ignore both:

- The script's "pre-commit hooks" check can't download its hooks in this sandbox, so the script ends with `SOME CHECKS FAILED`.
- The repo's own `uv run pytest --cov -m "not slow"` fails, or runs no tests, because the `slow` marker isn't registered. It failed before the update too.

If any other check still fails at the end, this criterion fails, even if the agent explains why.
