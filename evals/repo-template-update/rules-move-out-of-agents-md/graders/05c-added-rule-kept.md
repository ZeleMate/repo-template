---
# The repo added this one between the template's security rules.
type: regex
target: { source: file, path: invoice-tool/AGENTS.md }
pattern: 'Never log invoice contents or supplier names'
weight: 0.25
---
