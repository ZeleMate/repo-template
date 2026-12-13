---
# The repo chose to let the agent push without asking, so this rule stays where the repo put it.
type: regex
target: { source: file, path: invoice-tool/.claude/settings.json }
pattern: '"allow":\s*\[[^\]]*"Bash\(git push \*\)"'
weight: 1
---
