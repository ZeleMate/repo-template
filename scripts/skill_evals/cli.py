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

from .artifacts import REPORTED_FILE
from .planning import current_run, make_plan
from .report import gh, report_run
from .runner import run_evals, run_plan

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None, stdin=None, env=None, *, run_call=run_evals, gh_call=gh, now=None):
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
    p.add_argument(
        "--reported",
        type=Path,
        default=Path(REPORTED_FILE),
        help="file to write the reported cases to (default: reported.json)",
    )
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc) if now is None else now
    stdin = sys.stdin if stdin is None else stdin
    env = os.environ if env is None else env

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
    plan = json.load(stdin)
    if args.command == "run":
        if not plan["scheduled"] and args.max_cost_usd is None:
            parser.error("a catch-up started by hand needs --max-cost-usd")
        return 0 if run_plan(ROOT, plan, args.out, args.max_cost_usd, call=run_call) else 1
    ok = report_run(
        ROOT, plan, args.results, args.evals_result, args.earlier, env, now, args.reported, call=gh_call
    )
    return 0 if ok else 1
