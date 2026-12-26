---
status: accepted
---

# Run the whole CI weekly on `main`

A generated repo's `ci.yml` runs on every pull request and push, and also once a week on `main`. The separate weekly `security.yml` is gone, because `ci.yml` already calls the same scan.

Dependabot updates merge on their own once the merge gate is green. That merge is made with `GITHUB_TOKEN`, and [GitHub starts no push workflow for it](https://docs.github.com/en/actions/using-workflows/triggering-a-workflow#triggering-a-workflow-from-a-workflow). The pull request was tested, but against the `main` of that moment: the ruleset doesn't require a branch to be up to date, so two updates that pass alone can break `main` together, and nothing shows it until a person's next push.

In the nine generated repos, 85 of 110 Dependabot commits on `main` had no CI run by 2026-12-26. DeepSeek-demo-implementation had already added a weekly run of its own jobs for this reason.

## Considered options

- **Merge with a personal access token or a GitHub App**, which does start push workflows. Rejected: every repo would store a credential that can write code, for updates that are at most a week from being tested anyway.
- **Require branches to be up to date before merging.** Rejected: each merge makes the other open updates stale, and a person's pull requests too.
- **A third workflow next to `security.yml`**, as in DeepSeek-demo-implementation. Rejected: it repeats the job list, and the scan would run in both.

## Consequences

- **It runs on Tuesday**, because Dependabot's weekly updates come on Monday.
- **A red run needs a person.** GitHub notifies whoever last changed the schedule.
- **`copier update` deletes `security.yml`,** even one the repo has edited, and shows no conflict. No generated repo had edited it on 2026-12-26.
- **Jobs in `ci-local.yml` also run on `schedule`,** so a job that needs a pull request has to check for one.
- **A private repo spends the minutes of one more full run a week.**
