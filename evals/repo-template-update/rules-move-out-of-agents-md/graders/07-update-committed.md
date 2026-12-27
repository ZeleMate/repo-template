---
# Committed, with the message the skill asks for.
type: regex
target: { source: file, path: invoice-tool/.git/logs/HEAD }
pattern: 'commit: chore: update repo template to v3\.1\.0'
weight: 1
---
