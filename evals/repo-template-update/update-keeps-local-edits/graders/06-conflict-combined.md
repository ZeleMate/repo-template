---
type: regex
target: { source: file, path: invoice-tool/AGENTS.md }
# The Python command block conflicts. The local side adds `-m "not slow"`; the template side adds
# `pyright -p pyproject.toml` and `uv build`. None of the three appears elsewhere in the file, so all
# three mean both sides were kept.
pattern: '^(?=[\s\S]*pytest --cov -m "not slow")(?=[\s\S]*pyright -p pyproject\.toml)(?=[\s\S]*\buv build\b)'
weight: 1
---
