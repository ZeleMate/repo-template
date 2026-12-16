# repo-template

A [Copier](https://copier.readthedocs.io/) template that gives every new repo the same production baseline: CI, security scanning, dependency hygiene, releases, AI review, coding-agent config, and the docs a production codebase needs. It covers Python, TypeScript, Rust and Go, alone or together.

The choices come from the research report *Repo standards for agentic stacks*. Each one is backed by a standard (OpenSSF, NIST SSDF, SLSA, OWASP) or by what major reference projects actually run.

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
# 1. Generate (answers drive everything below)
uvx copier copy --trust gh:<you>/repo-template my-project

# 2. Create the GitHub repo and apply settings
cd my-project
./scripts/bootstrap-github.sh --dry-run
./scripts/bootstrap-github.sh

# 3. Do the manual steps it prints (also in docs/SETUP.md)

# Later: is anything off? (read-only)
./scripts/bootstrap-github.sh --check
```

`--trust` is needed because the template runs local post-generation tasks: `uv lock`, `pnpm install --lockfile-only`, `cargo generate-lockfile` and `chmod`. Nothing touches GitHub until you run the bootstrap script.

**Pull template improvements into existing repos:**

```bash
uv run --no-build --project .github/tools copier update --trust
```

This runs the Copier version locked in the repo's `.github/tools/uv.lock`, which Dependabot keeps current.

A weekly workflow in each generated repo opens an issue when a new template tag exists. The issue has the release notes, what the repo needs beyond the update, and a due date: two weeks after the oldest release the repo hasn't taken. Once that date has passed, the workflow comments on the issue.

To mark a repo quiet, so that it gets no more of these issues and rollouts leave it out, run `gh workflow disable template-update.yml` in it.

## Questions you'll be asked

| Question | Effect |
|---|---|
| Languages (Python / TypeScript / Rust / Go, or none) | One language: files at the root. Several: `python/`, `typescript/`, `rust/`, `go/` folders. None: a baseline repo that keeps its own stack and gets security scanning, Dependabot, the merge gate and agent config only ([ADR 0002](docs/adr/0002-baseline-repos-with-no-managed-language.md)) |
| Extra Dependabot ecosystems | Ecosystems at the repo root that the managed languages don't cover (pip, uv, npm, Bun, Cargo, Go modules, Docker) |
| Visibility (public / private) | Public turns on GitHub's free CodeQL, secret scanning, private vuln reporting and attestations |
| GitHub plan (free / pro) | Pro makes rulesets and environments work on private repos |
| Licence | MIT / Apache-2.0 (with REUSE metadata) or proprietary |
| Agentic app? | Adds the agentic threat model, `docs/agent-policy.md`, Inspect AI evals and the evals workflow |
| Publishes releases? | Adds trusted-publishing jobs (PyPI / npm / crates.io) and, for Go, cross-compiled binaries on the GitHub release; attestations, immutable releases |
| AI reviewers | Claude Code Action and/or CodeRabbit |
| Quality platform | none / SonarQube Cloud |
| Toolchain details | Python version and type checker (pyright/mypy), Node LTS, TypeScript linter (Oxlint/ESLint), Rust toolchain and MSRV, minimum Go version and Go module path |

## What you get, and why

| Area | Default | Alternatives you can swap in |
|---|---|---|
| CI | GitHub Actions. Every action is pinned to a commit SHA, `permissions: {}` by default, and a single `ci-ok` required check (pinned to the GitHub Actions app). Python runs on every supported minor version. CI and security are short caller workflows that call reusable workflows in the public `ZeleMate/workflows` repo, pinned to one release SHA ([ADR 0001](docs/adr/0001-centralise-ci-and-security-workflows.md)); their tools (pre-commit, diff-cover, Semgrep) are locked with hashes there. Dependabot automerges non-major updates once `ci-ok` is green, where the ruleset exists | — |
| Your own CI jobs | `.github/workflows/ci-local.yml`: written once, never updated by the template, called by `ci.yml` and part of the merge gate | — |
| Workflow linting | zizmor + actionlint (pre-commit and CI) | — |
| Static analysis (security) | **Public:** CodeQL default setup. **Private:** Semgrep CE in CI, because CodeQL needs a paid add-on there | Semgrep AppSec Platform free tier (10 repos, cross-file); Opengrep (LGPL fork) |
| Code quality dashboard | SonarQube Cloud through its GitHub App (Automatic Analysis: no CI job or CI secret), opt-in. On by default for public repos, where the open-source plan is free and complete | Qlty (free tier); SonarQube Server Community Build (self-hosted) |
| Dependency vulns | OSV-Scanner (checksum-verified binary) + Dependabot alerts; `cargo deny` for Rust; govulncheck for Go | Snyk / Socket free tiers |
| Malicious packages | Dependabot malware alerts (manual toggle) + install cooldowns | Socket GitHub App |
| Secrets | Gitleaks (pre-commit + full-history CI scan); GitHub push protection on public repos | TruffleHog, GitGuardian |
| Dependency updates | Dependabot, grouped weekly, 7-day cooldown (14 for majors) | Renovate (`minimumReleaseAge`) |
| Releases | release-please from Conventional Commit PR titles; SBOM (SPDX) attached | changesets for pnpm monorepos |
| Publishing | OIDC trusted publishing: PyPI (PEP 740 attestations), npm (provenance on public), crates.io. Go: the tag is the release; binaries with `SHA256SUMS` (and attestations on public) on the GitHub release | — |
| AI review | Claude Code Action (runs on your Claude subscription; posts with the job's own token, so no Claude GitHub App) and/or CodeRabbit (free on public repos) | GitHub Copilot code review (enable via ruleset; billed per review); Qodo PR-Agent (MIT, your own API key) |
| Spec conformance | **Custom:** `spec-review` skill + read-only `code-reviewer` skill (a forked subagent) + `REVIEW.md` | Nothing on the market does this by default |
| Agent config | `AGENTS.md` (canonical) + `CLAUDE.md` importing it; `.claude/settings.json` deny rules, guard hook and formatter hook | — |
| Agentic app safety | Threat model keyed to OWASP LLM Top 10 2026 + Agentic Top 10; agent policy; Inspect AI evals (mock on PRs, real model nightly) | promptfoo |
| Python | uv + `uv.lock` (7-day `exclude-newer`), Ruff, pyright/mypy strict, pytest + Hypothesis, coverage | — |
| TypeScript | pnpm (7-day `minimumReleaseAge`, `trustPolicy`), type-aware Oxlint with the typescript-eslint strict rules ([ADR 0007](docs/adr/0007-oxlint-as-the-default-typescript-linter.md)), Prettier, Vitest + fast-check | ESLint + typescript-eslint strict (`ts_linter: eslint`) |
| Rust | pinned `rust-toolchain.toml`, clippy `-D warnings`, nextest, cargo-deny, proptest, `unsafe` forbidden | — |
| Go | every minor from `go.mod`'s floor to the newest, golangci-lint v2 (standard + gosec, errorlint), `go test -race`, native fuzz tests, govulncheck | GoReleaser (single-language repos only) |
| Coverage | 80% overall (Badge silver), **90% on changed lines** in PRs (diff-cover) | Codecov |
| Docs | MADR ADRs (incl. the solo-review exception), threat model, SECURITY.md (OpenSSF template), Code of Conduct (open licences), dependency and secrets policy, SLOs, runbooks | — |

### Why some tools are opt-in rather than default

- **SonarQube Cloud on private repos:** the free plan covers 50k LOC, analyses the main branch only, uses a fixed quality gate and leaves out its advanced security analysis. Next to Semgrep it adds maintainability metrics, not security. That's useful, but not required.
- **CodeRabbit on private repos:** paid after a 14-day trial. The Claude Action already reviews on your existing subscription. No independent study ranks one AI reviewer above another, so a second reviewer is a preference.
- **GitHub CodeQL and secret scanning on private repos:** these need a Team org plus Code Security ($30) and Secret Protection ($19) per committer per month. The OSS tools above cover the same ground for free.

## Public vs private at a glance

| | Public (Free) | Private (Free) | Private (Pro) |
|---|---|---|---|
| Ruleset enforcing `ci-ok` | ✓ | ✗ (documented gap) | ✓ |
| CodeQL / secret scanning / PVR | ✓ | ✗, so OSS tools in CI | ✗, so OSS tools in CI |
| Artifact attestations, npm provenance | ✓ | ✗ | ✗ |
| Dependabot alerts + updates | ✓ | ✓ | ✓ |
| Actions minutes | unlimited | ~2,000 Linux min/mo | ~3,000 Linux min/mo |

## Maintaining the template

- **A tag (`v1.2.0`) means a template release:** `copier update` and the weekly check use tags. Release only when generated repos get something worth taking, and at most once every two weeks. Two things skip the wait: an exploitable flaw in a copied file, and a template bug that breaks generated repos. The last step of each release is the rollout, which brings each active repo to an update PR that a person merges. The `repo-template-maintain` skill has the rules, the form of the tag message and the rollout.
- **Bump pinned versions deliberately.** Action SHAs, hook revs, the gitleaks/OSV-Scanner checksums and Semgrep live in the template files. Dependabot keeps them current in generated repos; update the template itself quarterly. Resolve an action's tag with `gh api repos/<owner>/<repo>/commits/<tag> --jq .sha`: for an annotated tag, the `git/refs/tags` lookup gives the tag object's SHA, which `uses:` can't run. `./scripts/check-action-pins.sh` (in CI) fails on a pin that isn't a commit, or whose `# vX.Y.Z` comment names another commit.
- **Test changes:** `./scripts/test-template.sh` generates every language combination and runs `skills/repo-new/scripts/verify-generated.sh` (actionlint, zizmor, pre-commit, Semgrep, osv-scanner and the real toolchains) on each, the same checker the skills use on real repos. CI runs it on every PR and weekly.
- **Central workflow pin:** CI and security jobs live in `ZeleMate/workflows`. Move the template's pin with `./scripts/bump-central-pin.sh vX.Y.Z`; `./scripts/check-central-pins.sh` fails if the calls don't all pin one SHA. Generated repos get minor and patch central releases from Dependabot, and majors from a template release.
- **Keep the skills in step.** A new question goes in `skills/repo-new/references/choosing-answers.md` as well as here; a new secret is one entry in `includes/secrets.jinja`, which SETUP.md, secrets.md, the bootstrap script and the generated repo's `.github/secret-requirements.json` (read by the audit) are rendered from, and `test-template.sh` fails if a workflow reads a secret that isn't listed there (ADR 0003); a new GitHub setting is one entry in `template/.github/settings-requirements.json.jinja`, which the bootstrap script applies and checks (`--check`, which the audit runs), plus its line in `docs/SETUP.md.jinja`; `scripts/test-github-settings.sh` tests both against recorded API responses (ADR 0005). Bump `.claude-plugin/plugin.json`'s version when skills change. A change to the plugin only gets no tag, so a skill must work with the newest tagged template.
