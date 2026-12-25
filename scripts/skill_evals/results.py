"""Interpret untrusted eval artifacts. Only known check names and numbers reach reports."""

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .policy import RESERVE, RUNS

ALLOWANCE = re.compile(r"hit your (weekly|session) limit")  # free text, not a code
# A `file` check on a file the agent didn't write. That is a failed check, not a broken run.
MISSING_FILE = re.compile(r'grader focus file "([^"]+)": path "\1" does not exist$')
REPORTED = Path("reported.json")  # `report` writes it in the working directory: the cases it reported


def checks_of(root, case):
    return {p.stem for p in (root / "evals" / case / "graders").glob("*.md")}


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
            cost, parts = RESERVE * asked_for, {}  # it may have spent money before it broke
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


def read_outcomes(root, plan, results):
    started = read_started(results)
    return {
        d["case"]: outcome(results, d["case"], checks_of(root, d["case"]), started.get(d["case"], ()))
        for d in plan["due"]
    }


def read_reported(folder):
    """The cases in the reported.json files that a run's report job saved, one per attempt."""
    return {case for path in folder.rglob(REPORTED.name) for case in json.loads(path.read_text())}
