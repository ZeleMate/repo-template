# Contributing

Thanks for helping. A change here reaches every repo generated from the template. It has to render correctly for every answer, land cleanly through `copier update` in a repo that already exists, and come with tests.

By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately, as [SECURITY.md](SECURITY.md) says, not in an issue.

## Before you start

- **Questions about using the template:** open an issue with the Question form.
- **Bugs and small fixes:** open a PR, or an issue first if you're not sure it's a bug.
- **New Copier questions, languages, tools or workflows:** open an issue first. Each one is a default for every generated repo, and most come with an ADR in `docs/adr/`.
- The terms used in issues, docs and code are defined in [CONTEXT.md](CONTEXT.md). [REVIEW.md](REVIEW.md) is the rubric every PR is reviewed against.

## Set up

You need uv, pnpm, Node and jq. Cargo, go, golangci-lint, actionlint, zizmor and osv-scanner are optional. The tests skip what's missing and say so.

```bash
./scripts/dev-tool.sh pre-commit install
```

`scripts/dev-tool.sh` runs a tool at its version in `scripts/dev-tools.json`, with dependencies at least 7 days old.

## How the template is put together

- `copier.yml` holds the questions and computed values; `template/` holds the files. Delimiters are `[[ var ]]`, `[% block %]` and `[# comment #]`, so GitHub Actions' `${{ }}` needs no escaping. Only files ending in `.jinja` are rendered.
- `includes/languages.json` holds one profile per managed language ([ADR 0006](docs/adr/0006-one-language-profile-per-managed-language.md)); `includes/secrets.jinja` holds every secret a generated repo can need ([ADR 0003](docs/adr/0003-render-secret-requirements-into-generated-repos.md)); `template/.github/settings-requirements.json.jinja` holds every GitHub setting ([ADR 0005](docs/adr/0005-render-settings-requirements-and-check-them-in-the-repo.md)).
- `skills/` is the Claude Code plugin, with eval cases in `evals/<skill>/`.

The [`repo-template-maintain` skill](skills/repo-template-maintain/SKILL.md) has the full guide. Read it before a larger change, or let Claude Code follow it.

## Test

```bash
./scripts/test-template.sh            # JOBS=2 for a small machine: 4 answer sets run at once by default
```

It renders every answer set and runs `skills/repo-new/scripts/verify-generated.sh` on each: actionlint, zizmor, pre-commit, Semgrep, osv-scanner and the real toolchains, the same checker the skills use on real repos. CI runs it on every PR and weekly, with these:

```bash
./scripts/check-action-pins.sh            # every action pinned to a commit that matches its version comment
./scripts/check-central-pins.sh           # every central workflow call pins one SHA
./scripts/test-github-settings.sh         # bootstrap's apply, dry run and check, against recorded API responses
./scripts/test-template-update-check.sh   # the weekly update check, against a fake GitHub
python3 tests/eval-catch-up/test_catch_up.py
python3 tests/claude-review/test_claude_review.py
python3 tests/template/test_tools.py
```

A skill change should also pass its eval suite: `./scripts/run-evals.sh <skill>` ([evals/README.md](evals/README.md)). It runs Claude Code and costs tokens.

## Things that must move together

- **A new question** goes in `copier.yml`, the README's "Questions" table and `skills/repo-new/references/choosing-answers.md`, with a default that keeps today's behaviour for existing repos. At least one answer set in `test-template.sh` must exercise each branch it adds.
- **Free text from an answer** (a name, a description) is data. Write it into TOML and JSON with `[[ x | to_json(ensure_ascii=False) ]]`, into bash in single quotes, and give the question a `validator` for what can't be escaped. The "answers are data" section of `test-template.sh` tests both.
- **A new secret** is one entry in `includes/secrets.jinja`. SETUP.md, secrets.md, the bootstrap script and `.github/secret-requirements.json` are rendered from it, and `test-template.sh` fails if a workflow reads a secret that isn't listed.
- **A new GitHub setting** is one entry in `template/.github/settings-requirements.json.jinja`, plus its line in `template/docs/SETUP.md.jinja`. A new kind of entry needs a test in `tests/github-settings/`.
- **Pinned versions.** Action SHAs, hook revs and tool versions live in the template files. Resolve an action's tag with `gh api repos/<owner>/<repo>/commits/<tag> --jq .sha`. For an annotated tag, the `git/refs/tags` lookup gives the tag object's SHA, which `uses:` can't run. Dependabot keeps them current in generated repos; the template itself gets a pin refresh each quarter.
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
