"""Execute the plan and account for each call before starting another."""

import subprocess

from .artifacts import RUNS, Outcome, call_dir, checks_of, record_call, reserve_for, write_started


def run_evals(root, out, case, name, limit):
    """One `claude plugin eval` call. Its exit code isn't used: the result file says what happened."""
    suite, short = case.split("/")
    target = call_dir(out, case, name)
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

    def start(case, name, seen, checks):
        nonlocal left
        if plan["scheduled"] and left < reserve_for(name):
            print(f"{case}: {name} deferred, ${left:.2f} of the weekly ceiling is left", flush=True)
            return False
        # Noted before the call, so report can tell a call that left no result from one never made.
        started.setdefault(case, []).append(name)
        write_started(out, started)
        print(f"::group::{case} ({name})", flush=True)
        call(root, out, case, name, left if plan["scheduled"] else max_cost)
        print("::endgroup::", flush=True)
        cost = record_call(seen, out, case, name, checks)
        left = round(left - cost, 6)
        print(f"{case}: {seen.state}, ${seen.cost:.2f}", flush=True)
        return True

    out.mkdir(parents=True, exist_ok=True)
    for case in (d["case"] for d in plan["due"]):
        seen, checks = Outcome("not started", []), checks_of(root, case)
        if start(case, "first", seen, checks) and seen.state == "unconfirmed":
            start(case, "repeats", seen, checks)
        if seen.state == "broken":
            ok = False
        if seen.saw_allowance:
            print("The Claude allowance ran out: stopping, because every later run would fail the same way.")
            break
    return ok
