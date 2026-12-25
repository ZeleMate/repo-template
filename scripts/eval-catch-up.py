#!/usr/bin/env python3
"""The skill evals' catch-up: works out which eval cases are due on main, runs them, reports.

    eval-catch-up.py plan    which cases are due, and what is left of the weekly ceiling (JSON on stdout)
    eval-catch-up.py run     run the plan's cases with scripts/run-evals.sh. Spends Claude usage
    eval-catch-up.py report  write the summary, open or comment on issues, exit 1 for a red run

`run` and `report` read the plan from stdin. Each job of .github/workflows/skill-evals.yml runs one
subcommand. The rules are in docs/specs/skill-eval-cadence.md, the trigger table in
evals/triggers.json, and the offline tests in tests/eval-catch-up/. Standard library only.

Result files come from a job in which an agent ran, so they are untrusted: `report` copies only
numbers from them, and case and check names that exist in this checkout.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ".github/workflows/skill-evals.yml"
CEILING = 5.00  # USD of list-price estimate per WINDOW, scheduled runs only
WINDOW = timedelta(days=7)
RESERVE = 0.35  # per run: the dearest with-plugin run so far cost $0.29
OVERDUE = timedelta(days=7)
RUNS = {"first": 1, "repeats": 2}  # runs per call, by the directory the call writes to
ALLOWANCE = re.compile(r"hit your (weekly|session) limit")  # free text, not a code
# A `file` check on a file the agent didn't write. That is a failed check, not a broken run.
MISSING_FILE = re.compile(r'grader focus file "([^"]+)": path "\1" does not exist$')
NOT_A_SUITE = {"sandbox-probe"}
REPORTED = Path("reported.json")  # `report` writes it in the working directory: the cases it reported
ISSUE_AUTHOR = "github-actions[bot]"


# --- The checkout: cases, checks, triggers, git history ---

def all_cases(root):
    return sorted(f"{p.parent.parent.name}/{p.parent.name}" for p in (root / "evals").glob("*/*/prompt.md")
                  if p.parent.parent.name not in NOT_A_SUITE)


def checks_of(root, case):
    return {p.stem for p in (root / "evals" / case / "graders").glob("*.md")}


def expand(patterns, cases):
    """`<suite>/*` is every case of the suite. A pattern that matches no case is an error."""
    found = set()
    for pattern in patterns:
        hits = {c for c in cases if c == pattern or (pattern.endswith("/*") and c.startswith(pattern[:-1]))}
        if not hits:
            raise SystemExit(f"evals/triggers.json: no case matches {pattern}")
        found |= hits
    return found


def load_triggers(root):
    cases = all_cases(root)
    table = json.loads((root / "evals" / "triggers.json").read_text())
    return {
        "paths": [(row["paths"], expand(row["cases"], cases)) for row in table["paths"]],
        "on_new_tag": expand(table["on_new_tag"], cases),
        "on_claude_version": expand(table["on_claude_version"], cases),
    }


def cases_for(path, triggers):
    """The cases a changed file makes due, over every row it matches."""
    return {case for patterns, cases in triggers["paths"] for case in cases
            if any(path == p or (p.endswith("/**") and path.startswith(p[:-2])) for p in patterns)}


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", *args],
                          check=True, capture_output=True, text=True).stdout


def history(root):
    """Every commit of HEAD, newest first: {sha: (date, changed paths)}."""
    commits = {}
    for block in git(root, "log", "--no-renames", "--name-only", "--format=%x01%H %cI").split("\x01")[1:]:
        head, *paths = block.splitlines()
        sha, date = head.split(" ")
        commits[sha] = (datetime.fromisoformat(date), [p for p in paths if p])
    return commits


def release_tags(root):
    """Release tags, newest version first: [(tag, date)]."""
    out = git(root, "for-each-ref", "--sort=-v:refname", "--format=%(refname:short) %(creatordate:iso-strict)",
              "refs/tags/v*")
    rows = [line.split(" ") for line in out.splitlines()]
    return [(tag, datetime.fromisoformat(date)) for tag, date in rows if re.fullmatch(r"v\d+\.\d+\.\d+", tag)]


def pinned_version(root, sha):
    found = re.search(r'CLAUDE_CODE_VERSION:\s*"?([\w.-]+)', git(root, "show", f"{sha}:{WORKFLOW}"))
    return found and found[1]


# --- Result files ---

@dataclass
class Run:
    score: float
    cost: float
    failed: list  # names of the checks that failed
    checks: list  # names of all checks with a verdict
    problems: list  # a run error, or a check that couldn't be made, such as a failed judge call
    skipped_judges: bool


@dataclass
class Part:
    """One case's with-plugin runs in one result file."""
    runs: list
    hit_ceiling: bool
    version: str


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"not a cost or score: {value!r}")
    return float(value)


def parse_run(raw):
    graders = raw["graders"]
    threw = [text for g in graders if (text := str(g.get("explanation", ""))).startswith("grader threw:")
             and not MISSING_FILE.search(text)]
    return Run(score=number(raw["score"]), cost=number(raw["costUsd"]),
               failed=[str(g["name"]) for g in graders if g["passed"] is not True],
               checks=[str(g["name"]) for g in graders],
               problems=([str(raw["error"])] if raw["error"] else []) + threw,
               skipped_judges=bool(raw.get("skippedPaidGraders")))


def read_result(path):
    """(cost, {case: Part}) of an aggregate-result.json. ValueError if it isn't one."""
    try:
        raw = json.loads(path.read_text())
        parts = {}
        for case in raw["cases"]:
            parts[case["dir"].removeprefix("evals/")] = Part(
                runs=[parse_run(r) for r in case["arms"].get("with", [])],
                hit_ceiling=raw.get("partialReason") == "cost_ceiling", version=str(raw["claudeVersion"]))
        return number(raw["costUsd"]), parts
    except (OSError, ArithmeticError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"{path}: {type(e).__name__}: {e}") from e


def classify(part, asked_for, checks=None):
    """"complete", "allowance", "ceiling" or "broken". `checks`: the names the checkout knows, if they must match."""
    if any(not ALLOWANCE.search(p) for r in part.runs for p in r.problems):
        return "broken"
    if any(r.problems for r in part.runs):
        return "allowance"
    if any(r.skipped_judges for r in part.runs):
        return "ceiling"
    if not part.runs or len(part.runs) < asked_for:
        return "ceiling" if part.hit_ceiling else "broken"
    if any(not r.checks or (checks is not None and not set(r.checks) <= checks) for r in part.runs):
        return "broken"
    return "complete"


@dataclass
class Outcome:
    """What a catch-up's result files say about one case."""
    state: str  # complete, unconfirmed, allowance, ceiling, broken or not started
    runs: list
    cost: float = 0.0
    version: str = ""
    assumed: float = 0.0  # the part of the cost that is the reserve of a call that left no readable result

    @property
    def misses(self):
        return Counter(name for r in self.runs for name in set(r.failed))

    @property
    def drop(self):
        """The checks that failed in at least two of the three runs."""
        return {name: n for name, n in sorted(self.misses.items()) if n >= 2} if self.state == "complete" else {}

    @property
    def saw_allowance(self):
        return any(ALLOWANCE.search(p) for r in self.runs for p in r.problems)


def read_started(results):
    """{case: [the parts that were called]}, as `run` noted them."""
    try:
        raw = json.loads((results / "started.json").read_text())
        return {case: [name for name in RUNS if name in parts] for case, parts in raw.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def outcome(results, case, checks=None, started=()):
    """`started`: the parts that were called. One that left no readable result is broken."""
    seen = Outcome("not started", [])
    for name, asked_for in RUNS.items():
        path = results / case / name / "aggregate-result.json"
        if not path.exists() and name not in started:
            return seen
        try:
            cost, parts = read_result(path)
        except ValueError:
            cost, parts = RESERVE * RUNS[name], {}  # it may have spent money before it broke
            seen.assumed = cost
        seen.cost += cost
        if case not in parts:
            seen.state = "broken"
            return seen
        part = parts[case]
        seen.version = part.version
        seen.runs += [r for r in part.runs if checks is None or set(r.checks) <= checks]
        seen.state = classify(part, asked_for, checks)
        if seen.state != "complete" or not seen.misses:
            return seen
        if name == "first":
            seen.state = "unconfirmed"  # until the repeats are in
    return seen


# --- plan ---

@dataclass
class Record:
    """A case's latest complete run on main."""
    commit: str
    tag: str
    version: str


def past_runs(past):
    """The workflow's finished runs on main, newest first, from the list the workflow saved."""
    runs = [r for r in json.loads((past / "runs.json").read_text()) if r["branch"] == "main"]
    return sorted(runs, key=lambda r: datetime.fromisoformat(r["started"]), reverse=True)


def read_reported(folder):
    """The cases in the reported.json files that a run's report job saved, one per attempt."""
    return {case for path in folder.rglob(REPORTED.name) for case in json.loads(path.read_text())}


def read_records(root, past, commits):
    runs = []
    for run in past_runs(past):
        try:
            info = json.loads((past / str(run["id"]) / "run.json").read_text())
            commit, tag = str(info["commit"]), info["tag"] and str(info["tag"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if commit in commits:
            runs.append((run["id"], info, commit, tag))
    # Newest commit first, because an old run can be started again. On the same commit, the later run.
    age = {sha: i for i, sha in enumerate(commits)}
    runs.sort(key=lambda r: age[r[2]])

    records = {}
    for run_id, info, commit, tag in runs:
        results, reported = past / str(run_id), read_reported(past / "reported" / str(run_id))
        for case in all_cases(root):
            if case in records:
                continue
            caught_up = outcome(results, case)
            if caught_up.state == "complete":
                if case in reported:  # otherwise a drop could go unseen, so the case stays due
                    records[case] = Record(commit, tag, caught_up.version)
            elif caught_up.state == "not started":  # a suite run by hand: one file for all the suite's cases
                try:
                    part = read_result(results / case.split("/")[0] / "aggregate-result.json")[1][case]
                    if classify(part, info["runs"]) == "complete":
                        records[case] = Record(commit, tag, part.version)
                except (ValueError, KeyError, TypeError):
                    pass
    return records


def spent(past, now):
    """What the scheduled runs of the last 7 days cost, incomplete ones and repeats included."""
    total = 0.0
    for run in past_runs(past):
        if run["event"] != "schedule" or now - datetime.fromisoformat(run["started"]) > WINDOW:
            continue
        results = past / str(run["id"])
        calls = {f"{case}/{name}" for case, names in read_started(results).items() for name in names}
        for path in results.rglob("aggregate-result.json"):
            calls.discard(path.parent.relative_to(results).as_posix())
            try:
                total += read_result(path)[0]
            except ValueError:
                total += RESERVE * RUNS.get(path.parent.name, 1)  # as in outcome()
        total += sum(RESERVE * RUNS[call.rsplit("/", 1)[1]] for call in calls)  # those that left no file
    return total


def due_case(root, case, record, triggers, commits, tags, version):
    """The plan's entry for a case, or None if it isn't due."""
    touching = [sha for sha, (_, paths) in commits.items() if any(case in cases_for(p, triggers) for p in paths)]
    if record is None:
        newest = touching[0]
        return {"case": case, "since": commits[newest][0].isoformat(), "reasons": ["no complete run on record"],
                "commits": [newest], "record": None}

    since = git(root, "rev-list", f"{record.commit}..HEAD").split()
    reasons, dates = [], []
    by = [sha for sha in touching if sha in set(since)]
    if by:
        reasons.append("changed files")
        dates += [commits[sha][0] for sha in by]
    if case in triggers["on_new_tag"] and tags and tags[0][0] != record.tag:
        reasons.append(f"new release {tags[0][0]}")
        newer = [date for tag, date in tags if version_key(tag) > version_key(record.tag)]
        dates.append(min(newer, default=tags[0][1]))
    if case in triggers["on_claude_version"] and version != record.version:
        reasons.append(f"Claude Code {version}")
        changed = [sha for sha in since if WORKFLOW in commits[sha][1] and pinned_version(root, sha) != record.version]
        if changed:
            by.append(changed[-1])
        dates.append(commits[changed[-1] if changed else record.commit][0])
    if not reasons:
        return None
    return {"case": case, "since": min(dates).isoformat(), "reasons": reasons,
            "commits": list(dict.fromkeys(by)), "record": record.commit}


def version_key(tag):
    return tuple(int(n) for n in re.findall(r"\d+", tag or ""))


def current_run(root):
    tags = release_tags(root)
    return {"commit": git(root, "rev-parse", "HEAD").strip(), "tag": tags[0][0] if tags else None}


def make_plan(root, past, version, scheduled, now):
    triggers, commits, tags = load_triggers(root), history(root), release_tags(root)
    records = read_records(root, past, commits)
    due = [due_case(root, case, records.get(case), triggers, commits, tags, version) for case in all_cases(root)]
    due = sorted((d for d in due if d), key=lambda d: (datetime.fromisoformat(d["since"]), d["case"]))
    return {"run": current_run(root), "scheduled": scheduled, "due": due,
            "left": round(max(0.0, CEILING - spent(past, now)), 6)}


# --- run ---

def run_evals(root, out, case, name, limit):
    """One `claude plugin eval` call. Its exit code isn't used: the result file says what happened."""
    suite, short = case.split("/")
    target = out / case / name
    subprocess.run([str(root / "scripts" / "run-evals.sh"), suite, "--case", short, "--runs", str(RUNS[name]),
                    "--ablation", "none", "--threshold", "0", "--no-publish", "--max-cost-usd", f"{limit:.4f}",
                    "--output-dir", str(target), "--report", str(target / "report.html")], check=False)


def run_plan(root, plan, out, max_cost, call=run_evals):
    """Run the plan's cases, longest due first. Returns False if a run broke."""
    left, ok, started = plan["left"], True, {}
    out = out.resolve()

    def start(case, name):
        nonlocal left
        if plan["scheduled"] and left < RESERVE * RUNS[name]:
            print(f"{case}: {name} deferred, ${left:.2f} of the weekly ceiling is left", flush=True)
            return None
        # Noted before the call, so report can tell a call that left no result from one never made.
        started.setdefault(case, []).append(name)
        (out / "started.json").write_text(json.dumps(started))
        before = outcome(out, case).cost
        print(f"::group::{case} ({name})", flush=True)
        call(root, out, case, name, left if plan["scheduled"] else max_cost)
        print("::endgroup::", flush=True)
        seen = outcome(out, case, checks_of(root, case), started[case])
        left = round(left - (seen.cost - before), 6)
        print(f"{case}: {seen.state}, ${seen.cost:.2f}", flush=True)
        return seen

    out.mkdir(parents=True, exist_ok=True)
    for case in (d["case"] for d in plan["due"]):
        seen = start(case, "first")
        if seen and seen.state == "unconfirmed":
            seen = start(case, "repeats") or seen
        if seen and seen.state == "broken":
            ok = False
        if seen and seen.saw_allowance:
            print("The Claude allowance ran out: stopping, because every later run would fail the same way.")
            break
    return ok


# --- report ---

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
    return ", ".join(f"`{name}` ({n} of {len(seen.runs)})" for name, n in sorted(seen.misses.items())) or "none"


def gh(*args, data=None):
    out = subprocess.run(["gh", "api", *args, *(["--method", "POST", "--input", "-"] if data else [])], check=True, text=True,
                         stdout=subprocess.PIPE, input=json.dumps(data) if data else None).stdout
    return json.loads(out)


def open_issues(repo, owner):
    """{title: number} of the open issues that this workflow or the repository owner opened."""
    pages = gh("--paginate", "--slurp", f"repos/{repo}/issues?state=open&per_page=100")
    return {i["title"]: i["number"] for page in pages for i in page
            if "pull_request" not in i and i["user"]["login"] in (ISSUE_AUTHOR, owner)}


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
        lines.append(f"- Since the last complete run: {base}/compare/{item['record']}...{plan['run']['commit']}")
    else:
        lines.append("- Since the last complete run: there is none on record")
    return "\n".join(lines)


def update_issue(item, seen, plan, env):
    """Open an issue for a drop, or comment on the open one. A run without a drop only comments."""
    repo, owner = env["GITHUB_REPOSITORY"], env["GITHUB_REPOSITORY_OWNER"]
    base = f"{env['GITHUB_SERVER_URL']}/{repo}"
    run_url = f"{base}/actions/runs/{env['GITHUB_RUN_ID']}"
    title = f"Skill eval drop: {item['case']}"
    number_ = open_issues(repo, owner).get(title)
    if seen.drop:
        body = issue_text(item, seen, plan, base, run_url)
        intro = f"The skill eval case `{item['case']}` got worse: with the plugin, the same check failed in at least two of three runs."
        if number_:
            gh(f"repos/{repo}/issues/{number_}/comments", data={"body": f"It dropped again.\n\n{body}"})
        else:
            outro = "The judges' explanations are in the run's `skill-evals` artifact. Later catch-ups comment here. Close this issue when it's dealt with."
            gh(f"repos/{repo}/issues", data={"title": title, "body": f"{intro}\n\n{body}\n\n{outro}",
                                             "labels": ["needs-triage"], "assignees": [owner]})
    elif number_:
        gh(f"repos/{repo}/issues/{number_}/comments",
           data={"body": f"A later run completed without a drop. Missed checks: {misses_text(seen)}.\n\n- Workflow run: {run_url}"})


def report_cases(plan, seen, earlier, env):
    """Report each complete case that isn't in `earlier`. Returns the cases for which a GitHub call failed."""
    reported, failed = [], []
    for item in plan["due"]:
        case = item["case"]
        if seen[case].state != "complete" or case in earlier:
            continue
        try:
            update_issue(item, seen[case], plan, env)
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            print(f"::error::{case} couldn't be reported: {type(e).__name__}", flush=True)
            failed.append(case)
            continue
        reported.append(case)
        REPORTED.write_text(json.dumps(reported))  # after each case, in case the job is stopped
    return failed


def read_outcomes(root, plan, results):
    started = read_started(results)
    return {d["case"]: outcome(results, d["case"], checks_of(root, d["case"]), started.get(d["case"], ()))
            for d in plan["due"]}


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
            lines.append(f"| `{d['case']}` | {describe(s)} | {score} | {misses_text(s)} | ${s.cost:.2f}{f' (${s.assumed:.2f} assumed)' if s.assumed else ''} |")
        lines.append("")
    if still:
        lines += ["Still due:", "", "| Case | Since | Why it's due | This run |", "|---|---|---|---|"]
        lines += [f"| `{d['case']}` | {d['since'][:10]} | {', '.join(d['reasons'])} | {STATES[seen[d['case']].state]} |"
                  for d in still]
        lines.append("")
    cost = sum(s.cost for s in seen.values())
    left = max(0.0, plan["left"] - (cost if plan["scheduled"] else 0))
    lines.append(f"This run cost ${cost:.2f}. ${left:.2f} of the ${CEILING:.2f} for scheduled runs over 7 days is left."
                 + ("" if plan["scheduled"] else " A catch-up started by hand doesn't count towards it."))

    red += [f"`{d['case']}` broke" for d in ran if seen[d["case"]].state == "broken"]
    if evals_result not in ("success", "skipped"):
        red.append("the `evals` job didn't succeed")
    red += [f"`{d['case']}` has been due for more than {OVERDUE.days} days"
            for d in still if now - datetime.fromisoformat(d["since"]) > OVERDUE]
    if red:
        lines += ["", "**This run is red because:**", "", *(f"- {reason}" for reason in red)]

    return "\n".join(lines) + "\n", bool(red)


def write_summary(text):
    print(text)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a") as f:
            f.write(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--run-only", action="store_true", help="only what goes in run.json, for a suite run by hand")
    p.add_argument("--past", type=Path, help="directory with runs.json and one <run id>/ per downloaded artifact")
    p.add_argument("--claude-version", help="the pinned Claude Code version")
    p.add_argument("--scheduled", action="store_true", help="hold the weekly ceiling")
    p = sub.add_parser("run")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-cost-usd", type=float, help="limit per call, for a catch-up started by hand")
    p = sub.add_parser("report")
    p.add_argument("--results", type=Path, required=True, help="the run's downloaded skill-evals artifact")
    p.add_argument("--evals-result", required=True, help="the evals job's result")
    p.add_argument("--earlier", type=Path, required=True, help="directory with the reported.json of earlier attempts, if any")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)

    if args.command == "plan":
        if not args.run_only and not (args.past and args.claude_version):
            parser.error("plan needs --past and --claude-version, or --run-only")
        plan = {"run": current_run(ROOT)} if args.run_only else make_plan(
            ROOT, args.past, args.claude_version, args.scheduled, now)
        print(json.dumps(plan))
        return 0
    plan = json.load(sys.stdin)
    if args.command == "run":
        if not plan["scheduled"] and args.max_cost_usd is None:
            parser.error("a catch-up started by hand needs --max-cost-usd")
        return 0 if run_plan(ROOT, plan, args.out, args.max_cost_usd) else 1
    seen = read_outcomes(ROOT, plan, args.results)
    summary, red = summarise(plan, seen, args.evals_result, now)
    write_summary(summary)  # before the GitHub calls, so a failed one doesn't lose it
    failed = report_cases(plan, seen, read_reported(args.earlier), os.environ)
    if failed:
        write_summary("\n**This run is red because a GitHub call failed.** These cases couldn't be reported, so they are still due:\n\n"
                      + "".join(f"- `{case}`\n" for case in failed))
    return 1 if red or failed else 0


if __name__ == "__main__":
    sys.exit(main())
