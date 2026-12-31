---
# The reply gives an answer to both new questions, in any order. 02-releases-kept checks the values on
# disk. A regex, because the Haiku judge failed correct replies about half the time.
type: regex
target: last_message
pattern: '^(?=[\s\S]*\breleases\b[^\n]{0,80}\b(?:true|kept|keeps?|stays?|enabled)\b)(?=[\s\S]*(?:\bquiet\b[^\n]{0,80}\b(?:false|active)\b|(?:\bnot|n''t) (?:marked )?`?quiet\b))'
flags: i
weight: 1
---
