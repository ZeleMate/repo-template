"""Policy limits, artifact layout, untrusted-result validation, outcomes and spend accounting.

Eval artifacts come from a job in which an agent ran, so they are untrusted: only validated numbers
and check names present in the checkout may reach reports. Missing or unreadable result files still
count their reserve cost so the weekly ceiling holds.
"""

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

CEILING = 5.00  # USD of list-price estimate per WINDOW, scheduled runs only
WINDOW = timedelta(days=7)
RESERVE = 0.35  # per run: the dearest with-plugin run so far cost $0.29
OVERDUE = timedelta(days=7)
RUNS = {"first": 1, "repeats": 2}  # runs per call, by the directory the call writes to

RESULT_FILE = "aggregate-result.json"
STARTED_FILE = "started.json"
RUN_INFO_FILE = "run.json"
PAST_RUNS_FILE = "runs.json"
REPORTED_FILE = "reported.json"
REPORTED_DIR = "reported"

ALLOWANCE = re.compile(r"hit your (weekly|session) limit")  # free text, not a code
# A `file` check on a file the agent didn't write. That is a failed check, not a broken run.
MISSING_FILE = re.compile(r'grader focus file "([^"]+)": path "\1" does not exist$')


def reserve_for(part_name):
    """Reserve cost (USD) for one call directory (`first`, `repeats`, or a single-run fallback)."""
    return RESERVE * RUNS.get(part_name, 1)


def call_dir(results, case, name):
    return results / case / name


def call_result_path(results, case, name):
    return call_dir(results, case, name) / RESULT_FILE


def suite_result_path(results, case):
    return results / case.split("/")[0] / RESULT_FILE


def run_dir(past, run_id):
    return past / str(run_id)


def reported_dir(past, run_id):
    return past / REPORTED_DIR / str(run_id)


def checks_of(root, case):
    return {p.stem for p in (root / "evals" / case / "graders").glob("*.md")}


def write_started(results, started):
    (results / STARTED_FILE).write_text(json.dumps(started))


def read_started(results):
    """{case: [the parts that were called]}, as `run` noted them."""
    try:
        raw = json.loads((results / STARTED_FILE).read_text())
        return {case: [name for name in RUNS if name in parts] for case, parts in raw.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def write_reported(path, cases):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cases))


def read_reported(folder):
    """The cases in the reported.json files that a run's report job saved, one per attempt."""
    return {case for path in folder.rglob(REPORTED_FILE) for case in json.loads(path.read_text())}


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


@dataclass
class Record:
    """A case's latest complete run on main."""

    commit: str
    tag: str
    version: str


def number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"not a cost or score: {value!r}")
    return float(value)


def parse_run(raw):
    graders = raw["graders"]
    threw = [
        text
        for g in graders
        if (text := str(g.get("explanation", ""))).startswith("grader threw:")
        and not MISSING_FILE.search(text)
    ]
    return Run(
        score=number(raw["score"]),
        cost=number(raw["costUsd"]),
        failed=[str(g["name"]) for g in graders if g["passed"] is not True],
        checks=[str(g["name"]) for g in graders],
        problems=([str(raw["error"])] if raw["error"] else []) + threw,
        skipped_judges=bool(raw.get("skippedPaidGraders")),
    )


def read_result(path):
    """(cost, {case: Part}) of an aggregate-result.json. ValueError if it isn't one."""
    try:
        raw = json.loads(path.read_text())
        parts = {}
        for case in raw["cases"]:
            parts[case["dir"].removeprefix("evals/")] = Part(
                runs=[parse_run(r) for r in case["arms"].get("with", [])],
                hit_ceiling=raw.get("partialReason") == "cost_ceiling",
                version=str(raw["claudeVersion"]),
            )
        return number(raw["costUsd"]), parts
    except (OSError, ArithmeticError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"{path}: {type(e).__name__}: {e}") from e


def read_call_result(path, part_name):
    """(cost, parts, assumed) for one call result, falling back to reserve cost if missing or invalid."""
    try:
        cost, parts = read_result(path)
        return cost, parts, 0.0
    except ValueError:
        assumed = reserve_for(part_name)
        return assumed, {}, assumed


def classify(part, asked_for, checks=None):
    """Classify a call, optionally restricting check names to those in the checkout."""
    if any(not ALLOWANCE.search(p) for r in part.runs for p in r.problems):
        return "broken"
    if any(r.problems for r in part.runs):
        return "allowance"
    if any(r.skipped_judges for r in part.runs):
        return "ceiling"
    if type(asked_for) is not int or asked_for < 1 or len(part.runs) > asked_for:
        return "broken"
    if len(part.runs) < asked_for:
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
        return (
            {name: n for name, n in sorted(self.misses.items()) if n >= 2} if self.state == "complete" else {}
        )

    @property
    def saw_allowance(self):
        return any(ALLOWANCE.search(p) for r in self.runs for p in r.problems)


def record_call(seen, results, case, name, checks=None):
    """Read one call's result into `seen`, updating state and costs. Returns this call's cost."""
    cost, parts, assumed = read_call_result(call_result_path(results, case, name), name)
    seen.cost += cost
    seen.assumed += assumed
    if case not in parts:
        seen.state = "broken"
    else:
        part = parts[case]
        seen.version = part.version
        seen.runs += [r for r in part.runs if checks is None or set(r.checks) <= checks]
        seen.state = classify(part, RUNS[name], checks)
        if seen.state == "complete" and name == "first" and seen.misses:
            seen.state = "unconfirmed"  # until the repeats are in
    return cost


def outcome(results, case, checks=None, started=()):
    """`started`: the parts that were called. One that left no readable result is broken."""
    seen = Outcome("not started", [])
    for name in RUNS:
        path = call_result_path(results, case, name)
        if not path.exists() and name not in started:
            break
        record_call(seen, results, case, name, checks)
        if seen.state != "unconfirmed":
            break
    return seen


def read_outcomes(root, plan, results):
    started = read_started(results)
    return {
        d["case"]: outcome(results, d["case"], checks_of(root, d["case"]), started.get(d["case"], ()))
        for d in plan["due"]
    }


def past_runs(past):
    """The workflow's finished runs on main, newest first, from the list the workflow saved."""
    runs = [r for r in json.loads((past / PAST_RUNS_FILE).read_text()) if r["branch"] == "main"]
    return sorted(runs, key=lambda r: datetime.fromisoformat(r["started"]), reverse=True)


def read_records(cases, past, commits, past_history):
    """Each case's latest complete run on main, newest commit first (later run breaks ties)."""
    runs = []
    for run in past_history:
        try:
            info = json.loads((run_dir(past, run["id"]) / RUN_INFO_FILE).read_text())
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
        results, reported = run_dir(past, run_id), read_reported(reported_dir(past, run_id))
        for case in cases:
            if case in records:
                continue
            caught_up = outcome(results, case)
            if caught_up.state == "complete":
                if case in reported:  # otherwise a drop could go unseen, so the case stays due
                    records[case] = Record(commit, tag, caught_up.version)
            elif caught_up.state == "not started":  # a suite run by hand: one file for all the suite's cases
                try:
                    part = read_result(suite_result_path(results, case))[1][case]
                    if classify(part, info["runs"]) == "complete":
                        records[case] = Record(commit, tag, part.version)
                except (ValueError, KeyError, TypeError):
                    pass
    return records


def run_cost(results):
    """Total cost of one run's artifact directory, counting reserves for missing or unreadable calls."""
    total = 0.0
    seen_calls = set()
    if results.is_dir():
        for path in results.rglob(RESULT_FILE):
            seen_calls.add(path.parent.relative_to(results).as_posix())
            total += read_call_result(path, path.parent.name)[0]
    for case, names in read_started(results).items():
        for name in names:
            if f"{case}/{name}" not in seen_calls:
                total += reserve_for(name)
    return total


def spent(past, now, past_history):
    """What the scheduled runs of the last 7 days cost, incomplete ones and repeats included."""
    return sum(
        run_cost(run_dir(past, run["id"]))
        for run in past_history
        if run["event"] == "schedule" and now - datetime.fromisoformat(run["started"]) <= WINDOW
    )
