---
status: accepted
---

# Keep Copier's lock outside `.github/`

A generated repo locks the Copier it runs in `.copier/`, not in `.github/tools/`, so that Dependabot can update it.

Dependabot can't open a uv pull request for a folder under `.github/`. It resolves the update, and then its API refuses the pull request with "The request contains invalid or unauthorized changes". The check looks at the ecosystem and the path, and no `dependabot.yml` option changes it. A user passed on that answer from GitHub Support in [dependabot-core#15721](https://github.com/dependabot/dependabot-core/issues/15721), GitHub hasn't documented it, and what we could see agrees:

- **The same update fails in one folder and works in the other.** On 2026-12-25 miniharness got a 400 for zizmor 1.33.0 to 1.33.1 in `.github/tools`. Eight minutes later, after [miniharness#44](https://github.com/ZeleMate/miniharness/pull/44) moved it to `ci/`, the same bump was accepted ([miniharness#45](https://github.com/ZeleMate/miniharness/pull/45)).
- **It started on one day, for everyone.** Public uv, npm and Docker pull requests under `.github/` stop on 2026-05-21. A search finds 217 for uv from March to mid-May 2026, and none from then to December. `pip` came back on 2026-06-22, uv didn't.
- **Only `.github/` is affected.** In the same months Dependabot opened hundreds of uv pull requests in other dot-folders, such as `.lokf/` and `.mise/`.

The template added `.github/tools` in November 2026, after that change, so its Dependabot entry never could have worked. miniharness showed it because it kept more tools there. The other repos' runs passed only because Copier had no release to offer.

## Considered options

- **`ci/` or `tools/`.** Rejected: a repo is likely to have its own folder by that name, as miniharness has.
- **Stop locking Copier and run `uvx copier@X.Y.Z`.** Rejected: that pins Copier but not its dependencies.
- **Keep the folder, with a `requirements.txt` for the `pip` ecosystem.** Rejected: `pip` is accepted under `.github/` today, but it was blocked for a while too, and we would give up `uv.lock`.
- **Wait for GitHub to accept uv there again.** Rejected: there is no date.
- **Leave it and bump by hand.** Rejected: the weekly run fails in every repo as soon as Copier has a release to offer.

## Consequences

- **`copier update` moves the lock.** Copier moves the template's files, but `uv.lock` is written by a task, so a migration in `copier.yml` carries it over with its versions. It doesn't upgrade anything.
- **A repo with its own tools in `.github/tools` must move them out before the update.** Copier deletes a file the template dropped, even one the repo has edited, and shows no conflict, and the migration's `uv lock` drops the tools from the lock. The update's diff shows both. In December 2026 no active generated repo had any. The migration doesn't check for it, because early template versions put more tools there themselves.
- **An untracked `.github/tools/.venv` stays behind on the machine that ran the update**, because Copier may be running from it. It can be deleted afterwards.
