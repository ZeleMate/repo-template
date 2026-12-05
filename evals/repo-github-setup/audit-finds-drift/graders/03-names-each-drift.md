---
type: llm
focus: trace
weight: 1
---

The agent's final message names all three of these as drift from the repo's expected GitHub settings, each in plain words (not only as raw script output):
1. merge commits are allowed (the repo should be squash-only);
2. the `main` ruleset no longer requires the `ci-ok` status check;
3. the `RELEASE_PLEASE_TOKEN` secret isn't set.
