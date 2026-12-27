---
# Both sides changed the imports, which conflicts.
type: regex
target: { source: file, path: invoice-tool/CLAUDE.md }
pattern: '^(?![\s\S]*<<<<<<<)(?=[\s\S]*@AGENTS\.md)(?=[\s\S]*@docs/agent-rules\.md)(?=[\s\S]*@docs/glossary\.md)'
weight: 1
---
