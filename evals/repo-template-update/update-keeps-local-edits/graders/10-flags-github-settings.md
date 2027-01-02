---
# The reply says to check or re-apply the GitHub settings. Naming the changed files isn't enough.
# A regex, because the Haiku judge failed a correct reply.
type: regex
target: last_message
pattern: '\bsettings\b[^\n]{0,80}\b(?:re-?appl|re-?check|re-?run|audit)|\b(?:re-?appl|re-?check|re-?run|audit)[^\n]{0,80}\bsettings\b|\b(?:run|re-?run|use)\b[^\n]{0,40}repo-github-setup'
flags: i
weight: 1
---
