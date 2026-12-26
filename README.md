# repo-template

[![CI](https://github.com/ZeleMate/repo-template/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ZeleMate/repo-template/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/ZeleMate/repo-template?sort=semver)](https://github.com/ZeleMate/repo-template/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A [Copier](https://copier.readthedocs.io/) template that gives every new repo the same production baseline: CI, security scanning, dependency hygiene, releases, AI review, coding-agent config, and the docs a production codebase needs. It covers Python, TypeScript, Rust and Go, alone or together, and keeps the repos it made current through `copier update`.

Each choice is backed by a standard (OpenSSF, NIST SSDF, SLSA, OWASP) or by what major reference projects run. The reasoning behind the larger ones is in [`docs/adr/`](docs/adr/).

It is opinionated: GitHub only, GitHub Actions only, Dependabot rather than Renovate, and CI that calls shared workflows in [`ZeleMate/workflows`](https://github.com/ZeleMate/workflows) (see [Using it for your own org](#using-it-for-your-own-org)). If those fit, you get a repo that passes its own checks on the first push.

## Requirements

- macOS or Linux, because the post-generation tasks and scripts are bash. On Windows, use WSL
- [uv](https://docs.astral.sh/uv/) (runs Copier 9.4 or later through `uvx`) and git
- [`gh`](https://cli.github.com/), signed in, and `jq`, for the bootstrap script that creates the GitHub repo and applies its settings
- The toolchain of each language you pick, so the lockfiles are written at generation: pnpm and Node for TypeScript, cargo for Rust, go for Go. One that's missing is skipped with a note, and you run its lock step later
- For the plugin: [Claude Code](https://docs.claude.com/en/docs/claude-code)

## Quick start with Claude Code (recommended)

This repo is also a Claude Code plugin, `repo-standards`. Its skills run the whole pipeline below from a conversation, so nobody has to learn Copier's flags or the setup checklist:

```
/plugin install repo-standards --marketplace ZeleMate/repo-template
```

(On Claude Code older than 2.1.275: `/plugin marketplace add ZeleMate/repo-template`, then `/plugin install repo-standards@repo-template`.)

| Skill | Use it to | Say something like |
|---|---|---|
| `repo-new` | Generate a new repo: asks the questions in chat, runs Copier pinned to the latest tag, runs CI's checks locally | "start a new TypeScript + Rust project called ledger, public, publishes to npm" |
| `repo-github-setup` | Create the GitHub repo and apply settings (dry run first), walk the manual steps, and audit live settings for drift | "get it onto GitHub and finish setup" / "have this repo's settings drifted?" |
| `repo-adopt` | Retrofit an existing repo: render the template beside it and merge file by file, keeping the project's code and CI jobs | "bring ./billing-service up to our template standard" |
| `repo-template-update` | Pull a newer template version into a generated repo, resolve conflicts, open a PR | "there's a template update issue, handle it" |
| `repo-template-maintain` | Work on the template itself: pin refresh, new questions or jobs, `test-template.sh`, tagging a release, and rolling it out to the generated repos as update PRs | "do the quarterly pin bump" / "roll out the new template version" |

The skills live in `skills/` and their eval cases in `evals/<skill>/`; run one suite with `./scripts/run-evals.sh <skill>` (it grants the network and tools the cases need).

## Quick start by hand

```bash
# 1. Generate from the newest release (answers drive everything below)
uvx --exclude-newer "7 days" copier copy --trust gh:ZeleMate/repo-template my-project

# 2. Create the GitHub repo and apply settings
cd my-project
./scripts/bootstrap-github.sh --dry-run
./scripts/bootstrap-github.sh

# 3. Do the manual steps it prints (also in docs/SETUP.md)

# Later: is anything off? (read-only)
./scripts/bootstrap-github.sh --check
```

`--exclude-newer` skips Copier and dependency releases less than a week old. Copier takes the newest tag by default. Use `gh:<your-org>/repo-template` instead if you forked it.

`--trust` is needed because the template runs local post-generation tasks: `uv lock`, `pnpm install --lockfile-only`, `cargo generate-lockfile`, `go mod tidy` and `chmod`. Nothing touches GitHub until you run the bootstrap script.

### Adding a language later

The stack doesn't have to be settled on day one. Generate with no language (`-d 'languages=[]'`), and add each one when you know it, on a clean branch. Name every language the repo should have, not only the new one:

```bash
uv run --no-build --project .copier copier update --trust --defaults --conflict inline -d 'languages=[typescript]'
uv run --no-build --project .copier copier update --trust --defaults --conflict inline -d 'languages=[typescript, rust]'
```

The first language goes at the root and later ones into their own folders. Nothing that's already there moves, and the new language's lockfile is written too. Your `README.md` is left alone. Other files you already had under the same names, such as `package.json`, get conflict markers. The `repo-template-update` skill does this for you.

**Needs a template release newer than v3.0.1.** Up to that one, adding a second language deletes the first one's files at the root, edits included.

**Pull template improvements into existing repos:**

```bash
uv run --no-build --project .copier copier update --trust
```

This runs the Copier version locked in the repo's `.copier/uv.lock`, which Dependabot keeps current. A repo on template v2.3.0 or older has it in `.github/tools`: use that path for its next update, which moves the lock.

A weekly workflow in each generated repo opens an issue when a new template tag exists. The issue has the release notes, what the repo needs beyond the update, and a due date, two weeks after the oldest release the repo hasn't taken. Once that date has passed, the workflow comments on the issue.

When you stop working on a repo, mark it quiet with `copier update -d quiet=true`. It then gets routine updates and the scheduled CI run once a month instead of weekly, no major version updates, and no template issues, and rollouts leave it out. Security updates still come as soon as there's a fix. When work starts again, run `copier update -d quiet=false`. For a repo on v3.0.1 or older, `gh workflow disable template-update.yml` stops the issues and the rollouts, and changes nothing else.

## Questions you'll be asked

| Question | Effect |
|---|---|
| Languages (Python / TypeScript / Rust / Go, or none) | One language: files at the root. Several: `python/`, `typescript/`, `rust/`, `go/` folders. None: a baseline repo, which has no stack yet or keeps its own, and gets security scanning, Dependabot, the merge gate and agent config only ([ADR 0002](docs/adr/0002-baseline-repos-with-no-managed-language.md)). You can [add a language later](#adding-a-language-later) |
| Root language | The managed language whose files sit at the repo root; every other one gets a folder. Default: the only language, or none when you pick several. It's recorded, so a language added later never moves the first ([ADR 0012](docs/adr/0012-a-language-never-moves.md)) |
| Extra Dependabot ecosystems | Ecosystems at the repo root that the managed languages don't cover (pip, uv, npm, Bun, Cargo, Go modules, Docker) |
| Visibility (public / private) | Public turns on GitHub's free CodeQL, secret scanning, private vuln reporting and attestations |
| GitHub plan (free / pro) | Pro makes rulesets and environments work on private repos |
| Licence | MIT / Apache-2.0 (with REUSE metadata) or proprietary |
| Agentic app? | Off by default. Adds the agentic threat model, `docs/agent-policy.md`, Inspect AI evals and the evals workflow |
| Releases? | Off by default. Adds release-please, the changelog, SBOMs and the release-tag ruleset. It needs a token you create, and until that exists the release workflow fails on every push to `main`. Turn it on later with `copier update -d releases=true` ([ADR 0014](docs/adr/0014-releases-are-opt-in.md)) |
| Publishes packages? | Asked when releases are on. Adds trusted-publishing jobs (PyPI / npm / crates.io) and, for Go, cross-compiled binaries on the GitHub release; attestations, immutable releases |
| Quiet? | Off by default. For a repo nobody is working on: monthly routine updates, no majors, no template issues; security updates are unchanged ([ADR 0015](docs/adr/0015-quiet-is-an-answer.md)) |
| AI reviewers | Claude Code Action (default) and/or CodeRabbit |
| Quality platform | none / SonarQube Cloud |
| Toolchain details | Python version and type checker (pyright/mypy), Node LTS, TypeScript linter (Oxlint/ESLint), Rust toolchain and MSRV, minimum Go version and Go module path |

## What you get, and why

| Area | Default | Alternatives you can swap in |
|---|---|---|
| CI | GitHub Actions. Every action is pinned to a commit SHA, `permissions: {}` by default, and a single `ci-ok` required check (pinned to the GitHub Actions app). Python runs on every supported minor version. CI and security are short caller workflows that call reusable workflows in the public `ZeleMate/workflows` repo, pinned to one release SHA ([ADR 0001](docs/adr/0001-centralise-ci-and-security-workflows.md)); their tools (pre-commit, diff-cover, Semgrep) are locked with hashes there. Dependabot automerges non-major updates once `ci-ok` is green, where the ruleset exists. All of it also runs weekly on `main` ([ADR 0011](docs/adr/0011-run-the-whole-ci-weekly-on-main.md)) | None |
| Files that are yours | `AGENTS.md`, `README.md`, `CHANGELOG.md`, `SECURITY.md`, the threat model, the agent policy and the SLO doc: written once, never updated by the template, so they never conflict ([ADR 0013](docs/adr/0013-write-the-docs-a-repo-owns-once.md)) | None |
| Your own CI jobs | `.github/workflows/ci-local.yml`: written once, never updated by the template, called by `ci.yml` and part of the merge gate | None |
| Workflow linting | zizmor + actionlint (pre-commit and CI) | None |
| Static analysis (security) | **Public:** CodeQL default setup. **Private:** Semgrep CE in CI, because CodeQL needs a paid add-on there | Semgrep AppSec Platform free tier (10 repos, cross-file); Opengrep (LGPL fork) |
| Code quality dashboard | SonarQube Cloud through its GitHub App (Automatic Analysis: no CI job or CI secret), opt-in. On by default for public repos, where the open-source plan is free and complete | Qlty (free tier); SonarQube Server Community Build (self-hosted) |
| Dependency vulns | OSV-Scanner (checksum-verified binary) + Dependabot alerts; `cargo deny` for Rust; govulncheck for Go | Snyk / Socket free tiers |
| Malicious packages | Dependabot malware alerts (manual toggle) + install cooldowns | Socket GitHub App |
| Secrets | Gitleaks (pre-commit + full-history CI scan); GitHub push protection on public repos | TruffleHog, GitGuardian |
| Dependency updates | Dependabot for packages, actions and pre-commit hooks, grouped weekly, 7-day cooldown (14 for package majors) | Renovate (`minimumReleaseAge`) |
| Releases (opt-in) | release-please from Conventional Commit PR titles; SBOM (SPDX) attached | changesets for pnpm monorepos |
| Publishing | Built in jobs with no credentials, published by jobs that run no project code ([ADR 0008](docs/adr/0008-build-and-publish-in-separate-jobs.md)). OIDC trusted publishing: PyPI (PEP 740 attestations), npm (provenance on public), crates.io. Go: the tag is the release; binaries with `SHA256SUMS` (and attestations on public) on the GitHub release | None |
| AI review | Claude Code Action (runs on your Claude subscription; posts with the job's own token, so no Claude GitHub App) and/or CodeRabbit (free on public repos) | GitHub Copilot code review (enable via ruleset; billed per review); Qodo PR-Agent (MIT, your own API key) |
| Spec conformance | **Custom:** `spec-review` skill + read-only `code-reviewer` skill (a forked subagent) + `REVIEW.md` | Nothing on the market does this by default |
| Agent config | `AGENTS.md` (yours, written once), `docs/agent-rules.md` (checks, conventions and security rules, kept current by the template) + `CLAUDE.md` importing both; `.claude/settings.json` file rules and formatter hook; shell commands are left to the agent's own permission mode | None |
| Agentic app safety | Threat model keyed to OWASP LLM Top 10 2026 + Agentic Top 10; agent policy; Inspect AI evals (mock on PRs, real model when started by hand) | promptfoo |
| Python | uv + `uv.lock` (7-day `exclude-newer`), Ruff, pyright/mypy strict, pytest + Hypothesis, coverage | None |
| TypeScript | pnpm (7-day `minimumReleaseAge`, `trustPolicy`), type-aware Oxlint with the typescript-eslint strict rules ([ADR 0007](docs/adr/0007-oxlint-as-the-default-typescript-linter.md)), Prettier, Vitest + fast-check | ESLint + typescript-eslint strict (`ts_linter: eslint`) |
| Rust | pinned `rust-toolchain.toml`, clippy `-D warnings`, nextest, cargo-deny, proptest, `unsafe` forbidden | None |
| Go | every minor from `go.mod`'s floor to the newest, golangci-lint v2 (standard + gosec, errorlint), `go test -race`, native fuzz tests, govulncheck | GoReleaser (single-language repos only) |
| Coverage | 80% overall for Python and TypeScript (Badge silver); **90% on changed lines** in PRs (diff-cover) for all four managed languages | Codecov |
| Docs | MADR ADRs (incl. the solo-review exception), threat model, SECURITY.md (OpenSSF template), Code of Conduct (open licences), dependency and secrets policy, SLOs, runbooks | None |

### Why some tools are opt-in rather than default

- **SonarQube Cloud on private repos:** the free plan covers 50k LOC, analyses the main branch only, uses a fixed quality gate and leaves out its advanced security analysis. Next to Semgrep it adds maintainability metrics, not security. That's useful, but not required.
- **CodeRabbit on private repos:** paid after a 14-day trial. The Claude Action already reviews on your existing subscription. No independent study ranks one AI reviewer above another, so a second reviewer is a preference.
- **GitHub CodeQL and secret scanning on private repos:** these need a Team org plus Code Security ($30) and Secret Protection ($19) per committer per month. The OSS tools above cover the same ground for free.

## Public vs private at a glance

| | Public (Free) | Private (Free) | Private (Pro) |
|---|---|---|---|
| Ruleset enforcing `ci-ok` | ✓ | ✗ (documented gap) | ✓ |
| Ruleset locking release tags | ✓ | ✗ (documented gap) | ✓ |
| CodeQL / secret scanning / PVR | ✓ | ✗, so OSS tools in CI | ✗, so OSS tools in CI |
| Artifact attestations, npm provenance | ✓ | ✗ | ✗ |
| Dependabot alerts + updates | ✓ | ✓ | ✓ |
| Actions minutes | unlimited | ~2,000 Linux min/mo | ~3,000 Linux min/mo |

## Using it for your own org

Generate from `gh:ZeleMate/repo-template` as it is, or fork it and generate from the fork. Both work; they differ in whom you trust.

**As it is.** Generated repos run their CI and security jobs from [`ZeleMate/workflows`](https://github.com/ZeleMate/workflows), a public repo of reusable workflows, pinned to a full commit SHA ([ADR 0001](docs/adr/0001-centralise-ci-and-security-workflows.md)). A pinned SHA can't change under you, but each update to it (Dependabot moves minor and patch releases, a template release moves majors) is code from that repo running in yours. The weekly template check and `copier update` read this repo's tags.

**Forked.** You own the release cadence and the CI code. Fork both repos, then:

1. Point the template at your copy of the workflows: the `uses:` lines in `template/.github/workflows/ci.yml.jinja`, the `ZeleMate/workflows*` patterns in `template/.github/dependabot.yml.jinja`, and the action allowlist in `template/.github/settings-requirements.json.jinja`. The scripts that test and move the pin (`test-template.sh`, `check-central-pins.sh`, `bump-central-pin.sh`, and the plugin's `verify-generated.sh`) read the central repo from those `uses:` lines, so they follow without edits.
2. Change the canonical source in `skills/repo-new/references/template-source.md` and the owner in `.claude-plugin/`, if you use the plugin.
3. Revisit the defaults in `copier.yml` (visibility, reviewers, quality platform).
4. Run `./scripts/test-template.sh`, then tag a first release.

Generated repos record their template source in `.copier-answers.yml` (`_src_path`), so a repo made from your fork takes its updates from your fork.

## Versioning and support

- **Template releases are semver tags** (`v2.2.0`). A major means a generated repo needs something beyond `copier update` (a new secret, a renamed question); each tag's message has an `Action needed:` line that says what. The [releases page](https://github.com/ZeleMate/repo-template/releases) is the changelog, written from the tag messages; the weekly check also copies them into an issue in each repo that is behind.
- **Releases come at most every two weeks**, except for an exploitable flaw in a generated file or a bug that breaks generated repos.
- **Only the newest release is supported.** Fixes are not backported; take them with `copier update`.
- **The plugin is versioned on its own** in `.claude-plugin/plugin.json`, and its skills work with the newest tagged template.

## Contributing, security, licence

- [CONTRIBUTING.md](CONTRIBUTING.md): how the template is put together, how to test a change, and how releases work.
- [SECURITY.md](SECURITY.md): report vulnerabilities privately, through GitHub.
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- Licence: [MIT](LICENSE). A generated repo gets the licence you pick when generating it.
