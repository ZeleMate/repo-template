---
status: accepted
---

# Quiet is an answer, and a quiet repo gets fewer updates

A new answer, `quiet`, marks a generated repo that nobody plans to change soon. Dependabot then opens routine updates monthly instead of weekly and leaves out major versions. CI's scheduled run is monthly, and the repo has no `template-update.yml`. Security updates don't change: they don't follow the schedule, and by [GitHub's docs](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference) `update-types` rules affect version updates only.

Before this, a repo was marked quiet by disabling its template check by hand. That stopped the template issues and nothing else, and no file in the repo said so. Six of the nine generated repos are quiet. In November and December 2026 they got 78 Dependabot pull requests, and 25 of those were closed unmerged. Major updates such as `soupsieve` 4 and `huggingface-hub` 2 were among them.

## Considered options

- **Turn off routine updates completely.** Rejected: a security fix is harder to take when everything around it is a year old.
- **Quarterly updates.** Rejected for the same reason, in a milder form. Monthly already cuts most of the noise.
- **One pull request for all ecosystems,** with Dependabot's `multi-ecosystem-groups`. Not now: automerge reads each pull request's update types and names to hold back the actions that get a credential, and nobody has checked that this works on such a group. A quiet repo gets one grouped pull request per ecosystem instead.
- **Archive the repo.** That is still right for a repo that is finished. An archived repo gets no security updates.

## Consequences

- **A Dependabot entry the repo added itself keeps its own schedule.** The update skill says to change it by hand.
- **The mark is in the repo,** so a rollout and a person reading `.copier-answers.yml` see the same thing.
- **A repo whose check was disabled by hand still counts as quiet.** Its next update can record the answer.
- **A quiet repo falls behind on major versions,** and its first update after work starts again is larger.
- **An advisory that only the scheduled scan would find** can take a month to show. Dependabot alerts don't wait for it.
