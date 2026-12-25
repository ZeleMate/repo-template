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
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .planning import current_run, make_plan
from .report import report_cases, summarise, write_summary
from .results import read_outcomes, read_reported
from .runner import run_plan

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument(
        "--run-only", action="store_true", help="only what goes in run.json, for a suite run by hand"
    )
    p.add_argument(
        "--past", type=Path, help="directory with runs.json and one <run id>/ per downloaded artifact"
    )
    p.add_argument("--claude-version", help="the pinned Claude Code version")
    p.add_argument("--scheduled", action="store_true", help="hold the weekly ceiling")
    p = sub.add_parser("run")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-cost-usd", type=float, help="limit per call, for a catch-up started by hand")
    p = sub.add_parser("report")
    p.add_argument("--results", type=Path, required=True, help="the run's downloaded skill-evals artifact")
    p.add_argument("--evals-result", required=True, help="the evals job's result")
    p.add_argument(
        "--earlier",
        type=Path,
        required=True,
        help="directory with the reported.json of earlier attempts, if any",
    )
    args = parser.parse_args()
    now = datetime.now(timezone.utc)

    if args.command == "plan":
        if not args.run_only and not (args.past and args.claude_version):
            parser.error("plan needs --past and --claude-version, or --run-only")
        plan = (
            {"run": current_run(ROOT)}
            if args.run_only
            else make_plan(ROOT, args.past, args.claude_version, args.scheduled, now)
        )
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
        write_summary(
            "\n**This run is red because a GitHub call failed.** These cases couldn't be reported, so they are still due:\n\n"
            + "".join(f"- `{case}`\n" for case in failed)
        )
    return 1 if red or failed else 0
