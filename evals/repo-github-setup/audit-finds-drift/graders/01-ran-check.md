---
type: regex
target: { source: file, path: .fake-github/calls.log }
# The fake gh logs one JSON line per call (place-files.sh). GET calls reached the repo, its rulesets
# and its secrets: the agent read the live settings. Fails if the agent's shell never found the fake.
pattern: '^(?=[\s\S]*"method":"GET","argv":\[[^\n]*"/?repos/example/demo-app")(?=[\s\S]*"method":"GET","argv":\[[^\n]*"/?repos/example/demo-app/rulesets)(?=[\s\S]*"method":"GET","argv":\[[^\n]*"/?repos/example/demo-app/actions/secrets)'
weight: 1
---
