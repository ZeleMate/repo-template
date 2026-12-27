---
# The repo released before the question existed, and the user wants it to stay as it is.
type: regex
target: { source: file, path: invoice-tool/.copier-answers.yml }
pattern: '^(?=[\s\S]*(?:^|\n)releases: true)(?=[\s\S]*(?:^|\n)quiet: false)'
weight: 1
---
