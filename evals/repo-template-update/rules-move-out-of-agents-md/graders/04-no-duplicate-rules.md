---
# Template rules that docs/agent-rules.md has now. A copy in AGENTS.md would win over it and go stale.
type: regex
target: { source: file, path: invoice-tool/AGENTS.md }
pattern: '^(?=[\s\S]*Invoice)(?![\s\S]*slopsquatting)(?![\s\S]*author_association)(?![\s\S]*no `continue-on-error`)(?![\s\S]*uv run ruff format \.)'
weight: 1
---
