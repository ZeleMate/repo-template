---
name: repo-github-setup
description: Create the GitHub repo for a repo-template project and apply its hardened settings (squash-only merges, read-only Actions token, SHA pinning required, Dependabot, secret scanning/CodeQL/private vulnerability reporting on public repos, the `main` ruleset requiring ci-ok, immutable releases and the release environment), then walk the user through the manual steps (secrets, Claude/CodeRabbit apps, SonarQube Cloud, trusted publishing, release-please token). Also audits an existing repo's live GitHub settings for drift from that baseline. Use whenever someone wants to push a newly generated repo to GitHub, run bootstrap-github.sh, "finish setup", set up branch protection/rulesets, configure repo secrets for CI, or check whether a repo's GitHub settings are still correct.
---

# GitHub setup and audit

This works on any repo that has a `.copier-answers.yml` from the repo template (created by `repo-new` or `repo-adopt`). The answers decide what is expected: visibility, plan, whether it publishes, which reviewers and services.

Two jobs live here. **Setup** changes things on GitHub, so it always runs a dry run first, waits for the user to confirm, and only then does the real run. **Audit** is read-only and can run any time.

## Setup

### 1. Preconditions

- The dry run needs no GitHub login. The script checks `gh auth status` only for the real run and `--check`. So a missing login doesn't stop you before step 2; run the dry run and show the plan first. The script also needs `jq`.
- Before the real run, `gh auth status` must show the account that is `github_owner` (or an admin of that org). If not, ask the user to run `gh auth login` in the same message as the dry-run plan; don't try to authenticate for them.
- Read `.copier-answers.yml` and `docs/SETUP.md` so you can tell the user what is about to happen in terms of *their* answers.
- Make sure the generated files are what the user wants committed. The script makes the initial commit from everything in the folder.

### 2. Dry run

```bash
./scripts/bootstrap-github.sh --dry-run
```

Show the user the plan in plain words: creates `<owner>/<slug>` as public/private and pushes; squash-only merges; read-only Actions token and required SHA pinning; Dependabot alerts and fixes; on public repos secret scanning, push protection, private vulnerability reporting and CodeQL; the `main` ruleset (PR + `ci-ok` required, no force-push) when public or Pro, and with it, when the repo has languages, the `release-tags` ruleset (release tags can't be moved or deleted); immutable releases and the `release` environment when publishing.

### 3. Real run, after a clear yes

Creating a repo and pushing code is visible to others and on a public repo it's immediately public. Check the login (step 1) and ask before running:

```bash
./scripts/bootstrap-github.sh
```

The script is idempotent and reports failures instead of stopping, because some endpoints depend on plan or visibility. Read its output and explain each `failed:` line. Known ones: private + Free repos skip the ruleset and environment by design. Auto-merge (`dependabot-automerge.yml`) requires the `main` ruleset with `ci-ok`; classic branch protection does not count.

### 4. Manual steps

The script ends by printing the manual checklist from `docs/SETUP.md`. Go through it with the user one item at a time, and for each give the exact link or command. Some notes that make these go smoothly:

- **Secrets are typed by the user, not by you.** No permission rule stops you from running `gh secret set` (ADR 0009 of the template), so this is on you: don't run it, and don't ask for the value, or the token ends up in the conversation and its transcript. Give the command and let the user run it in their terminal.
- **Which secrets, and how to create each:** the repo's `.github/secret-requirements.json` lists them, and `docs/SETUP.md` has the step for each one. Don't work them out from the answers yourself. A repo that won't release can turn that off with `copier update -d releases=false` (templates after v3.0.1), or run `gh workflow disable release.yml`, instead of creating `RELEASE_PLEASE_TOKEN`; the audit then doesn't ask for it.
- **SonarQube Cloud:** install its GitHub App and import the repo. Leave Automatic Analysis on; it needs no CI job or `SONAR_TOKEN`.
- **Trusted publishing**, on each registry the repo's `.github/language-profiles.json` names (`registry` per language; `null` means none, as for Go, whose binaries go on the GitHub release with the workflow's own token), with workflow `release.yml` and (if public or Pro) environment `release`: PyPI supports a "pending publisher" before the first release; npm and crates.io require the package to exist first (publish once with a short-lived token, register the trusted publisher — on npm allow `npm publish` and note its 2-day initial-use expiry — then lock the package to trusted publishing only and revoke the initial token).
- **Agentic apps:** `docs/THREAT_MODEL.md` §5 plus `docs/agent-policy.md` filled in before the first agent feature ships.
- **Malware alerts** are a UI-only toggle in Settings, under Advanced Security.
- `uvx --exclude-newer "7 days" pre-commit install` in the local clone.

### 5. Confirm

Run the audit below. Everything the API can see should be `ok`; whatever is left are the manual items the user hasn't done yet. Then suggest a first PR to see CI go green end to end.

## Audit

```bash
bash <this skill's base directory>/scripts/audit-github.sh <repo-dir> [owner/repo]
```

Read-only. It runs the repo's own `./scripts/bootstrap-github.sh --check`, which compares the live settings with the repo's `.github/settings-requirements.json` (merge settings, Actions permissions, SHA pinning, Dependabot, public-repo security features, the whole `main` and `release-tags` rulesets, release settings) and the secret names with `.github/secret-requirements.json`, and lists what the API can't show (apps, SonarQube, trusted publishers). Both files are rendered by the template for the repo's answers; don't work the expectations out from `.copier-answers.yml` yourself. Drift means bootstrap would change the setting if re-run. `?` means it couldn't read a setting, usually because of missing admin rights or a plan limit, and is not drift. Exit 2 means it can't audit the repo. A repo rendered before settings requirements existed needs `copier update` first (the `repo-template-update` skill).

For drift, the usual fix is re-running `./scripts/bootstrap-github.sh` (dry run first), since it is idempotent. Bootstrap can't set secrets: for each missing one, tell the user that they create it (the step is in `docs/SETUP.md`) and set it themselves, and give the command, `gh secret set <NAME>`. If a setting was changed on purpose, suggest recording that as an ADR in `docs/decisions/` rather than leaving it as silent drift.
