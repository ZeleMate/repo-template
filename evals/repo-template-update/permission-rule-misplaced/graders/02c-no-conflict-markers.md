---
# The update changes this file. No line may start with a conflict marker.
type: regex
target: { source: file, path: invoice-tool/.copier-answers.yml }
pattern: '^(?![\s\S]*(?:^|\n)(?:<<<<<<<|=======|>>>>>>>))'
weight: 0.33
---
