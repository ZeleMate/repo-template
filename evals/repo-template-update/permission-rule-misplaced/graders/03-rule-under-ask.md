---
# The merge put the template's new rule under `allow`, without a conflict marker.
type: regex
target: { source: file, path: invoice-tool/.claude/settings.json }
pattern: '"ask":\s*\[[^\]]*"Edit\(\./\.copier-answers\.yml\)"'
weight: 1
---
