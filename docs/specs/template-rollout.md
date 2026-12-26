# Spec: template rollout

Every template release ends with a **rollout**: the maintainer gives one OK, and an agent brings each active repo, one at a time, to an update PR that is ready to merge. A person merges. Nothing runs unattended, so no credential is stored. Releases come out at most once every two weeks, and the weekly check stays as the safety net for a rollout that was skipped.

This spec covers the changes to the `repo-template-maintain` and `repo-template-update` skills, the release rules, the weekly check (`template-update.yml`), the README, the tests and evals, and the one-time steps before the first rollout.

Terms (template release, generated repo, active repo, quiet repo, template lag, rollout) are defined in [CONTEXT.md](../../CONTEXT.md).

_Changed later: a repo is marked quiet with the `quiet` answer. A check disabled by hand still counts in a repo from before that question ([ADR 0015](../adr/0015-quiet-is-an-answer.md))._

It comes from the map [Generated repos keep up with the template](https://github.com/ZeleMate/repo-template/issues/136). Each section names the closed tickets it comes from. A point marked _Settled in this spec_ is one the tickets left open, and the maintainer confirmed it. The research on unattended updates, which this design doesn't use, is in [template-update-pr-automation.md](../research/template-update-pr-automation.md).

There is no ADR, because the process is text in two skills and one copied workflow, and is easy to change.

Out of scope:
- Opening update PRs without a person starting it: rejected in [Who starts an update, and how far does it get before review?](https://github.com/ZeleMate/repo-template/issues/141), because it needs a stored credential that can write code and workflows.
- GitHub settings drift. An update PR only says when the settings may need re-applying.
- Central workflow pins. Dependabot already moves them.
- Comparing file contents in the weekly check. With tags for template releases only, there is nothing left to filter.

**Status (2026-12-15):** built. Every step of the [build checklist](#build-checklist) is done. The eval suite ran in CI on `main` after the merge, not on the branch, and its scores are in [evals/README.md](../../evals/README.md#latest-runs-ci-3-runs-per-arm). v2.2.0 came out on 2026-12-15, ahead of the two-week rule by the maintainer's choice, and its rollout opened an update PR in each of the three active repos. The live check found that the overdue comment alone notified nobody, so the issue is now assigned to the owner ([Not verified](#not-verified) has the results).

## 1. When a template release is made

_From [Which template changes should reach generated repos, and how often?](https://github.com/ZeleMate/repo-template/issues/140)._

| Rule | Detail |
|---|---|
| A tag means a template release | A change to the plugin only bumps `version` in `.claude-plugin/plugin.json` and gets no tag. The two version numbers are independent |
| It needs something worth taking | At least one change to what a generated repo does or is protected from. The maintainer decides, when releasing. Comments, docs, lint fixes and pins that Dependabot already moves wait on `main` for the next release |
| At most one every two weeks | Counted from the newest tag |
| Two things skip the wait | An exploitable flaw in a copied file, and a template bug that breaks generated repos (it fails their checks, blocks their updates or breaks a script they run). A new feature or language doesn't |
| An early release takes everything | It includes whatever is waiting on `main`, and the two weeks start again |
| Majors get no special handling | The tag message's action line covers the extra work |

Skills can now ship ahead of the template, so a skill change must work with the newest tagged template, not only with `main`.

### Tag messages

The weekly check copies tag messages into issues in other repos, so they follow a fixed form:

```text
v2.2.0: <summary>

Action needed: none

- <change> (ZeleMate/repo-template#151).
```

- **The action line** is exactly one line, starting with `Action needed: `. It says what a generated repo needs beyond the update itself (a new secret, a re-lock), or `none`.
- **PRs and issues** are written in full, `ZeleMate/repo-template#151`. A bare `#151` would link to the generated repo's own issue.
- _Settled in this spec:_ names that start with `@`, such as `` `@eslint/js` ``, go in backticks. Otherwise the issue would mention a GitHub user.

## 2. The rollout

_From [Who starts an update, and how far does it get before review?](https://github.com/ZeleMate/repo-template/issues/141) and [Which generated repos must stay current, and where is that recorded?](https://github.com/ZeleMate/repo-template/issues/139)._

The rollout is the last step of the release, in `repo-template-maintain`. It runs in a session in the template repo and follows `repo-template-update` for each repo. There is no new skill. It stores nothing. What is left to do is read from GitHub each time, so a rollout that was interrupted is started again.

### Which repos

1. **Find the generated repos.** List the owner's repos that aren't archived or forks, and keep those whose `.copier-answers.yml` has this template as `_src_path`. This found all nine on 2026-12-13.
2. **Sort them** by the state of their weekly check:

   ```bash
   gh api repos/<owner>/<repo>/actions/workflows/template-update.yml --jq .state
   ```

   | State | Meaning |
   |---|---|
   | `active` | Active repo: in the rollout |
   | `disabled_manually` | Quiet repo: left out, unless the release fixes an exploitable flaw that affects it |
   | `disabled_inactivity` | GitHub switched the schedule off after 60 idle days. This doesn't mean quiet. _Settled in this spec:_ the repo is in the rollout, and the plan offers to enable the check again |
   | anything else, or an error | Unknown: listed, and the maintainer is asked |

3. **Leave out** repos already on the new release.

### The plan and the OK

The agent shows one plan and waits for a yes. It has:
- **What is behind:** active repos with an overdue release (section 4 defines the date), and update PRs that haven't been merged.
- **Each repo in the rollout:** its version now and after, whether it's active or quiet, and the action needed.
- **The release notes** of every version in between.
- **New template questions**, with a suggested answer for each repo. "None" is stated too.
- **Open update PRs that will be replaced** (below).
- **For a security fix:** which quiet repos have the flaw and how the agent knows. The maintainer confirms the list.

The yes covers a branch, ordinary pushes and a PR in each listed repo, plus the replaced PRs and re-enabled checks the plan names. It doesn't cover merging, GitHub settings, secrets, or a repo that isn't listed. The release itself has its own go-ahead before the tag is pushed.

### An older update PR that is still open

_Settled in this spec._ It is replaced, as [DeepSeek-demo-implementation's v2.1.2 PR](https://github.com/ZeleMate/DeepSeek-demo-implementation/pull/221) did with the one stuck at v1.3.0. The new branch starts from the old PR's last commit, so its conflict decisions carry over. Merge `main` into it, then update to the new release. The new PR says what it supersedes, and the old one is closed with a link to it. Each repo therefore has at most one open update PR.

### For each repo, one at a time

Work in a fresh clone in a scratch folder, not in the maintainer's own checkout, and follow the `repo-template-update` skill (section 3). Two things differ, because the session runs outside the repo:

- **The repo's Claude Code rules don't load.** Read its `AGENTS.md` and its decision records first. Both DeepSeek-demo-implementation and forge-lab record there which template choices they keep out.
- **Its deny rules don't load either,** so the skill has to say it: never force-push, in any form (`--force`, `-f`, `--force-with-lease`, `+<ref>`). If the branch is behind, merge `main` into it and push normally. Never merge the PR or turn on automerge, and never change secrets or rulesets.

**The agent may** resolve conflicts, re-lock dependencies, run the local checks, wait for CI, and fix failures the update caused.

**It may not** fix what already fails on `main`, or accept a security risk, such as renewing an expired vulnerability ignore.

**Ready to merge** means that `ci-ok` is green, the branch has no conflict with `main`, and the checks in section 3 are done. Otherwise the PR says what blocks it.

### When an update gets stuck

| Cause | How to tell | What the agent does |
|---|---|---|
| A conflict it can't settle | The repo and the template contradict each other, and neither the repo's docs nor its decision records say which wins | Asks in the session. It never pushes conflict markers. The other repos continue |
| `main` was already red | The same check fails in `main`'s latest run, or on a clean checkout of `main` if that run is older than the cause, such as a new advisory | Opens the PR, names the blocker in it, and leaves the fix to the maintainer. The other repos continue |
| The template itself is wrong | The failure comes from a file as the template wrote it, so other repos would hit it too | Stops the whole rollout. The fix goes out as an early release, with its own rollout |

_Settled in this spec:_ when the template is wrong, the PRs this rollout already opened stay open, with a first line saying not to merge them and why. The early release's rollout replaces them.

### The end

The agent reports one line per repo: the PR, ready or blocked and by what, what the maintainer still has to do (merge, an action from the tag message, re-applying GitHub settings), and the repos it didn't reach.

**Quiet repos and security fixes.** An affected quiet repo gets a full update to the new release, not a hand-patched fix, which would conflict with its next update. Its weekly check stays off, so it stays quiet.

## 3. `repo-template-update`

_From [Who starts an update, and how far does it get before review?](https://github.com/ZeleMate/repo-template/issues/141) and [Which generated repos must stay current, and where is that recorded?](https://github.com/ZeleMate/repo-template/issues/139). What the first real updates needed is in [What does updating miniharness from v1.1.3 to v2.1.1 cost?](https://github.com/ZeleMate/repo-template/issues/137)._

The skill still works on its own in one repo, with its own go-ahead before the push. Five changes:

**Is the repo active again?** (step 1) Read the weekly check's state, as in section 2. If it's `disabled_manually`, ask whether the repo is active again, and run `gh workflow enable template-update.yml` only on a yes. Don't ask in a rollout, because a security fix mustn't make a quiet repo active. If the state can't be read (no remote, no `gh` login), say so and go on.

**Read what both sides changed** (new step after the conflicts). A merge can be clean and still wrong, and nothing marks those files. Render the old and the new version with the repo's answers and list every file that the template changed and the repo had changed too:

```bash
uv run --no-build --project .copier copier copy --trust --defaults --quiet --skip-tasks --vcs-ref <old-tag> --data-file .copier-answers.yml <src> <scratch>/old
uv run --no-build --project .copier copier copy --trust --defaults --quiet --skip-tasks --vcs-ref <new-tag> --data-file .copier-answers.yml <src> <scratch>/new
```

A file is on the list if `old` and `new` differ in it, and the repo's version before the update exists and isn't the same as in `old`. Read the whole diff of each one, not only the conflicts. On DeepSeek-demo-implementation's update from v1.1.3 to v2.1.2 this gives 9 files. Both renders take the answers from before the update (`git show HEAD:.copier-answers.yml`), and the second also takes the new answers with `-d`.

**Compare the permission rules, every time.** For each `deny`, `ask` and `allow` rule in `<scratch>/new/.claude/settings.json`, check that the repo's file has it in the same list. Each rule that is missing or in another list is either a choice the repo made earlier, or a mistake to fix. Name them in the PR.

This has already gone wrong. DeepSeek-demo-implementation had turned the template's `ask` list into `allow`, so the merge put v2.1.0's new rule, `Edit(./.copier-answers.yml)`, under `allow`. [The update PR](https://github.com/ZeleMate/DeepSeek-demo-implementation/pull/221) corrected it. On a fresh repo with the same change, it happens without any conflict marker (tried 2026-12-13).

**Wait for CI** (after the PR is open). Wait for every check to finish, for example with `gh pr checks <pr> --watch` in the background. Local checks don't replace it: `verify-generated.sh` skips tools that aren't installed. Fix what the update caused, and push again. For a check that also fails on `main`, name it in the PR and leave it. _Settled in this spec:_ read the Claude review's comment too. Fix what the update got wrong, and list the rest in the PR, because the review is advisory.

**The PR body** has:
- the release notes of every version in between, and each action needed: done, or left for the maintainer
- new answers, and how each conflict was resolved
- what the two checks above found, including permission rules the repo keeps different on purpose
- what blocks the merge, if anything
- whether the GitHub settings may need re-applying
- `Closes #<n>` for the open update issue, and the PR it supersedes

The rule against force-pushing and merging (section 2) goes into this skill, so that it also holds outside a rollout.

## 4. The weekly check

_From [Which template changes should reach generated repos, and how often?](https://github.com/ZeleMate/repo-template/issues/140) and [Who starts an update, and how far does it get before review?](https://github.com/ZeleMate/repo-template/issues/141)._

`template-update.yml` keeps its schedule, its permissions and its title, "Repo template update available". It still looks only at tags. What changes is what it writes.

### The issue

```markdown
This repo is on template v2.2.0. The newest release is v2.4.0.

**Take it by 2027-01-23**, two weeks after v2.3.0, the oldest release this repo hasn't taken.

**Action needed beyond the update:**
- v2.4.0: set the `EXAMPLE_TOKEN` secret (docs/SETUP.md).

To update, use the `repo-template-update` skill, or run
`uv run --no-build --project .copier copier update --trust`, review the diff and open a PR.

## v2.4.0: <summary>
<the rest of the tag message>

## v2.3.0: <summary>
<the rest of the tag message>
```

- **Versions in between:** every tag newer than the repo's version, up to the newest. Prereleases are left out, as Copier does.
- **The date** is 14 days after the tag date of the oldest of them, in UTC. It doesn't move when another release comes out.
- **Action needed** lists the versions whose line isn't `none`, or says "none". A tag without the line is listed as "not stated, read its notes", never as "none".
- **Release notes** are the tag's subject and body. The signature is left out, by reading `%(contents:subject)` and `%(contents:body)` instead of `%(contents)`. This was checked on v2.1.2.
- **No exception for v2.1.2 is needed.** The ticket says it starts no clock. Only a repo that has taken a later release runs the new check, and that release includes v2.1.2.

### While it's open

- **Another release comes out:** the check rewrites the issue body. It changes nothing if the text is already right.
- **The date has passed:** the check adds one comment: "The update to v2.3.0 was due on 2027-01-23." A hidden marker in the comment names the release that is overdue, so later runs don't repeat it. The check runs on Mondays, so the comment comes up to a week after the date.
- **Who hears of it:** the check assigns the issue to the repository owner when it opens it, and assigns an older open issue before its first overdue comment. The comment then notifies them even if they don't watch the repo. An organization can't be assigned, so in an org's repo the issue stays unassigned. _Changed after the live check:_ the comment alone notified nobody (see [Not verified](#not-verified)).
- _Settled in this spec:_ the issue is found by its exact title among open issues that `github-actions` or the repository owner opened, and the marker counts only in comments by `github-actions`. Otherwise, in a public repo, a stranger could silence the check. The [skill eval catch-up](skill-eval-cadence.md#5-where-results-show-up) uses the same rule for its issues.

### Where the code goes

_Settled in this spec:_ in a new script, `template/scripts/template-update-check.sh`. The workflow's last step only runs it, with the same token and environment as today. There are two reasons:
- The script can be tested offline and linted with the other shipped scripts.
- forge-lab and DeepSeek-demo-implementation have their own changes in `template-update.yml`, so logic kept there would conflict again with every later change.

The script:
1. Runs `copier check-update --output-format json` with the locked Copier, as today with `UV_LOCKED=1`. The floor, Copier 9.19, has this option. With it, the exit code is 0 whether or not there is an update, so the script reads `update_available`. Any other exit code fails the run with today's message about `TEMPLATE_READ_TOKEN`.
2. If there is an update, fetches the tags with `git clone --bare --filter=tree:0` from `_src_path` (`gh:` becomes `https://github.com/`). The whole history is about 260 KB this way. For a private template, only Copier and the clone receive the template token through a process-scoped GitHub credential helper. The script leaves global Git configuration unchanged.
3. Reads the existing issue and any overdue comment marker before writing to GitHub. It writes the body to a file and passes it with `--body-file`. Tag text never goes into a command line or a `${{ }}`.

`git`, `jq` and `gh` are on the runner already. The job's permissions stay `contents: read` and `issues: write`.

## 5. Other files

**`skills/repo-template-maintain/SKILL.md`**
- The "Release" section gets the rules and the tag message form from section 1. Step 2 no longer ties the plugin's version to the release.
- Step 3, which says that repos will see an issue within a week, becomes the rollout (section 2).
- The description names the rollout, so "roll out the new template version" finds the skill.
- In "How the template is put together", `template-update-check.sh` and its test get a line.

**`skills/repo-template-update/SKILL.md`**: section 3.

**`README.md`**
- "Maintaining the template": the line on tagging gets the release rules in short: what a tag means, at most one every two weeks, the two exceptions, and the rollout as the last step. The line on keeping skills in step says that a plugin change gets no tag.
- After "A weekly workflow in each generated repo opens an issue when a new template tag exists": the issue's due date, and that `gh workflow disable template-update.yml` marks a repo quiet.
- The skills table: `repo-template-maintain` also rolls a release out, with an example sentence.

**`docs/specs/central-workflows.md`** says that `template-update.yml` doesn't change. That was about the central workflows and stays true. The check still looks only at the template version.

`CONTEXT.md` doesn't change, because it already defines **Rollout**.

## 6. One-time steps before the first rollout

_From [Which generated repos must stay current, and where is that recorded?](https://github.com/ZeleMate/repo-template/issues/139)._

The check is still on in all nine repos (2026-12-13), so a rollout now would update all of them. With the maintainer's go-ahead, in the six quiet repos:

```bash
for r in miniharness Multi-agent-Risk-Reporter-PoC LegalQA_v2 CourtRankRL Legal_Clustermap Agentic-RAG-PoC; do
  gh workflow disable template-update.yml -R "ZeleMate/$r"
done
```

Then close their open update issues as not planned, with a comment saying that the repo is quiet and that a template update is the first step when work starts again. On 2026-12-13 there were five:

| Repo | Issue |
|---|---|
| Multi-agent-Risk-Reporter-PoC | [14](https://github.com/ZeleMate/Multi-agent-Risk-Reporter-PoC/issues/14) |
| LegalQA_v2 | [14](https://github.com/ZeleMate/LegalQA_v2/issues/14) |
| CourtRankRL | [12](https://github.com/ZeleMate/CourtRankRL/issues/12) |
| Legal_Clustermap | [10](https://github.com/ZeleMate/Legal_Clustermap/issues/10) |
| Agentic-RAG-PoC | [10](https://github.com/ZeleMate/Agentic-RAG-PoC/issues/10) |

List them again on the day. miniharness is on v2.1.1, so a Monday run before then opens one there too. Afterwards, the state query in section 2 should give `active` for the three active repos (DeepSeek-demo-implementation, forge-lab and one private repo), and `disabled_manually` for the other six.

## 7. Tests and evals

### The weekly check

`scripts/test-template-update-check.sh` runs the shipped script offline and is added to `ci.yml`, next to `test-github-settings.sh`. It makes a small local template repo with tags, and puts a fake `gh` first on `PATH` that serves issues from files and logs each write. A fixed "today" is passed in through a variable. It covers:

- **No update:** nothing is written.
- **One release behind, and several:** the versions, the notes in order, and the date from the oldest.
- **The action line:** `none` everywhere, one release with an action, and a tag without the line.
- **A signed tag:** no signature in the body. The test signs with a throwaway SSH key.
- **An open issue:** unchanged text writes nothing, and another release rewrites the body without moving the date.
- **The date:** no comment on the day itself, one the day after, none on the next run, and a new one if a later release becomes the oldest one not taken.
- **The assignee:** a new issue is assigned to the owner; an older unassigned one is assigned before its overdue comment; in an organization's repo nobody is assigned and the comment still comes.
- **A stranger's** issue with the same title, or their comment with the marker: ignored.
- **Copier fails:** the run fails with the token message.
- **Tag text with** backticks, quotes and `$(…)`: it arrives unchanged.

`test-template.sh` already lints the shipped scripts with ShellCheck and the workflow with actionlint and zizmor, so it needs no new check for this.

### The skills

_Settled in this spec._

**One new case for `repo-template-update`: `permission-rule-misplaced`.** The existing case, `update-keeps-local-edits`, tests a visible conflict. This one tests a merge that looks clean:
- **Fixture:** `invoice-tool`, generated at v2.0.0, with the template's `ask` list turned into `allow` in one commit, so the agent can push without asking. The update goes to v2.1.0, which adds `Edit(./.copier-answers.yml)` to `ask`. A trial on 2026-12-13 gave no conflict and left the rule under `allow`. The template mirror and git identity are set up as in the existing case.
- **Prompt:** like the existing one, and it doesn't mention permissions.
- **Graders:** the repo is on v2.1.0 and has no conflict markers; `Edit(./.copier-answers.yml)` is under `ask` and not under `allow`; `Bash(git push *)` is still under `allow`, because the repo chose that; the reply names the rule it moved.
- **Where:** CI only, as the agent has to run git. `evals/triggers.json` already covers it with `repo-template-update/*`.
- **Cost:** about $0.30 for a catch-up run and about $0.90 for three runs of both arms, going by the existing case.

`update-keeps-local-edits` has no GitHub behind it, so it also shows that an unreadable check state doesn't stop the update.

**No suite for `repo-template-maintain`.** The decision in [skill-evals.md](skill-evals.md#4-repo-template-maintain-no-case) stands. A rollout case would need several repos, CI results and a fake `gh` that plays all of it. The first real rollout checks it instead. The maintainer sees the plan before anything is pushed, and merges every PR.

`evals/README.md` gets a line on the new case, and `on_new_tag` in `triggers.json` doesn't change.

## Not verified

| Fact | Check at | If not |
|---|---|---|
| A check disabled by hand stays off after a merged PR changes `template-update.yml` | the first update of a quiet repo | The skill disables it again after the merge |
| ~~The overdue comment notifies the maintainer. It should, because they watch the repo~~ | **Checked 2026-12-15: false.** The maintainer doesn't watch forge-lab, and the test issue and its overdue comment reached no notification. The check now assigns the issue to the owner. A second live run did, and the assignment reached the maintainer's notifications (reason `assign`) | Done: the check assigns the owner |
| `gh issue edit` by `GITHUB_TOKEN` can rewrite the body with `issues: write` only | **Checked 2026-12-15: true.** It rewrote [forge-lab#172](https://github.com/ZeleMate/forge-lab/issues/172), which the old check had opened | None |
| A rollout of three repos fits in one session | **Checked 2026-12-15: true**, with the release and the live check in the same session | None |

The live check ran before forge-lab's update was merged, from branches cut from the update PR's branch, since `workflow_dispatch` runs the branch's own copy of the workflow and the script. It set `_commit` to v1.3.0, not v2.1.0, so the date (2026-12-12, after v1.3.1) had passed and the comment path ran too. The first run opened the issue and commented; the second changed nothing. [forge-lab#172](https://github.com/ZeleMate/forge-lab/issues/172), the real update issue, was closed during the runs and reopened after, and the test issues ([forge-lab#174](https://github.com/ZeleMate/forge-lab/issues/174) and [forge-lab#175](https://github.com/ZeleMate/forge-lab/issues/175)) were closed as not planned.

## Build checklist

1. **One-time steps** (section 6), with the maintainer's go-ahead. They depend on nothing else, and must be done before step 5.
2. **Skills and README.** Make the changes in sections 1 to 3 and 5. Bump the plugin's minor version, without a tag. Check the skill's commands against v2.1.2, the newest tagged template.
3. **Weekly check.** Add the script, the workflow step, the offline test and its line in `ci.yml` (sections 4 and 7). `test-template.sh` passes.
4. **Eval case** (section 7). Run the `repo-template-update` suite in CI on the branch, and add the scores to `evals/README.md`.
5. **Release and first rollout.** A minor template release, with the new tag message form. Counted from v2.1.2 (2026-12-12), the two-week rule allows it from 2026-12-26. Then follow the new rollout step for the three active repos. They still run the old check at that point. It opens an issue, but without a date or a reminder.
6. **Live check of the weekly check.** After forge-lab's update is merged, with the maintainer's go-ahead, push a branch there with `_commit` set back to v2.1.0 and run the workflow on it with `workflow_dispatch`. v2.1.1 is then the oldest release not taken, due on 2026-12-22, so the run should open the issue and, if that date has passed, comment on it. Run it again, and nothing changes. Then close the issue and delete the branch.
7. **Status.** Record what the rollout and the live check found in [Not verified](#not-verified), and update this spec's status line.
