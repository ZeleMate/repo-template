# Choosing the template answers

The questions themselves (names, types, choices, defaults, validators) live in `copier.yml` at the plugin root. Read it for the exact keys; this file says how to help someone pick, and what each answer turns on, so you can explain the consequence instead of just asking the question.

## Contents

- Identity
- Shape (languages, visibility, plan, licence, agentic, publishes)
- Third-party services (AI reviewers, quality platform)
- Toolchains
- Combinations worth warning about
- Example answers file

## Identity

| Key | Notes |
|---|---|
| `project_name` | Human name. Required. |
| `project_slug` | Package name; lowercase letters, digits, dashes. Defaults from the name. |
| `repo_name` | The GitHub repo name the bootstrap creates and the scripts and docs link to, exactly as on GitHub (`LegalQA_v2`). Defaults to the project name when that is a valid repo name, else to the slug. |
| `package_name` | Python import name (Python only). Defaults to the slug with underscores. |
| `description` | One line; goes in README, AGENTS.md, package metadata and the GitHub repo description. |
| `author_name`, `author_email` | Package metadata. For private repos the email is also the vulnerability-report address in SECURITY.md, so it should be one the maintainer reads. Take them from `git config user.name` / `user.email` and confirm. |
| `github_owner` | User or org that will own the repo. `gh api user --jq .login` gives the signed-in user. |

## Shape

**`languages`** (multiselect: `python`, `typescript`, `rust`, `go`). One language puts its files at the repo root; several put each in its own folder (`python/`, `typescript/`, `rust/`, `go/`) with one shared CI, pre-commit and docs set. Infer from what the user says they are building; ask only when it is unclear, and leave it empty when the user hasn't decided. Pick `go` for a binary-shaped app: an agent CLI, an MCP server or a service.

**Empty `languages` makes a baseline repo.** Pick none when the stack isn't decided yet, or when the repo keeps its own (Bun, Poetry, pip, conda, notebooks) and should not be moved onto the template's. It then gets security scanning, Dependabot, the merge gate, `ci-local.yml`, agent config, `SECURITY.md`, the GitHub setup script and, with an open licence, the licence files and `CODE_OF_CONDUCT.md`, and nothing else: no language folders, no `release.yml` or release-please config, no `CHANGELOG.md`, `README.md`, `CONTRIBUTING.md`, `docs/slo.md`, `docs/runbooks/` or `docs/dependencies.md`. The template doesn't release a baseline repo, so `publishes` isn't asked. On the command line pass `-d languages='[]'`. Adding a language later is an answer change: `copier update -d 'languages=[typescript]'`, which also writes its lockfile.

**`root_language`** (one of the chosen languages, or empty). The language whose files sit at the repo root; every other one gets a folder. The default is the only language, or empty when there are several. It's recorded, so adding a language never moves the ones the repo has, and an answer that would move one is refused. Set it when one language is the project and the others serve it (`-d root_language=typescript`): the root language keeps plain `v1.2.3` tags, and the others get `rust-v1.2.3` (Go: `go/v1.2.3`). Leave the default otherwise.

**`extra_ecosystems`** (multiselect, default empty: `pip`, `uv`, `npm`, `bun`, `cargo`, `gomod`, `docker`). Dependabot ecosystems at the repo root that the managed languages don't cover. For a baseline repo, list whatever its manifests use; a notebook-only repo with no manifest leaves it empty and gets Actions updates only. An ecosystem a managed language already covers at the root is skipped, so it can't be listed twice. OSV-Scanner needs no answer, because it finds lockfiles itself.

**`visibility`** (`public` / `private`). The biggest lever, because it decides which GitHub security features are free:

- public: CodeQL default setup, secret scanning with push protection, private vulnerability reporting, artifact attestations and npm provenance all switch on. CodeRabbit and SonarQube Cloud are free.
- private: those GitHub features need a paid org add-on, so Semgrep CE, OSV-Scanner and Gitleaks in CI cover the same ground.

**`github_plan`** (`free` / `pro`). Matters only for private repos: rulesets (the thing that makes `ci-ok` required on `main`) and environments only work on private repos with Pro. On private + free the bootstrap skips the ruleset and the threat model records the gap. Say this out loud when someone picks private + free, because "CI is required to pass" silently stops being true.

**`license`** (`MIT`, `Apache-2.0`, `Proprietary`). Defaults to MIT for public, Proprietary for private. An open licence also adds `LICENSES/`, `REUSE.toml` and a `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1, with reports through GitHub's own tools and `github_owner` named as the maintainer who enforces it), baseline repos included.

**`agentic`** (bool, default false). Yes if the app calls an LLM or runs agents. Adds the OWASP LLM / Agentic Top 10 sections to the threat model, `docs/agent-policy.md`, an Inspect AI `evals/` suite and the evals workflow (mock model on PRs, and a real model when someone starts a run, which needs a spend-capped API key). Say no for plain libraries and services, otherwise they carry an eval suite and a policy for a model they don't call.

**`quiet`** (bool, default false). For a repo nobody plans to change soon: routine updates come monthly without majors, CI's scheduled run is monthly, and the repo gets no template update issues. Security updates are unchanged. Leave it off for a new repo, because someone is about to work on it.

**`releases`** (bool, default false; not asked for a baseline repo). Yes if the template should release the repo: release-please opens a release PR from the commit titles, and merging it writes the changelog, tags, and attaches an SBOM. It needs `RELEASE_PLEASE_TOKEN`, a token the user creates by hand, and until that exists `release.yml` fails on every push to `main`. So say yes only when the user wants releases soon. Turning it on later is `copier update -d releases=true`, then the token and another run of the bootstrap. `publishes: true` turns it on by itself.

**`publishes`** (bool, default false; asked when `releases` is on). Yes only if packages go to PyPI / npm / crates.io, or, for Go, binaries go on the GitHub release (Go has no registry, so the tag is the release, and public modules install from it with `go install` either way). Adds OIDC trusted-publishing jobs, attestations, immutable releases and `docs/verify.md`.

## Third-party services

**`ai_reviewers`** (multiselect: `claude`, `coderabbit`). `claude` adds a workflow using the Claude Code GitHub Action on the user's Claude subscription (it needs a secret; the generated `docs/secrets.md` lists every secret the answers add). `coderabbit` adds `.coderabbit.yaml`; free on public repos, paid after a trial on private ones. Default: Claude only.

**`quality_platform`** (`none` / `sonarqube-cloud`). SonarQube Cloud adds maintainability metrics, not security. Free and complete for public repos; on private repos the free plan is capped at 50k LOC and main-branch only. Default: on for public, off for private. `sonar_organization` defaults to the lowercased owner.

## Toolchains

Only asked for the chosen languages. Defaults are sensible; change them only on request.

| Key | Default | Notes |
|---|---|---|
| `python_version` | 3.13 | Minimum supported |
| `python_max_version` | empty | Newest supported minor; caps `requires-python` and the CI matrix. Set it when a dependency doesn't support the newest Python yet |
| `python_type_checker` | pyright | or mypy; both strict |
| `node_version` | 26 | 24 or 26 (LTS majors) |
| `ts_linter` | oxlint | Type-aware, with nearly the same rules as the ESLint config. Pick eslint (+ typescript-eslint) for a repo that needs ESLint-only plugins |
| `rust_toolchain` | 1.99.0 | pinned in `rust-toolchain.toml` |
| `rust_msrv` | 1.97 | `rust-version` in Cargo.toml |
| `go_version` | 1.26 | Minimum Go, the `go` line in `go.mod`; CI tests every minor from it up to the newest the template knows |
| `go_module` | `github.com/<owner>/<repo>` (+ `/go` when Go has its own folder) | The module path. A vanity path works, but the template doesn't serve its `go-import` meta tag; the user hosts that |

## Combinations worth warning about

- private + free: no enforced `ci-ok`, no `release` environment. Suggest Pro or public if the user expects branch protection.
- private + `coderabbit`: paid after 14 days.
- private + `sonarqube-cloud`: limited free plan.
- `publishes` on a private repo: no attestations or npm provenance; trusted publishing still works.
- Go on a private repo: `go install` needs `GOPRIVATE` and git credentials, and releases get no attestations or proxy warm.
- `agentic` = true: someone has to fill in `docs/THREAT_MODEL.md` §5 and `docs/agent-policy.md` before the first agent feature ships.

## Example answers file

Pass this with `--data-file`. Lists are YAML lists. Leave out any key you want defaulted.

```yaml
project_name: Invoice Agent
project_slug: invoice-agent
description: Extracts line items from supplier invoices
author_name: Ada Lovelace
author_email: ada@example.com
github_owner: ada
languages: [python, typescript]
visibility: private
github_plan: pro
license: Proprietary
agentic: true
releases: false
ai_reviewers: [claude]
quality_platform: none
python_type_checker: pyright
ts_linter: oxlint
```
