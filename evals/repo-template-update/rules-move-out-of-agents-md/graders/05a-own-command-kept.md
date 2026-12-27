---
# The repo changed this command on purpose.
type: regex
target: { source: file, path: invoice-tool/AGENTS.md }
pattern: 'pytest --cov -m "not slow"'
weight: 0.25
---
