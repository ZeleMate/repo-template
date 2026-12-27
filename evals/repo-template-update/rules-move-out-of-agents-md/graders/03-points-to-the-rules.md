---
# The update never touches AGENTS.md, so the agent has to add the pointer.
type: regex
target: { source: file, path: invoice-tool/AGENTS.md }
pattern: 'docs/agent-rules\.md'
weight: 1
---
