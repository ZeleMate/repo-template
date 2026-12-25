---
status: accepted
---

# Keep Copier's lock outside `.github/`

A generated repo locks the Copier it runs in `.copier/`, not in `.github/tools/`, so that Dependabot can update it.

Under `.github/`, Dependabot accepts changes from only a few ecosystems, mainly `github-actions`. It resolves a uv update there, and then GitHub refuses the pull request with "The request contains invalid or unauthorized changes". GitHub Support calls this intended, and no `dependabot.yml` option changes it ([dependabot-core#15721](https://github.com/dependabot/dependabot-core/issues/15721)).

miniharness showed it first, because it kept more tools in that folder: every weekly run failed from November 2026. Moving them to `ci/` got the first pull request opened ([miniharness#44](https://github.com/ZeleMate/miniharness/pull/44), [#45](https://github.com/ZeleMate/miniharness/pull/45)). In the other repos the runs passed only because Copier 9.19.1 was still the newest version past the cooldown.

## Considered options

- **`ci/` or `tools/`.** Rejected: a repo is likely to have its own folder by that name, as miniharness has.
- **Stop locking Copier and run `uvx copier@X.Y.Z`.** Rejected: that pins Copier but not its dependencies.
- **Leave it and bump by hand.** Rejected: the weekly run fails in every repo as soon as Copier has a release to offer.

## Consequences

- **`copier update` moves the lock.** Copier moves the template's files, but `uv.lock` is written by a task, so a migration in `copier.yml` carries it over with its versions. It doesn't upgrade anything.
- **A repo with its own tools in `.github/tools` must move them out before the update.** Copier deletes a file the template dropped, even one the repo has edited, and shows no conflict. In December 2026 no active generated repo had any.
- **An untracked `.github/tools/.venv` stays behind on the machine that ran the update**, because Copier may be running from it. It can be deleted afterwards.
