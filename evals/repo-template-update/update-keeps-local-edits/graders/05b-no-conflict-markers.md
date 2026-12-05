---
# The update changes this file. No line may start with a conflict marker.
type: regex
target: { source: file, path: invoice-tool/.github/workflows/template-update.yml }
pattern: '^(?![\s\S]*(?:^|\n)(?:<<<<<<<|=======|>>>>>>>))'
weight: 0.25
---
