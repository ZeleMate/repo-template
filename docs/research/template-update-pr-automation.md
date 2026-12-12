# What can open a template update PR without someone starting it

Question ([#138](https://github.com/ZeleMate/repo-template/issues/138), on map [#136](https://github.com/ZeleMate/repo-template/issues/136)): for each way to open a `copier update` PR unattended in a generated repo, what does it need and how does it fail? A person always merges, so merging is left out. Facts only: who should start updates is a later ticket.

**Short answer.** Three kinds of runner can do it, and each needs something the generated repos don't have today.

- **A GitHub Actions workflow** can run `copier update` and open the PR, but not with `GITHUB_TOKEN` alone. That token can't be given permission to change `.github/workflows/`, and the bootstrap forbids it to open PRs. It needs a fine-grained PAT or a GitHub App with Contents, Pull requests and Workflows, all write. PRs opened with either one trigger CI normally.
- **Renovate's Copier manager** can run for this alone next to Dependabot, but only self-hosted, with the same kind of credential. The free Mend-hosted app is ruled out, because it never passes `--trust` and this template fails without it. Renovate also doesn't support the `gh:` source that all nine generated repos record.
- **A scheduled Claude task** is the only option that can resolve conflicts and re-lock dependencies by itself. With the template's `.claude/settings.json`, all three forms stop at `git push`, because its `ask` rule needs a person in every permission mode. A cloud task or a Desktop task waits for an answer. Claude in GitHub Actions gets a denial. Seven of the nine repos keep that rule; DeepSeek-demo-implementation and forge-lab have removed it.

Two facts apply to every option. `copier update` **exits 0 when it leaves conflict markers**, so a script that only checks the exit code opens a PR with markers in it. And `--defaults` **answers a new question silently**, so only the `.copier-answers.yml` diff shows it.

Checked 2026-12-12 against template v2.1.1. Each claim is **documented** (linked), **checked** (run locally or read from the repos, see [Local checks](#local-checks)), **inferred** (follows from linked facts, marked as such) or **untested** (listed under [Only a live test can confirm](#only-a-live-test-can-confirm)).

## Comparison

| | 1. Workflow in the repo | 2a. Renovate, Mend-hosted free | 2b. Renovate, self-hosted | 3a. Claude cloud task | 3b. Claude Desktop task | 3c. Claude in GitHub Actions |
|---|---|---|---|---|---|---|
| **Works today?** | After adding a credential | **No** (no `--trust`, no `gh:`) | After adding a credential and changing `_src_path` | Not past `git push` where the `ask` rule is kept | Not past `git push` where the `ask` rule is kept | Not past `git push` where the `ask` rule is kept |
| **GitHub credential** | Fine-grained PAT or App token: Contents, Pull requests, Workflows write | Mend's app | PAT or App, with a longer permission list | The user's GitHub connection, held by Anthropic | The machine's own git and `gh` login | Claude App token, or your own PAT or App token |
| **Other credential** | none | none | none | Claude subscription | Claude subscription | `CLAUDE_CODE_OAUTH_TOKEN` or an API key |
| **Stored in** | Actions secret | Mend | Actions secret | claude.ai account | Local keychain or `gh` config | Actions secrets |
| **Can change `.github/workflows/`?** | PAT or App: yes, with Workflows. `GITHUB_TOKEN`: no | Yes | Yes, with Workflows | Yes with the App. `gh` token: needs the `workflow` scope | Only if the local login can | Sources disagree |
| **PR triggers CI?** | PAT or App: yes. `GITHUB_TOKEN`: waits for approval | Yes | Same as 1 | Yes (inferred) | Yes (inferred) | Yes, unless `github_token` is `GITHUB_TOKEN` |
| **Merge conflict** | Markers committed unless the script checks | n/a | Markers committed, PR comment, red `renovate/artifacts` | Claude resolves or asks | Same | Claude resolves, can't ask |
| **New question** | Default, silently | n/a | Default, silently | The skill asks, and nobody is there | Same, but the prompt waits on your machine | Nobody to ask |
| **`--trust` tasks** | Run | Never run, so the update fails | Run with `allowScripts` and `ignoreScripts: false` | Run | Run | Run |
| **Re-locks dependencies** | Only if scripted | n/a | Only with a `postUpgradeTasks` command | Yes, the skill says to | Yes | Yes |
| **Cost** | Actions minutes | Free | Actions minutes | Plan usage | Plan usage | Actions minutes, plus plan usage or API tokens |
| **Main silent stop** | 60 idle days (public repos) | n/a | 60 idle days, unparsed answers file | GitHub connection gone for 72 hours | App closed or machine asleep | 60 idle days, expired token |

Option 4, one central job for several repos, changes where 1, 2b, 3a or 3c runs. It is covered in [One central job or one per repo](#one-central-job-or-one-per-repo).

## Facts that apply to every option

**What the update touches.** Of the 15 release steps from v0.4.2 to v2.1.1, 9 changed a file in `template/.github/workflows/` (checked). A TypeScript repo going from v1.1.3 to v2.1.1 gets changes to five workflow files (checked). So a credential that can't write workflows fails on most real updates.

**`--trust`.** Copier refuses a template that uses tasks unless `--trust` is given ([`_check_unsafe`](https://github.com/copier-org/copier/blob/v9.19.1/copier/_main.py#L309-L328)). `copier.yml` has tasks, so an update without it exits 4 and changes nothing (checked). The check looks at whether tasks exist, not at their `when`. On an update only the `chmod` task runs, because the two lock tasks have `when: _copier_operation == 'copy'`.

**Conflicts.** With `--conflict inline`, Copier writes markers into the file and records it as unmerged in git's index ([source](https://github.com/copier-org/copier/blob/v9.19.1/copier/_main.py#L1600-L1707)). It still exits 0, and `git commit -am` then commits the markers without complaint (checked). Copier's docs recommend a `check-merge-conflict` hook for this ([Updating a project](https://copier.readthedocs.io/en/stable/updating/#preventing-commit-of-merge-conflicts)). The template's `.pre-commit-config.yaml` has that hook and the central `repo-lint` job runs it, so such a PR should go red in CI (inferred).

**New questions.** With `--defaults`, a new question takes its default. One without a default stops the update with `Question "…" is required` ([source](https://github.com/copier-org/copier/blob/v9.19.1/copier/_main.py#L663-L673)). Since v1.1.1 the only new questions are `go_version` and `go_module`, asked only in Go repos and both with defaults (checked).

**Lockfiles.** The update doesn't re-lock. In the v1.1.3 to v2.1.1 check the TypeScript repo's `pnpm-workspace.yaml` changed, and `pnpm install --frozen-lockfile` then failed (checked). A purely mechanical update opens a PR with red CI in that case unless the job also runs the `lock` commands from `.github/language-profiles.json`.

**Repo settings.** All nine generated repos have `can_approve_pull_request_reviews: false` and `sha_pinning_required: true`. Two of them also restrict Actions to a selected list (checked), so a new third-party action needs an allowlist entry there. Eight of the nine are public.

## 1. `copier update` in a workflow in the repo

This extends today's `template-update.yml`, which already runs the locked Copier weekly.

### Can `GITHUB_TOKEN` do it?

No, for two separate reasons.

- **It can't push workflow files.** A change under `.github/workflows` needs the "Workflows" permission ([Choosing permissions for a GitHub App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/choosing-permissions-for-a-github-app)), and that permission isn't among those a workflow can grant `GITHUB_TOKEN` ([Workflow syntax: `permissions`](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions)). An app token without it is refused with "refusing to allow a GitHub App to create or update workflow … without `workflows` permission" ([an example](https://github.com/actions/create-github-app-token/issues/301)). `GITHUB_TOKEN` is itself an app installation token ([GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token)), so it gets the same refusal (inferred).
- **It can't open the PR.** "Allow GitHub Actions to create and approve pull requests" decides whether `GITHUB_TOKEN` can create PRs, and it is off by default in personal accounts ([Managing Actions settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository#preventing-github-actions-from-creating-or-approving-pull-requests)). The bootstrap sets it off too, and `--check` would report turning it on as drift.

**CI on a `GITHUB_TOKEN` PR has changed.** Since [June 2026](https://blog.github.com/changelog/2026-06-11-bot-created-pull-requests-can-run-workflows-if-approved/), such a PR does create `pull_request` runs, in an approval-required state. Someone with write access starts them from the PR ([When `GITHUB_TOKEN` triggers workflow runs](https://docs.github.com/en/actions/concepts/security/github_token#when-github_token-triggers-workflow-runs)). Runs left waiting for more than 30 days expire as failed ([Approving workflow runs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/approve-runs-from-forks)). The template's `includes/secrets.jinja` still says PRs that token opens "wouldn't trigger CI anyway", which is out of date.

`GITHUB_TOKEN` would be enough only for a release that changes no workflow file, in a repo that turned the PR setting on.

### Which credential can

| | Fine-grained PAT | GitHub App installation token |
|---|---|---|
| **Permissions** | Contents, Pull requests and Workflows: write. Metadata: read ([PAT permissions](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)) | The same. [`create-github-app-token`](https://github.com/actions/create-github-app-token#permission-permission-name) can narrow the token per run |
| **Stored as** | One Actions secret per repo | A private-key secret and a client-ID variable per repo |
| **Lifetime** | 1 to 366 days, or no expiry. Removed after a year unused ([expiry](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/token-expiration-and-revocation)) | The token lasts 1 hour. The key [doesn't expire](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps) |
| **Rotation** | By hand: new token, then `gh secret set` in each repo | By hand. Up to 25 keys, so there is no gap |
| **Who opens the PR** | The token's owner | The app's bot user |
| **CI** | Runs without approval ([Triggering a workflow](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow)) | Same |

- The existing `RELEASE_PLEASE_TOKEN` is a fine-grained PAT with Contents and Pull requests write. It lacks Workflows, and only repos that release have it.
- The template's Claude review skips PRs from bot users. It would run on a PAT's PR and skip an App's.
- A private template repo also needs `TEMPLATE_READ_TOKEN`, as the weekly check does now. The template is public today.

### Failure and cost

- **Conflict:** the script has to look for unmerged files (`git diff --name-only --diff-filter=U`) and decide what to do. Options include a draft PR with markers, or no PR and an issue.
- **Cost:** standard runners are free in public repos. The free plan includes $12 of compute a month for private repos, and a Linux minute costs $0.006 ([Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)). A weekly three-minute run is about $0.08 a month (my estimate). The PR's CI costs more than the update itself.
- **Stops silently when:**
  - A public repo has had no activity for 60 days. GitHub then disables its scheduled workflows ([`schedule`](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)). The rule is documented for public repos only.
  - Someone disabled the workflow, or GitHub dropped the job under load (same page).
- **Stops loudly when** the PAT expires: the run fails, and GitHub notifies whoever last changed the `cron` line, if they have Actions notifications on ([Notifications](https://docs.github.com/en/actions/concepts/workflows-and-actions/notifications-for-workflow-runs)).

## 2. Renovate's Copier manager, for this alone

Links are to Renovate's source at [`dd4c4be`](https://github.com/renovatebot/renovate/tree/dd4c4bee7a139437296f13c4c79b3a58a6218067/lib/modules/manager/copier), the day's `main` (release 45.30.4).

**What it does.** It finds `.copier-answers.yml`, looks up the template's git tags, and runs `copier update --skip-answered --defaults [--trust] --answers-file … --vcs-ref <tag>` ([`artifacts.ts`](https://github.com/renovatebot/renovate/blob/dd4c4bee7a139437296f13c4c79b3a58a6218067/lib/modules/manager/copier/artifacts.ts)). It uses its own Copier, not the version locked in `.github/tools/uv.lock`.

**Running it next to Dependabot.** [`enabledManagers: ["copier"]`](https://docs.renovatebot.com/configuration-options/#enabledmanagers) turns every other manager off, so the two bots wouldn't overlap. This would be a second bot. ADR 0001 rejected a Renovate preset for dependency update policy, which is a different use.

**`gh:` sources aren't supported.** All nine repos record `_src_path: gh:ZeleMate/repo-template` (checked). Support for that prefix is an [open Renovate request](https://github.com/renovatebot/renovate/issues/39938) from December 2025. From the code, `gh:…` passes the URL check, turns into an `https` URL with no host, and the tag lookup fails (inferred). The answers file would need `https://github.com/ZeleMate/repo-template`. Copier [warns against](https://copier.readthedocs.io/en/stable/updating/#never-change-the-answers-file-manually) editing that file by hand, though this repo's own `template-source.md` already tells people to change `_src_path` in one case.

**`--trust` rules out the free hosted app.** Renovate adds `--trust` only when the admin sets `allowScripts` and the repo sets `ignoreScripts: false` ([Copier manager](https://docs.renovatebot.com/modules/manager/copier/)). "The Mend Renovate app does not allow scripts to run", and only paid Renovate Enterprise Cloud can turn them on ([`ignoreScripts`](https://docs.renovatebot.com/configuration-options/#ignorescripts)). Without `--trust` this template always fails. Renovate would then most likely open a PR that only adds its `#copier updated` trigger line to the answers file, with an "Artifact update problem" comment (inferred from [`update.ts`](https://github.com/renovatebot/renovate/blob/dd4c4bee7a139437296f13c4c79b3a58a6218067/lib/modules/manager/copier/update.ts) and the [branch worker](https://github.com/renovatebot/renovate/blob/dd4c4bee7a139437296f13c4c79b3a58a6218067/lib/workers/repository/update/branch/index.ts)).

**Self-hosted credential.** The usual way is [`renovatebot/github-action`](https://github.com/renovatebot/github-action) in a workflow. Storage and rotation are the same as in option 1, but the permission list is longer:

- **Fine-grained PAT:** Commit statuses, Contents, Issues, Pull requests and Workflows write, plus Dependabot alerts read. Organizations also need Members read ([GitHub platform](https://docs.renovatebot.com/modules/platform/github/#running-using-a-fine-grained-token)).
- **GitHub App:** the same, plus Checks and Merge queues write and Administration read (same page).
- **`GITHUB_TOKEN`** works only with the PR setting on, with manual approval of CI, and without workflow changes ([action README](https://github.com/renovatebot/github-action#token)). That is the same dead end as in option 1.

**Failure and cost.**

- **Conflict:** Renovate commits the files with their markers, comments on the PR with the conflicting files, and reports an artifact error (`artifacts.ts`, above). The `renovate/artifacts` check goes red. The `main` ruleset requires only `ci-ok`, so that check alone doesn't block a merge.
- **After a person fixes the branch:** once someone pushes a commit to it, Renovate stops updating it, unless asked to rebase ([Updating and rebasing](https://docs.renovatebot.com/updating-rebasing/#no-rebasing-if-you-have-made-edits)). Until then, a newer template release replaces the branch's commit.
- **New question:** the default, silently. Nothing in the PR points it out except the answers file diff.
- **Major releases:** Renovate opens separate PRs for minor and major updates by default (`separateMajorMinor`).
- **Re-locking:** only through [`postUpgradeTasks`](https://docs.renovatebot.com/configuration-options/#postupgradetasks), which the self-hosted admin has to allow.
- **Cost:** Actions minutes, as in option 1.
- **Stops silently when:**
  - Anything in option 1's list happens, if it runs on an Actions schedule.
  - The answers file doesn't parse. Renovate then skips it with only a debug log line ([`extract.ts`](https://github.com/renovatebot/renovate/blob/dd4c4bee7a139437296f13c4c79b3a58a6218067/lib/modules/manager/copier/extract.ts)).
  - Someone closes a PR unmerged. Renovate then ignores that version, and for a closed major PR it ignores the whole major ([Pull requests](https://docs.renovatebot.com/key-concepts/pull-requests/)).

## 3. A scheduled Claude task running `repo-template-update`

### What all three forms share

**The push stops them where the rule is kept.** Every template version the repos are on renders `"ask": ["Bash(git push *)", …]` into `.claude/settings.json` (checked at v1.1.1, v1.1.3, v1.3.1 and v2.1.0). No permission mode auto-approves a tool call that matches an `ask` rule, not even `bypassPermissions` ([Actions no mode auto-approves](https://code.claude.com/docs/en/permission-modes#actions-no-mode-auto-approves)). An allow rule doesn't override it either ([Permissions](https://code.claude.com/docs/en/permissions#manage-permissions)). So an unattended run needs a change to that rule, or a push that happens outside Claude's shell.

Two repos have changed it (checked 2026-12-12 on their default branches). DeepSeek-demo-implementation allows `git push` and denies force pushes. forge-lab has no `ask` or `allow` rule for it and denies force pushes, so the permission mode decides. The other seven keep the template's rule, including miniharness and bubble-trouble.

**The skill expects a person.** It tells Claude to ask about each new question and about contradictory changes, and to push "with the user's go-ahead". A stored prompt would have to settle those in advance. For cloud tasks the docs add that the stored prompt "can't act as approval or consent for actions during the run" ([Scheduled tasks](https://code.claude.com/docs/en/routines#create-from-the-web)).

**The skill isn't in the generated repos.** It ships in this repo's plugin, and each form gets plugins in its own way (below).

**Model cost.** This repo's evals put one small update run at about $0.15 at list price ([skill eval cost](skill-eval-cost-and-noise.md)). A real update of several releases with conflicts and checks will cost more, and nobody has measured it. Map #136 plans the miniharness update as that measurement.

### 3a. Cloud scheduled task (routine)

- **Status:** a research preview whose "behavior, limits, and API surface may change" ([Scheduled tasks](https://code.claude.com/docs/en/routines)). It can also start on a GitHub `release` event or an API call, not only on a schedule. The release event would have to come from the template repo.
- **Credential:** the user's GitHub connection, stored by Anthropic and kept out of the session's VM. There are two ways to connect ([GitHub authentication options](https://code.claude.com/docs/en/claude-code-on-the-web#github-authentication-options)):
  - **The Claude GitHub App.** It must be installed to reach private repos. Its permission set is fixed and wide, and includes Workflows write ([App permissions](https://code.claude.com/docs/en/github-actions#github-app-permissions)).
  - **`/web-setup`.** This sends the local `gh` token to Anthropic, so a session can reach every repo the token can. Without the `workflow` scope, GitHub can reject pushes that change workflow files ([Web quickstart](https://code.claude.com/docs/en/web-quickstart)).
- **Rotation:** nothing in the repos. Reconnect GitHub on claude.ai when the connection expires.
- **CI:** commits and PRs carry the user's GitHub identity (Scheduled tasks, above). They aren't made with `GITHUB_TOKEN`, so CI should run normally (inferred).
- **Skill:** add the plugin to the claude.ai account ([Install a plugin](https://code.claude.com/docs/en/plugins/install#install-a-plugin)). Marketplaces declared in a repo's settings aren't added in cloud sessions ([What carries over](https://code.claude.com/docs/en/cloud-environments#what-carries-over-from-your-setup)).
- **Tools:** `uv`, Python, pnpm and Node 22 and 24 are preinstalled (the template's default is Node 26), and the default network allowlist covers github.com and PyPI ([Cloud environments](https://code.claude.com/docs/en/cloud-environments#installed-tools)). `gh pr create` fails, because the proxy blocks GraphQL. The PR has to go through the built-in GitHub tools or `gh api` ([GitHub proxy](https://code.claude.com/docs/en/cloud-environments#github-proxy)).
- **Permission prompt:** runs use auto mode, and a call that matches an `ask` rule waits for an answer in the run's session ([Permission prompts during a run](https://code.claude.com/docs/en/routines#permission-prompts-during-a-run)). A task with **several** repos attached reads no permission rules or hooks from any of them ([Settings in cloud sessions](https://code.claude.com/docs/en/settings#settings-in-cloud-sessions)). That removes the prompt, but also every `deny` rule and the guard hook.
- **Cost:** plan usage, shared with everything else on the account, with no separate charge for the VM.
- **Stops silently when:**
  - The GitHub connection is missing. Runs are skipped, and after 72 hours the task turns itself off ([Repositories and branch permissions](https://code.claude.com/docs/en/routines#repositories-and-branch-permissions)).
  - The plan's usage limit is reached (runs are rejected until it resets) or the subscription is paused ([Usage and limits](https://code.claude.com/docs/en/routines#usage-and-limits)).
  - A run waits on a prompt nobody sees.
  - A run ends without doing the work. "Succeeded" means only that the session ended without an error ([View runs](https://code.claude.com/docs/en/routines#view-and-interact-with-runs)).

### 3b. Desktop scheduled task

All from [Desktop scheduled tasks](https://code.claude.com/docs/en/desktop-scheduled-tasks) unless linked otherwise.

- **Credential:** whatever git and `gh` login the machine has. Nothing new is stored, and it has the user's full reach.
- **CI:** the PR is the user's own, so CI runs normally (inferred).
- **Skill:** runs are local sessions, so the user's installed plugin should load (inferred).
- **Folder:** each task works in one local folder. By default it uses that folder as it is, including uncommitted changes, and Copier refuses a dirty tree. The task's **Worktree** option avoids that.
- **Permission prompt:** the run stalls until someone answers in its session. "Always allow" doesn't help with an `ask` rule ([Permissions](https://code.claude.com/docs/en/permissions#manage-permissions)).
- **Cost:** plan usage.
- **Stops silently when** the app is closed or the machine is asleep. On waking, Desktop starts one catch-up run for the last seven days and drops anything older. Skipped runs show in the task's history. The task exists on one machine only.

### 3c. Claude Code in GitHub Actions

- **Claude credential:** `CLAUDE_CODE_OAUTH_TOKEN` (from a subscription, valid for [one year](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token)) or an API key, as an Actions secret. Repos with the Claude review already have the OAuth token. An API key can be replaced by workload identity federation, which stores no secret ([GitHub Actions](https://code.claude.com/docs/en/github-actions#set-up-for-an-organization)).
- **GitHub credential:** by default the action gets a Claude GitHub App token, which needs the app installed and `id-token: write`. Or pass your own PAT or App token as `github_token`. The template's review workflow passes `GITHUB_TOKEN` and needs no app.
- **Workflow files:** the sources disagree. The app's permission table lists Workflows write ([docs](https://code.claude.com/docs/en/github-actions#github-app-permissions)), and the action's security page lists it as not yet used ([security.md](https://github.com/anthropics/claude-code-action/blob/6c2372b6b0c497d390968f618bb5ca3ae83420f3/docs/security.md)). The action's FAQ says the app "doesn't have workflow write access" ([faq.md](https://github.com/anthropics/claude-code-action/blob/6c2372b6b0c497d390968f618bb5ca3ae83420f3/docs/faq.md)). Your own token with Workflows write avoids the question.
- **CI:** runs on the app's commits, but not normally on `GITHUB_TOKEN`'s ([troubleshooting](https://code.claude.com/docs/en/github-actions)).
- **Skill:** the `plugin_marketplaces` and `plugins` inputs install it ([Run a skill](https://code.claude.com/docs/en/github-actions#run-a-skill)).
- **Permission prompt:** in a non-interactive run, a call that needs approval is denied ([Headless](https://code.claude.com/docs/en/headless#auto-approve-tools)). The action loads the repo's settings by default ([source](https://github.com/anthropics/claude-code-action/blob/6c2372b6b0c497d390968f618bb5ca3ae83420f3/base-action/src/parse-sdk-options.ts)), so Claude's own `git push` is refused (inferred). An ordinary workflow step after Claude could push and open the PR instead.
- **Cost:** Actions minutes plus plan usage or API tokens.
- **Stops silently when** the schedule does, as in option 1. An expired Claude token fails the run.

## One central job or one per repo

| | One per repo | One central job |
|---|---|---|
| **Where the workflow lives** | Copied into every repo, so fixing it needs a template update | One file |
| **Credential** | Each repo holds one that reaches only itself | One that can write contents and workflows in every target repo |
| **Rotation** | Once per repo | Once |
| **PAT reach** | One repo | Any selected repos of **one** owner ([fine-grained PATs](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)) |
| **App reach** | One repo | `owner` and `repositories` inputs. One installation per owner ([README](https://github.com/actions/create-github-app-token#create-a-token-for-multiple-repositories-in-the-current-owners-installation)) |
| **Adding a repo** | Comes with the template | Add it to a list, or use Renovate's `autodiscover` |
| **60 idle days** | Counted in each public repo, so quiet repos stop first | Counted in the central repo only |
| **One failure** | Affects one repo | An expired credential stops every repo |
| **Logs** | In the repo | In the central repo |

- **`GITHUB_TOKEN` can't be used centrally.** Its permissions "are limited to the repository that contains your workflow" ([GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token)).
- **A public central repo exposes private targets.** Actions history and logs in a public repo are visible to everyone ([Repository visibility](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)). The template repo and `ZeleMate/workflows` are both public, so a job there that updates a private repo would show its name and Copier output. A private central repo avoids this and isn't subject to the documented 60-day rule, but it uses the included compute.
- **A central reusable workflow isn't a central job.** If each repo calls it, the schedule and the credential still live in each repo (inferred).
- **Renovate** does this natively with its `repositories` list ([GitHub platform](https://docs.renovatebot.com/modules/platform/github/#running-as-a-github-app)).
- **Claude cloud tasks** can attach several repos to one task, with the loss of repo settings described in 3a. One task per repo keeps them, and all tasks share one GitHub connection, so that is central for credentials either way.
- **Choosing which repos stay current** is a list in a central job. With one job per repo it needs a template question or a per-repo switch.

## Ruled out by facts

- **`GITHUB_TOKEN` as the only credential** for a workflow, for Renovate in Actions, or for a central job.
- **The free Mend-hosted Renovate app.**
- **Any Renovate setup while the answers files say `gh:`.**
- **Any Claude form running unattended to a pushed branch while `git push` is an `ask` rule** that the session reads.

## Local checks

Run on 2026-12-12 with Copier 9.19.1 (`uvx copier@9.19.1`) on a throwaway TypeScript repo, generated from this template at v1.1.3 and updated to v2.1.1. Nothing was pushed.

| Check | Result |
|---|---|
| Update without `--trust` | Exit 4, "Template uses potentially unsafe feature: tasks", no files changed |
| Update with `--trust --defaults` | Exit 0. Five workflow files changed |
| `pnpm install --frozen-lockfile` after that update | Fails: `overrides` in `pnpm-workspace.yaml` no longer matches the lockfile |
| Update after a local edit to a line the template also changed | Exit 0. The file is `UU` in `git status`, with conflict markers in it |
| `git commit -am` after that | Succeeds and commits the markers |

Release contents were read with `git diff` between tags. Repo facts (`_src_path`, Actions settings, visibility) were read with `gh api` from the nine repos on map #136.

## Only a live test can confirm

- Whether a fine-grained PAT or App token with Contents, Pull requests and Workflows write is enough to push the branch and open the PR.
- That a `GITHUB_TOKEN` push that changes a workflow file is refused. It follows from the docs, which don't say it outright.
- Whether approving the runs on a `GITHUB_TOKEN` PR also satisfies the required `ci-ok` check, and how approval looks on a private free-plan repo.
- What counts as "repository activity" for the 60-day rule. The docs don't define it, so it's unclear whether Dependabot PRs or the weekly issue reset the clock.
- Renovate end to end on this template: the behaviour on `gh:`, and whether an `https://` `_src_path` with `allowScripts` gives a clean PR.
- Whether a cloud session can `git clone` the public template when that repo isn't attached to it. The proxy docs limit API calls and archive downloads to attached repos and don't mention plain clones. If it can't, the template has to be attached too, which makes the session a several-repo one.
- Whether the Claude GitHub App can push workflow files, both from a cloud task and through `claude-code-action`.
- What an unattended `repo-template-update` run costs on a real update, and how good its conflict resolutions are.
