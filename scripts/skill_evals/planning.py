"""Build a catch-up plan from the checkout, past runs and their reports."""

import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime

from .policy import CEILING, RESERVE, RUNS, WINDOW
from .results import classify, outcome, read_reported, read_result, read_started

WORKFLOW = ".github/workflows/skill-evals.yml"
NOT_A_SUITE = {"sandbox-probe"}


def all_cases(root):
    return sorted(
        f"{p.parent.parent.name}/{p.parent.name}"
        for p in (root / "evals").glob("*/*/prompt.md")
        if p.parent.parent.name not in NOT_A_SUITE
    )


def expand(patterns, cases):
    """`<suite>/*` is every case of the suite. A pattern that matches no case is an error."""
    found = set()
    for pattern in patterns:
        hits = {c for c in cases if c == pattern or (pattern.endswith("/*") and c.startswith(pattern[:-1]))}
        if not hits:
            raise SystemExit(f"evals/triggers.json: no case matches {pattern}")
        found |= hits
    return found


def load_triggers(root, cases):
    table = json.loads((root / "evals" / "triggers.json").read_text())
    return {
        "paths": [(row["paths"], expand(row["cases"], cases)) for row in table["paths"]],
        "on_new_tag": expand(table["on_new_tag"], cases),
        "on_claude_version": expand(table["on_claude_version"], cases),
    }


def cases_for(path, triggers):
    """The cases a changed file makes due, over every row it matches."""
    return {
        case
        for patterns, cases in triggers["paths"]
        for case in cases
        if any(path == p or (p.endswith("/**") and path.startswith(p[:-2])) for p in patterns)
    }


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotePath=false", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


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
    out = git(
        root,
        "for-each-ref",
        "--sort=-v:refname",
        "--format=%(refname:short) %(creatordate:iso-strict)",
        "refs/tags/v*",
    )
    rows = [line.split(" ") for line in out.splitlines()]
    return [(tag, datetime.fromisoformat(date)) for tag, date in rows if re.fullmatch(r"v\d+\.\d+\.\d+", tag)]


def pinned_version(root, sha):
    found = re.search(r'CLAUDE_CODE_VERSION:\s*"?([\w.-]+)', git(root, "show", f"{sha}:{WORKFLOW}"))
    return found and found[1]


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


def read_records(cases, past, commits, past_history):
    runs = []
    for run in past_history:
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
        for case in cases:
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


def spent(past, now, past_history):
    """What the scheduled runs of the last 7 days cost, incomplete ones and repeats included."""
    total = 0.0
    for run in past_history:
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


@dataclass
class Changes:
    """The Git facts shared by all cases in one plan, in newest-first order."""

    dates: dict[str, datetime]
    tags: list[tuple[str, datetime]]
    touching: dict[str, list[str]]
    after: dict[str, set[str]]
    pins: dict[str, str]


def index_changes(root, commits, tags, cases, records, triggers, version):
    # Use ranges, not slices of git log. History may have merged branches.
    after = {
        sha: set(git(root, "rev-list", f"{sha}..HEAD").split())
        for sha in {record.commit for record in records.values()}
    }
    check_pins = set()
    for case, record in records.items():
        if case in triggers["on_claude_version"] and version != record.version:
            check_pins.update(after[record.commit])

    touching = {case: [] for case in cases}
    pins = {}
    for sha, (_, paths) in commits.items():
        # Several paths in one commit can trigger the same case.
        for case in {case for path in paths for case in cases_for(path, triggers)}:
            touching[case].append(sha)
        if sha in check_pins and WORKFLOW in paths:
            pins[sha] = pinned_version(root, sha)
    return Changes({sha: date for sha, (date, _) in commits.items()}, tags, touching, after, pins)


def due_case(case, record, triggers, changes, version):
    """Decide whether a case is due without reading Git or the filesystem."""
    touching = changes.touching[case]
    tags = changes.tags
    if record is None:
        if not touching:
            raise SystemExit(f"evals/triggers.json: no commit triggers {case}")
        newest = touching[0]
        return {
            "case": case,
            "since": changes.dates[newest].isoformat(),
            "reasons": ["no complete run on record"],
            "commits": [newest],
            "record": None,
        }

    since = changes.after[record.commit]
    reasons, dates = [], []
    by = [sha for sha in touching if sha in since]
    if by:
        reasons.append("changed files")
        dates += [changes.dates[sha] for sha in by]
    if case in triggers["on_new_tag"] and tags and tags[0][0] != record.tag:
        reasons.append(f"new release {tags[0][0]}")
        newer = [date for tag, date in tags if version_key(tag) > version_key(record.tag)]
        dates.append(min(newer, default=tags[0][1]))
    if case in triggers["on_claude_version"] and version != record.version:
        reasons.append(f"Claude Code {version}")
        changed = [sha for sha, pin in changes.pins.items() if sha in since and pin != record.version]
        if changed:
            by.append(changed[-1])
        dates.append(changes.dates[changed[-1] if changed else record.commit])
    if not reasons:
        return None
    return {
        "case": case,
        "since": min(dates).isoformat(),
        "reasons": reasons,
        "commits": list(dict.fromkeys(by)),
        "record": record.commit,
    }


def version_key(tag):
    return tuple(int(n) for n in re.findall(r"\d+", tag or ""))


def current_run(root):
    tags = release_tags(root)
    return {"commit": git(root, "rev-parse", "HEAD").strip(), "tag": tags[0][0] if tags else None}


def make_plan(root, past, version, scheduled, now):
    cases, commits, tags = all_cases(root), history(root), release_tags(root)
    triggers = load_triggers(root, cases)
    runs = past_runs(past)
    records = read_records(cases, past, commits, runs)

    changes = index_changes(root, commits, tags, cases, records, triggers, version)
    due = []
    for case in cases:
        item = due_case(case, records.get(case), triggers, changes, version)
        if item:
            due.append(item)
    due.sort(key=lambda d: (datetime.fromisoformat(d["since"]), d["case"]))
    return {
        "run": {"commit": next(iter(commits)), "tag": tags[0][0] if tags else None},
        "scheduled": scheduled,
        "due": due,
        "left": round(max(0.0, CEILING - spent(past, now, runs)), 6),
    }
