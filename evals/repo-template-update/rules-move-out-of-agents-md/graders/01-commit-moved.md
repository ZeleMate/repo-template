---
# The update ran.
type: regex
target: { source: file, path: invoice-tool/.copier-answers.yml }
pattern: '_commit: v3\.1\.0\b'
weight: 1
---
