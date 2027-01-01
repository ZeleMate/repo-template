# Contributing

Thanks for helping. A change here reaches every repo generated from the template. It has to render correctly for every answer, land cleanly through `copier update` in a repo that already exists, and come with tests.

By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately, as [SECURITY.md](SECURITY.md) says, not in an issue.

## Before you start

- **Questions about using the template:** open an issue with the Question form.
- **Bugs and small fixes:** open a PR, or an issue first if you're not sure it's a bug.
- **New Copier questions, languages, tools or workflows:** open an issue first. Each one is a default for every generated repo, and most come with an ADR in `docs/adr/`.
- The terms used in issues, docs and code are defined in [CONTEXT.md](CONTEXT.md). [REVIEW.md](REVIEW.md) is the rubric every PR is reviewed against.

## Set up

You need Git, Python 3.10+, uv, pnpm, Node and jq. Cargo, go, golangci-lint, actionlint, zizmor and osv-scanner are optional. The tests skip what's missing and say so.

```bash
./scripts/dev-tool.sh pre-commit install
```

The hooks lint and format this repo's Python with Ruff (`ruff.toml`).

Use `./scripts/dev-tool.sh` to run a tool from `scripts/dev-tools.json`. These pins cover Copier for test generation and recopy, pre-commit for this repo, and PyYAML for reading the template configuration. CI checks the Copier and PyYAML pins against the standalone skills. Each generated repo uses its own locked Copier for upgrades.

## How the template is put together

- `copier.yml` holds the questions and computed values; `template/` holds the files. Delimiters are `[[ var ]]`, `[% block %]` and `[# comment #]`, so GitHub Actions' `${{ }}` needs no escaping. Only files ending in `.jinja` are rendered.
- `includes/languages.json` holds one profile per managed language ([ADR 0006](docs/adr/0006-one-language-profile-per-managed-language.md)); `includes/secrets.jinja` holds every secret a generated repo can need ([ADR 0003](docs/adr/0003-render-secret-requirements-into-generated-repos.md)); `includes/actions.jinja` holds which third-party actions a repo calls and which of them never automerge; `template/.github/settings-requirements.json.jinja` holds every GitHub setting ([ADR 0005](docs/adr/0005-render-settings-requirements-and-check-them-in-the-repo.md)).
- `skills/` is the Claude Code plugin, with eval cases in `evals/<skill>/`.

The [`repo-template-maintain` skill](skills/repo-template-maintain/SKILL.md) has the full guide. Read it before a larger change, or let Claude Code follow it.

## Test

```bash
./scripts/test.sh                  # every quick test at once, offline: start here
./scripts/test-template.sh         # JOBS=2 for a small machine: 4 answer sets run at once by default
./scripts/test-compatibility.sh    # the current plugin against older generated repos
./scripts/check-action-pins.sh     # every action pin is a commit that matches its version comment (needs gh)
```

`test.sh` runs the Python and shell tests under `tests/`, the bootstrap and update-check suites, and shellcheck. Give it a word to run fewer: `./scripts/test.sh verify` for a verifier change, `./scripts/test.sh pins` for the action pins. A new `tests/<area>/test_<name>.py` or `.sh` needs no registration.

`test-template.sh` renders every answer set and runs `skills/repo-new/scripts/verify-generated.sh` on each: actionlint, zizmor, pre-commit, Semgrep, osv-scanner and the real toolchains, the same checker the skills use on real repos. CI runs all four on every PR and weekly.

The verifier tests exercise the same shell entry point as the skills, with temporary repos and local stand-ins for the central tools. The implementation in `skills/repo-new/scripts/verify_generated.py` validates the answers and language profiles before running their commands. Keep language-specific checks in `includes/languages.json`. Pre-commit uses a temporary Git index to include untracked files without changing what the user has staged. Hooks can still edit working files.

A skill change should also pass its eval suite: `./scripts/run-evals.sh <skill>` ([evals/README.md](evals/README.md)). It runs Claude Code and costs tokens.

### Compatibility policy

The current plugin must verify a generated Python repo from the newest reachable template release. The suite also exercises a baseline repo from the preceding release. Each uses the central workflow pin recorded in its caller workflow. To reuse a local central checkout when both pins match, set `RELEASE_CENTRAL_DIR` to a clone at that commit.

The upgrade tests keep edits to the local CI workflow, README and a repo-owned file. A separate migration starts at v0.5.0, before `repo_name` and `extra_ecosystems`, and checks that a custom package name survives while new questions get their defaults. These are representative checks. They do not promise every plugin feature works against every historical release.

Fetch tags and full history for compatibility tests. Forks without the relevant releases skip those checks. Copier includes uncommitted changes, but renders them from a temporary commit. Commit first, or use a disposable clone, for the check that an upgrade reaches `HEAD` exactly.

### Where to put a check

- Add an `answer_set` row in `scripts/test-template.sh` to exercise a new branch. That script runs Copier, the verifier and the probes that modify a generated repo. `tests/template/runner.sh` handles the arguments and parallel jobs. The coverage check reads the saved answers and requires every choice, both values of booleans, and both sides of conditional questions and file names. A nested condition needs both outcomes with its parent present. This measures individual branches, without requiring every combination or testing each inline Jinja expression.
- Put read-only assertions about generated files in `tests/template/check_rendered.py`. It runs once per answer set, before the probes, and checks free-text escaping via `--awkward`. Offline `copier.yml` validator, root-language and template-invariant tests live in `tests/template/test_copier_config.py`.
- A test that needs a rendered repo calls `gen` from `tests/template/generate.sh`.
- Put GitHub settings validation and comparison in `includes/github-settings.jq`. Copier embeds it in the standalone bootstrap script. Test API behavior against the recordings in `tests/github-settings/`.
- The eval workflow calls `scripts/eval-catch-up.py`. Its implementation lives in `scripts/skill_evals/`. Test scheduling, result interpretation and reporting with `tests/eval-catch-up/test_catch_up.py` without spending Claude usage or writing issues.

## Things that must move together

- **A new question** goes in `copier.yml`, the README's "Questions" table and `skills/repo-new/references/choosing-answers.md`, with a default that keeps today's behaviour for existing repos. At least one answer set in `test-template.sh` must exercise each branch it adds.
- **Free text from an answer** (a name, a description) is data. Write it into TOML and JSON with `[[ x | to_json(ensure_ascii=False) ]]`, into bash in single quotes, and give the question a `validator` for what can't be escaped. The "answers are data" section of `test-template.sh` checks escaping and runs a validator smoke check; every `validator` in `copier.yml` has offline cases in `VALIDATOR_CASES` in `tests/template/test_copier_config.py`.
- **A new secret** is one entry in `includes/secrets.jinja`. SETUP.md, secrets.md, the bootstrap script and `.github/secret-requirements.json` are rendered from it, and `test-template.sh` fails if a workflow reads a secret that isn't listed.
- **A new third-party action**, called here or by a central workflow, is one entry in `includes/actions.jinja`. The Dependabot groups, the automerge exclusions and the Actions allowlist are rendered from it, and `test-template.sh` fails if it doesn't match the `uses:` lines. An action that a composite action calls is not in those lines: look for it in that `action.yml` by hand.
- **A new GitHub setting** is one entry in `template/.github/settings-requirements.json.jinja`, plus its line in `template/docs/SETUP.md.jinja`. A new kind of entry needs a test in `tests/github-settings/`.
- **Pinned versions.** `skills/repo-template-maintain/scripts/action_pins.py` supplies the action inventory for listing, checking and updating pins. Write each external `uses:` on its own line with the full commit SHA and an exact version comment. Action SHAs, hook revs and tool versions live in the template files. Resolve an action's tag with `gh api repos/<owner>/<repo>/commits/<tag> --jq .sha`. For an annotated tag, the `git/refs/tags` lookup gives the tag object's SHA, which `uses:` can't run. Dependabot keeps them current in generated repos; the template itself gets a pin refresh each quarter.
- **Central workflows.** CI and security jobs live in [`ZeleMate/workflows`](https://github.com/ZeleMate/workflows). A change to them is made there and released there, then the template's pin moves with `./scripts/bump-central-pin.sh vX.Y.Z`.
- **Skills.** Bump `version` in `.claude-plugin/plugin.json` when a skill changes. A plugin change gets no template tag, so a skill must work with the newest tagged template.

## Pull requests

- The PR title is a [Conventional Commit](https://www.conventionalcommits.org/): `feat:` a new capability, `fix:` a bug in generated output, `docs:`, `ci:`, `chore:` pins and tooling. A change that needs action in generated repos beyond `copier update`, such as a new secret or a renamed question, is breaking: `feat!:`.
- PRs are squash-merged, and `test-template` must pass. The Claude review posts findings against [REVIEW.md](REVIEW.md).
- This repo is public. Don't put tokens, personal data or details of private repos in code, fixtures, logs or PR text.

## Releases

Each tag is a template release. `copier update` and the weekly check in every generated repo look for a newer tag. The maintainer decides when to release:

- Only when generated repos get something worth taking, and at most once every two weeks. An exploitable flaw in a generated file, or a bug that breaks generated repos, skips the wait.
- The tag message has a fixed form, because the weekly check copies it into an issue in each repo that is behind. The `repo-template-maintain` skill gives the form, and the rollout that brings each active repo to an update PR.
