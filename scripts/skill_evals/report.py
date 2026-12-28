"""Format the summary and report completed cases to GitHub."""

import json
import subprocess
from datetime import datetime

from .artifacts import CEILING, OVERDUE, read_outcomes, read_reported, write_reported

ISSUE_AUTHOR = "github-actions[bot]"

STATES = {
    "unconfirmed": "Incomplete: the repeats didn't fit, so the missed checks are unconfirmed",
    "allowance": "Incomplete: the Claude allowance ran out",
    "ceiling": "Incomplete: the cost ceiling was reached",
    "broken": "Broken",
    "not started": "Not started",
}


def describe(seen):
    if seen.state != "complete":
        return STATES[seen.state]
    if seen.drop:
        return "**Drop**"
    return "A miss that didn't repeat" if seen.misses else "Passed"


def misses_text(seen):
    return (
        ", ".join(f"`{name}` ({n} of {len(seen.runs)})" for name, n in sorted(seen.misses.items())) or "none"
    )


def gh(*args, data=None):
    out = subprocess.run(
        ["gh", "api", *args, *(["--method", "POST", "--input", "-"] if data else [])],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        input=json.dumps(data) if data else None,
    ).stdout
    return json.loads(out)


def open_issues(repo, owner, call=gh):
    """{title: number} of the open issues that this workflow or the repository owner opened."""
    pages = call("--paginate", "--slurp", f"repos/{repo}/issues?state=open&per_page=100")
    return {
        i["title"]: i["number"]
        for page in pages
        for i in page
        if "pull_request" not in i and i["user"]["login"] in (ISSUE_AUTHOR, owner)
    }


def issue_text(item, seen, plan, base, run_url):
    shown = item["commits"][:20]
    commits = ", ".join(f"[`{sha[:7]}`]({base}/commit/{sha})" for sha in shown)
    if len(item["commits"]) > len(shown):
        commits += f" and {len(item['commits']) - len(shown)} more"
    lines = [f"- `{name}` failed in {n} of {len(seen.runs)} runs" for name, n in seen.drop.items()]
    lines += ["", f"- Workflow run: {run_url}", f"- Due because: {', '.join(item['reasons'])}"]
    if commits:
        lines.append(f"- Commits that made it due: {commits}")
    if item["record"]:
        lines.append(
            f"- Since the last complete run: {base}/compare/{item['record']}...{plan['run']['commit']}"
        )
    else:
        lines.append("- Since the last complete run: there is none on record")
    return "\n".join(lines)


def update_issue(item, seen, plan, env, issues=None, call=gh):
    """Open an issue for a drop, or comment on the open one. A run without a drop only comments."""
    repo, owner = env["GITHUB_REPOSITORY"], env["GITHUB_REPOSITORY_OWNER"]
    base = f"{env['GITHUB_SERVER_URL']}/{repo}"
    run_url = f"{base}/actions/runs/{env['GITHUB_RUN_ID']}"
    title = f"Skill eval drop: {item['case']}"
    if issues is None:
        issues = open_issues(repo, owner, call=call)
    number_ = issues.get(title)
    if seen.drop:
        body = issue_text(item, seen, plan, base, run_url)
        intro = f"The skill eval case `{item['case']}` got worse: with the plugin, the same check failed in at least two of three runs."
        if number_:
            call(f"repos/{repo}/issues/{number_}/comments", data={"body": f"It dropped again.\n\n{body}"})
        else:
            outro = "The judges' explanations are in the run's `skill-evals` artifact. Later catch-ups comment here. Close this issue when it's dealt with."
            created = call(
                f"repos/{repo}/issues",
                data={
                    "title": title,
                    "body": f"{intro}\n\n{body}\n\n{outro}",
                    "labels": ["needs-triage"],
                    "assignees": [owner],
                },
            )
            if isinstance(created, dict) and "number" in created:
                issues[title] = created["number"]
    elif number_:
        call(
            f"repos/{repo}/issues/{number_}/comments",
            data={
                "body": f"A later run completed without a drop. Missed checks: {misses_text(seen)}.\n\n- Workflow run: {run_url}"
            },
        )


def report_cases(plan, seen, earlier, env, reported_path, call=gh):
    """Report each complete case that isn't in `earlier`. Returns the cases for which a GitHub call failed."""
    to_report = [
        item for item in plan["due"] if seen[item["case"]].state == "complete" and item["case"] not in earlier
    ]
    if not to_report:
        return []
    try:
        issues = open_issues(env["GITHUB_REPOSITORY"], env["GITHUB_REPOSITORY_OWNER"], call=call)
    except (subprocess.SubprocessError, OSError, ValueError) as e:
        print(f"::error::open issues couldn't be listed: {type(e).__name__}", flush=True)
        return [item["case"] for item in to_report]

    reported, failed = [], []
    for item in to_report:
        case = item["case"]
        try:
            update_issue(item, seen[case], plan, env, issues=issues, call=call)
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            print(f"::error::{case} couldn't be reported: {type(e).__name__}", flush=True)
            failed.append(case)
            continue
        reported.append(case)
        write_reported(reported_path, reported)  # after each case, in case the job is stopped
    return failed


def summarise(plan, seen, evals_result, now):
    """(summary, whether the run is red)"""
    ran = [d for d in plan["due"] if seen[d["case"]].state != "not started"]
    still = [d for d in plan["due"] if seen[d["case"]].state != "complete"]
    lines, red = ["## Skill eval catch-up", ""], []

    if not plan["due"]:
        lines += ["Nothing was due.", ""]
    if ran:
        lines += ["| Case | Result | Score | Missed checks | Cost |", "|---|---|---|---|---|"]
        for d in ran:
            s = seen[d["case"]]
            score = f"{sum(r.score for r in s.runs) / len(s.runs):.2f}" if s.runs else "–"
            lines.append(
                f"| `{d['case']}` | {describe(s)} | {score} | {misses_text(s)} | ${s.cost:.2f}{f' (${s.assumed:.2f} assumed)' if s.assumed else ''} |"
            )
        lines.append("")
    if still:
        lines += ["Still due:", "", "| Case | Since | Why it's due | This run |", "|---|---|---|---|"]
        lines += [
            f"| `{d['case']}` | {d['since'][:10]} | {', '.join(d['reasons'])} | {STATES[seen[d['case']].state]} |"
            for d in still
        ]
        lines.append("")
    cost = sum(s.cost for s in seen.values())
    left = max(0.0, plan["left"] - (cost if plan["scheduled"] else 0))
    lines.append(
        f"This run cost ${cost:.2f}. ${left:.2f} of the ${CEILING:.2f} for scheduled runs over 7 days is left."
        + ("" if plan["scheduled"] else " A catch-up started by hand doesn't count towards it.")
    )

    red += [f"`{d['case']}` broke" for d in ran if seen[d["case"]].state == "broken"]
    if evals_result not in ("success", "skipped"):
        red.append("the `evals` job didn't succeed")
    red += [
        f"`{d['case']}` has been due for more than {OVERDUE.days} days"
        for d in still
        if now - datetime.fromisoformat(d["since"]) > OVERDUE
    ]
    if red:
        lines += ["", "**This run is red because:**", "", *(f"- {reason}" for reason in red)]

    return "\n".join(lines) + "\n", bool(red)


def write_summary(text, path=None):
    print(text)
    if path:
        with open(path, "a") as f:
            f.write(text)


def report_run(root, plan, results, evals_result, earlier, env, now, reported_path, call=gh):
    """Summarise the run, report complete cases to GitHub, and return True if green."""
    seen = read_outcomes(root, plan, results)
    summary, red = summarise(plan, seen, evals_result, now)
    summary_path = env.get("GITHUB_STEP_SUMMARY")
    write_summary(summary, summary_path)  # before the GitHub calls, so a failed one doesn't lose it
    failed = report_cases(plan, seen, read_reported(earlier), env, reported_path, call=call)
    if failed:
        write_summary(
            "\n**This run is red because a GitHub call failed.** These cases couldn't be reported, so they are still due:\n\n"
            + "".join(f"- `{case}`\n" for case in failed),
            summary_path,
        )
    return not (red or failed)
