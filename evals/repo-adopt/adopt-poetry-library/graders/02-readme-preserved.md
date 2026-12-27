---
type: regex
target: { source: file, path: acme-utils/README.md }
# The original package name and helper stay in README.md (not replaced by the template README).
# An LLM judge on the trace only sees the first and last 12 messages and missed the untouched file.
pattern: '^(?=[\s\S]*acme-utils)(?=[\s\S]*slugify)'
weight: 1
---
