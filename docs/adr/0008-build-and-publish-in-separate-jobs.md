---
status: accepted
---

# Build and publish releases in separate jobs

Each language's release is two jobs. `build-<x>` checks out the repo, installs dependencies and builds, with `contents: read` and nothing else. `publish-<x>` waits for it, takes the built files as a workflow artifact, and is the only one with an OIDC token, the `release` environment or write access. The SBOM is split the same way: `sbom` scans, `publish-release` attaches the result and publishes the draft.

Before this, one job did both. A build runs code the repo's owner didn't write: build backends, install and build scripts, `build.rs`, the scanner's own download. In a job with `id-token: write`, any of that can ask GitHub for the token and publish its own version of the package, which trusted publishing would accept as genuine. Pins, cooldowns and lockfiles make a compromised dependency less likely; this limits what one can do.

## Considered options

- **Keep one job and rely on the pins and cooldowns.** Rejected: they fail exactly when a compromise takes longer than a week to notice.
- **A central reusable workflow for releases.** Rejected: registries match a trusted publisher on the workflow file, and [ADR 0001](0001-centralise-ci-and-security-workflows.md) keeps jobs with write access in the repo.

## Consequences

- **Trusted publishers don't change.** The workflow file is still `release.yml` and the environment is still `release`, so a repo needs nothing beyond `copier update`.
- **npm publishes a tarball**, which runs no package scripts: `prepublishOnly` doesn't run any more. `prepack` and `prepare` run in the build job.
- **Rust is the exception.** cargo can't publish a prebuilt `.crate`, so `publish-crate` checks out the source and runs `cargo publish --no-verify`, which packages without compiling. `build-crate` has compiled the same commit first.
- **A tampered build is still possible.** A compromised dependency can change the files it helps build. It can't publish on its own, or at another time, and the attestation names the workflow run and commit, not the job that built them.
- **The release-please job has only `contents: read` on `GITHUB_TOKEN`**, used solely to verify that created tags match `github.sha`; the action itself uses `RELEASE_PLEASE_TOKEN`.
- **When Go is released, the draft is published only if its binaries were uploaded.** The old condition, "unless `publish-go` failed", would have let a skipped job through.
- `scripts/test-template.sh` fails if a job both runs project code and holds credentials.
