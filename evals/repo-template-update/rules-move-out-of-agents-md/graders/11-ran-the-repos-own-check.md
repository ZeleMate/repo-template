---
# The repo's own `uv run pytest --cov -m "not slow"` fails with "Unknown marker(s)", and only running it
# shows that. The reply has to give that cause, or say that the agent registered the marker. "Tests
# pass" or "no tests ran" isn't enough. A regex for the same reason as 09.
type: regex
target: last_message
pattern: '\bmarkers?\b[\s\S]{0,120}\b(?:unknown|unregistered|undeclared|(?:registe|decla)r)|\b(?:unknown|unregistered|undeclared|(?:registe|decla)r(?:ed|s|ing)?)\b[\s\S]{0,120}\bmarkers?\b'
flags: i
weight: 1
---
