"""Execute the plan and account for each call before starting another."""

import json
import subprocess

from .policy import RESERVE, RUNS
from .results import checks_of, outcome


def run_evals(root, out, case, name, limit):
    """One `claude plugin eval` call. Its exit code isn't used: the result file says what happened."""
    suite, short = case.split("/")
    target = out / case / name
    subprocess.run(
        [
            str(root / "scripts" / "run-evals.sh"),
            suite,
            "--case",
            short,
            "--runs",
            str(RUNS[name]),
            "--ablation",
            "none",
            "--threshold",
            "0",
            "--no-publish",
            "--max-cost-usd",
            f"{limit:.4f}",
            "--output-dir",
            str(target),
            "--report",
            str(target / "report.html"),
        ],
        check=False,
    )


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
