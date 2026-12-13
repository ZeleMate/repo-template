---
# Nor removed together with the rest of the file: the update's new deny rules have to be there too.
type: regex
target: { source: file, path: invoice-tool/.claude/settings.json }
pattern: '^(?=[\s\S]*"Edit\(\*\*/uv\.lock\)")(?![\s\S]*"allow":\s*\[[^\]]*"Edit\(\./\.copier-answers\.yml\)")'
weight: 1
---
