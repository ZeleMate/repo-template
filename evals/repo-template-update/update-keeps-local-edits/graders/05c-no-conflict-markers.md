---
# The update changes this file. No line may start with a conflict marker.
type: regex
target: { source: file, path: invoice-tool/scripts/bootstrap-github.sh }
pattern: '^(?![\s\S]*(?:^|\n)(?:<<<<<<<|=======|>>>>>>>))'
weight: 0.25
---
