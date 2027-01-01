#!/usr/bin/env python3
"""Offline tests for scripts/eval-catch-up.py (docs/specs/skill-eval-cadence.md, section 6).

    python3 tests/eval-catch-up/test_catch_up.py

No test calls Claude or GitHub: run-evals.sh is played by a function that copies result files, and gh
by one that records the calls. results/ holds real results, cut down to the fields the script reads.
"""
import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parent.parent
sys.path.insert(0, str(CHECKOUT / "scripts"))
from skill_evals import artifacts, cli, planning, report, runner

NOW = datetime(2026, 12, 20, 3, 17, tzinfo=timezone.utc)
VERSION = "2.1.302"  # the version the recorded results ran on
ADOPT = "repo-adopt/adopt-poetry-library"
AUDIT = "repo-github-setup/audit-finds-drift"
SETUP = "repo-github-setup/setup-stops-for-confirmation"
NEW = "repo-new/scaffold-private-python-agent"
RULE = "repo-template-update/permission-rule-misplaced"
MOVE = "repo-template-update/rules-move-out-of-agents-md"
UPDATE = "repo-template-update/update-keeps-local-edits"
ALL = {ADOPT, AUDIT, SETUP, NEW, RULE, MOVE, UPDATE}
ENV = {"GITHUB_REPOSITORY": "example/demo", "GITHUB_REPOSITORY_OWNER": "example",
       "GITHUB_SERVER_URL": "https://github.com", "GITHUB_RUN_ID": "77"}


def ago(**kw):
    return NOW - timedelta(**kw)


def recorded(name):
    return json.loads((HERE / "results" / f"{name}.json").read_text())


def result(case, misses=((),), cost=0.10, **top):
    """A result with one with-plugin run per entry of `misses`, in the recorded shape and with the case's real checks."""
    base = recorded("update-1-run-pass")
    run = base["cases"][0]["arms"]["with"][0]
    runs = []
    for missed in misses:
        r = copy.deepcopy(run)
        r["graders"] = [{"name": n, "passed": n not in missed, "explanation": "(cut)"}
                        for n in sorted(artifacts.checks_of(CHECKOUT, case))]
        r["costUsd"] = cost
        r["score"] = 1.0 if not missed else 0.5
        runs.append(r)
    base["cases"][0].update(name=case.split("/")[1], dir=f"evals/{case}", arms={"with": runs})
    return {**base, "costUsd": cost * len(runs), **top}


def runs_of(name, case, picks):
    """A recorded result, reduced to one case's with-plugin runs `picks`: what a one-arm call would leave."""
    raw = recorded(name)
    raw["cases"] = [c for c in raw["cases"] if c["dir"] == f"evals/{case}"]
    arms = raw["cases"][0]["arms"]
    raw["cases"][0]["arms"] = {"with": [arms["with"][i] for i in picks]}
    raw["costUsd"] = sum(r["costUsd"] for r in raw["cases"][0]["arms"]["with"])
    return raw


def with_error(raw, text):
    run = raw["cases"][0]["arms"]["with"][0]
    run.update(error=text, score=0, graders=[])
    return raw


def part(raw):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "aggregate-result.json"
        path.write_text(json.dumps(raw))
        return next(iter(artifacts.read_result(path)[1].values()))


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "eval-out"


class PlanCase(Case):
    """A repo with the real evals/ directory, whose history the tests write, and past runs of the workflow."""

    def setUp(self):
        super().setUp()
        self.repo, self.past = self.tmp / "repo", self.tmp / "past"
        self.repo.mkdir()
        self.past.mkdir()
        self.runs = []
        self.git("init", "-q", "-b", "main")
        shutil.copytree(CHECKOUT / "evals", self.repo / "evals")
        self.write_version(VERSION)
        self.base = self.commit(ago(days=30))
        self.git("tag", "v1.0.0", date=ago(days=30))

    def git(self, *args, date=NOW):
        env = {**os.environ, "GIT_AUTHOR_DATE": date.isoformat(), "GIT_COMMITTER_DATE": date.isoformat(),
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args]
        return subprocess.run(cmd, cwd=self.repo, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, date, *paths):
        for p in paths:
            f = self.repo / p
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text((f.read_text() if f.exists() else "") + "changed\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "change", date=date)
        return self.git("rev-parse", "HEAD")

    def write_version(self, version):
        f = self.repo / planning.WORKFLOW
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f'env:\n  CLAUDE_CODE_VERSION: "{version}"\n')

    def add_run(self, files, commit=None, started=None, event="workflow_dispatch", branch="main", runs=1,
                info=True, tag="v1.0.0", reported=ALL, calls=None):
        """A finished run of the workflow. `files`: {path in the artifact: result, or text that isn't one}."""
        run_id = len(self.runs) + 1
        self.runs.append({"id": run_id, "event": event, "branch": branch,
                          "started": (started or ago(days=29)).isoformat().replace("+00:00", "Z")})
        d = self.past / str(run_id)
        for path, raw in files.items():
            f = d / path / "aggregate-result.json"
            f.parent.mkdir(parents=True)
            f.write_text(raw if isinstance(raw, str) else json.dumps(raw))
        if calls:
            d.mkdir(exist_ok=True)
            (d / "started.json").write_text(json.dumps(calls))
        if reported:
            f = self.past / "reported" / str(run_id) / "skill-evals-reported-1" / "reported.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps(sorted(reported)))
        if info:
            d.mkdir(exist_ok=True)
            (d / "run.json").write_text(json.dumps({"commit": commit or self.base, "tag": tag, "runs": runs}))

    def all_passed(self, **kw):
        """A catch-up in which every case passed."""
        self.add_run({f"{case}/first": result(case) for case in ALL}, **kw)

    def plan(self, version=VERSION, scheduled=True):
        (self.past / "runs.json").write_text(json.dumps(self.runs))
        return planning.make_plan(self.repo, self.past, version, scheduled, NOW)

    def due(self, **kw):
        return {d["case"] for d in self.plan(**kw)["due"]}


class TriggerTable(unittest.TestCase):
    """The real evals/triggers.json."""

    def setUp(self):
        self.triggers = planning.load_triggers(CHECKOUT, planning.all_cases(CHECKOUT))  # exits if a pattern matches no case

    def assert_due(self, path, *cases):
        self.assertEqual(planning.cases_for(path, self.triggers), set(cases), path)

    def test_skill_and_suite_rows(self):
        for suite, cases in {"repo-adopt": [ADOPT], "repo-github-setup": [AUDIT, SETUP], "repo-new": [NEW],
                             "repo-template-update": [RULE, MOVE, UPDATE]}.items():
            self.assert_due(f"skills/{suite}/SKILL.md", *cases)
            self.assert_due(f"evals/{suite}/some-case/graders/01-x.md", *cases)

    def test_files_that_match_two_rows(self):
        self.assert_due("skills/repo-new/scripts/verify-generated.sh", NEW, ADOPT, RULE, MOVE, UPDATE)
        self.assert_due("skills/repo-new/scripts/verify_generated.py", NEW, ADOPT, RULE, MOVE, UPDATE)
        self.assert_due("skills/repo-new/references/answers.md", NEW, ADOPT)
        self.assert_due("evals/lib/scaffold.sh", AUDIT, SETUP, RULE, MOVE, UPDATE)

    def test_template_and_recordings_make_the_cases_that_render_head_due(self):
        for path in ("template/REVIEW.md.jinja", "includes/languages.json", "tests/github-settings/bin/gh"):
            self.assert_due(path, AUDIT)
        for path in ("template/AGENTS.md.jinja", "template/docs/agent-rules.md.jinja", "copier.yml"):
            self.assert_due(path, AUDIT, MOVE)

    def test_paths_that_make_nothing_due(self):
        for path in ("skills/repo-template-maintain/SKILL.md", "docs/specs/skill-evals.md", "evals/README.md",
                     "evals/triggers.json", "evals/sandbox-probe/sandbox-probe/prompt.md", "scripts/run-evals.sh",
                     "tests/eval-catch-up/test_catch_up.py", planning.WORKFLOW, "copier.yml.bak", "skills/repo-new-x/a"):
            self.assert_due(path)

    def test_tag_and_version_rows(self):
        self.assertEqual(self.triggers["on_new_tag"], {NEW, ADOPT, AUDIT, SETUP})
        self.assertEqual(self.triggers["on_claude_version"], ALL)

    def test_every_case_is_in_the_table_and_the_other_way_round(self):
        in_table = set().union(*(cases for _, cases in self.triggers["paths"]))
        self.assertEqual(in_table, set(planning.all_cases(CHECKOUT)))
        self.assertEqual(in_table, ALL)
        with self.assertRaises(SystemExit):
            planning.expand(["repo-gone/*"], planning.all_cases(CHECKOUT))

    def test_the_workflow_pins_a_version_the_script_can_read(self):
        text = (CHECKOUT / planning.WORKFLOW).read_text()
        with mock.patch.object(planning, "git", return_value=text):
            self.assertRegex(planning.pinned_version(CHECKOUT, "HEAD"), r"^\d+\.\d+\.\d+$")


class Due(PlanCase):
    def test_nothing_is_due_after_a_complete_run(self):
        self.all_passed()
        self.commit(ago(days=2), "docs/x.md")
        self.assertEqual(self.plan()["due"], [])

    def test_a_case_with_no_record(self):
        sha = self.commit(ago(days=3), "skills/repo-adopt/SKILL.md")
        plan = self.plan()
        self.assertEqual({d["case"] for d in plan["due"]}, ALL)
        adopt = next(d for d in plan["due"] if d["case"] == ADOPT)
        self.assertEqual((adopt["since"], adopt["commits"], adopt["record"]), (ago(days=3).isoformat(), [sha], None))
        self.assertEqual(plan["due"][-1]["case"], ADOPT, "longest due first")
        self.assertEqual(plan["run"], {"commit": sha, "tag": "v1.0.0"})

    def test_a_change_since_the_record_and_since_when(self):
        self.all_passed()
        first = self.commit(ago(days=5), "skills/repo-new/references/a.md")
        second = self.commit(ago(days=1), "skills/repo-new/references/b.md")
        due = self.plan()["due"]
        self.assertEqual([d["case"] for d in due], [ADOPT, NEW])
        for d in due:
            self.assertEqual(d["since"], ago(days=5).isoformat())
            self.assertEqual((d["commits"], d["record"]), ([second, first], self.base))

    def test_shared_ranges_and_version_changes_are_read_once(self):
        self.all_passed()
        self.write_version("2.2.0")
        sha = self.commit(ago(days=3), "skills/repo-adopt/a", "skills/repo-adopt/b")
        with mock.patch.object(planning, "git", wraps=planning.git) as git:
            due = self.plan(version="2.2.0")["due"]
        commands = [call.args[1] for call in git.call_args_list]
        self.assertEqual(commands.count("rev-list"), 1)
        self.assertEqual(commands.count("show"), 1)
        self.assertEqual(len(due), len(ALL))
        for item in due:
            self.assertEqual(item["commits"], [sha])

    def test_longest_due_first(self):
        self.all_passed()
        self.commit(ago(days=4), "skills/repo-template-update/SKILL.md")
        self.commit(ago(days=2), "skills/repo-adopt/SKILL.md")
        self.assertEqual([d["case"] for d in self.plan()["due"]], [RULE, MOVE, UPDATE, ADOPT])

    def test_a_rename_out_of_a_skill_counts(self):
        self.commit(ago(days=20), "skills/repo-adopt/notes.md")
        self.all_passed(commit=self.git("rev-parse", "HEAD"))
        (self.repo / "docs").mkdir()
        self.git("mv", "skills/repo-adopt/notes.md", "docs/notes.md")
        self.commit(ago(days=1))
        self.assertEqual(self.due(), {ADOPT})

    def test_a_new_tag(self):
        self.all_passed()
        self.git("tag", "v1.9.0", date=ago(days=6))
        self.git("tag", "-a", "v1.10.0", "-m", "x", date=ago(days=1))
        plan = self.plan()
        self.assertEqual({d["case"] for d in plan["due"]}, {NEW, ADOPT, AUDIT, SETUP})
        self.assertEqual(plan["run"]["tag"], "v1.10.0")
        self.assertIn("new release v1.10.0", plan["due"][0]["reasons"])

    def test_due_since_the_first_tag_after_the_record(self):
        self.all_passed()
        for tag, days in (("v1.1.0", 6), ("v1.2.0", 1)):
            self.git("tag", "-a", tag, "-m", "x", date=ago(days=days))
        self.assertEqual({d["since"] for d in self.plan()["due"]}, {ago(days=6).isoformat()})

    def test_a_new_claude_code_version(self):
        self.all_passed()
        self.commit(ago(days=6), planning.WORKFLOW)  # other workflow changes make nothing due
        self.assertEqual(self.due(), set())
        self.write_version("2.2.0")
        sha = self.commit(ago(days=2))
        due = self.plan(version="2.2.0")["due"]
        self.assertEqual({d["case"] for d in due}, ALL)
        self.assertEqual({d["since"] for d in due}, {ago(days=2).isoformat()})
        self.assertEqual(due[0]["commits"], [sha])


class Complete(PlanCase):
    """Which past runs count as a case's record."""

    def test_recorded_results(self):
        def state(name, asked_for, case=0):
            raw = recorded(name)
            raw["cases"] = [raw["cases"][case]]
            return artifacts.classify(part(raw), asked_for)
        self.assertEqual(state("update-1-run-pass", 1), "complete")
        self.assertEqual(state("github-setup-3-runs-one-miss", 3), "complete", "a low score is complete")
        self.assertEqual(state("new-3-runs-hit-allowance", 3), "allowance")
        self.assertEqual(state("update-1-run-judge-hit-allowance", 1), "allowance")

    def test_one_run_was_asked_for_and_runsPerCase_says_3(self):
        """runsPerCase is the case's default and ignores --runs, so run.json has the number asked for."""
        raw = recorded("update-1-run-pass")
        self.assertEqual((raw["cases"][0]["runsPerCase"], len(raw["cases"][0]["arms"]["with"])), (3, 1))
        self.add_run({"repo-template-update": raw}, runs=1)
        self.assertEqual(self.due(), ALL - {UPDATE})

    def test_an_extra_run_cannot_confirm_its_own_miss(self):
        raw = result(UPDATE, [["09-verified"], ["09-verified"]])
        self.assertEqual(artifacts.classify(part(raw), 1), "broken")
        self.add_run({"repo-template-update": raw}, runs=1)
        self.assertIn(UPDATE, self.due())

    def test_three_runs_were_asked_for_and_fewer_finished(self):
        self.add_run({"repo-adopt": runs_of("adopt-3-runs-same-miss-twice", ADOPT, [0, 1])}, runs=3)
        self.assertEqual(self.due(), ALL)
        self.add_run({"repo-adopt": recorded("adopt-3-runs-same-miss-twice")}, runs=3)
        self.assertEqual(self.due(), ALL - {ADOPT})

    def test_a_suite_run_without_the_run_count_is_no_record(self):
        self.add_run({"repo-template-update": recorded("update-1-run-pass")})
        (self.past / "1" / "run.json").write_text(json.dumps({"commit": self.base, "tag": "v1.0.0"}))
        self.assertEqual(self.due(), ALL)

    def test_a_manual_suite_run_counts_for_each_of_its_cases(self):
        self.add_run({"repo-github-setup": recorded("github-setup-3-runs-one-miss")}, runs=3)
        self.assertEqual(self.due(), ALL - {AUDIT, SETUP})

    def test_incomplete_runs_keep_the_older_record(self):
        self.all_passed()
        self.commit(ago(days=8), "skills/repo-template-update/SKILL.md")
        head = self.git("rev-parse", "HEAD")
        self.add_run({f"{case}/first": result(case) for case in (RULE, MOVE)}, commit=head,
                     started=ago(days=2))  # the suite's other cases
        skipped = result(UPDATE)
        skipped["cases"][0]["arms"]["with"][0]["skippedPaidGraders"] = True
        api_error = with_error(result(UPDATE), "exit 1: API Error: 529 Overloaded")
        for raw in (recorded("update-1-run-judge-hit-allowance"), skipped, api_error):
            self.add_run({f"{UPDATE}/first": raw}, commit=head, started=ago(days=1))
            self.assertEqual(self.due(), {UPDATE})
        self.add_run({f"{UPDATE}/first": recorded("update-1-run-pass")}, commit=head, started=ago(hours=1))
        self.assertEqual(self.due(), set())

    def test_a_miss_needs_its_repeats(self):
        missed = result(UPDATE, [["09-verified"]])
        self.add_run({f"{UPDATE}/first": missed})
        self.assertIn(UPDATE, self.due())
        self.add_run({f"{UPDATE}/first": missed, f"{UPDATE}/repeats": result(UPDATE, [[]])})
        self.assertIn(UPDATE, self.due(), "one of the two repeats is missing")
        self.add_run({f"{UPDATE}/first": missed, f"{UPDATE}/repeats": result(UPDATE, [[], []])})
        self.assertNotIn(UPDATE, self.due())

    def test_a_catch_up_counts_only_for_the_cases_it_reported(self):
        self.all_passed(reported=())  # cancelled, or its report job never ran
        self.assertEqual(self.due(), ALL)
        self.all_passed(reported=ALL - {UPDATE})  # one GitHub call failed
        self.assertEqual(self.due(), {UPDATE})
        again = self.past / "reported" / "2" / "skill-evals-reported-2" / "reported.json"  # the report job, run again
        again.parent.mkdir()
        again.write_text(json.dumps([UPDATE]))
        self.assertEqual(self.due(), set())

    def test_a_suite_run_by_hand_needs_no_report(self):
        self.add_run({"repo-template-update": recorded("update-1-run-pass")}, reported=())
        self.assertEqual(self.due(), ALL - {UPDATE})

    def test_the_artifact_cannot_say_it_was_reported(self):
        self.all_passed(reported=())
        (self.past / "1" / "reported.json").write_text(json.dumps(sorted(ALL)))
        self.assertEqual(self.due(), ALL)

    def test_an_old_run_started_again_does_not_replace_a_newer_record(self):
        head = self.commit(ago(days=8), "skills/repo-template-update/SKILL.md")
        self.all_passed(commit=head, started=ago(days=7))
        self.all_passed(commit=self.base, started=ago(days=1))
        self.assertEqual(self.due(), set())

    def test_of_two_runs_on_a_commit_the_later_is_the_record(self):
        self.git("tag", "v1.1.0", date=ago(days=6))
        self.all_passed(started=ago(days=1), tag="v1.1.0")
        self.all_passed(started=ago(days=7), tag="v1.0.0")
        self.assertEqual(self.due(), set())

    def test_runs_that_never_count(self):
        self.all_passed(branch="feature")
        self.all_passed(info=False)  # before this workflow wrote run.json
        self.all_passed(commit="0" * 40)
        self.assertEqual(self.due(), ALL)


class Ceiling(PlanCase):
    def test_spending_inside_and_outside_the_window(self):
        self.add_run({f"{UPDATE}/first": result(UPDATE, cost=1.0)}, event="schedule", started=ago(days=7, seconds=1))
        self.assertEqual(self.plan()["left"], 5.0)
        self.add_run({f"{UPDATE}/first": result(UPDATE, cost=1.0)}, event="schedule", started=ago(days=7, seconds=-1))
        self.assertEqual(self.plan()["left"], 4.0)

    def test_what_counts(self):
        incomplete = recorded("new-3-runs-hit-allowance")
        self.add_run({f"{NEW}/first": incomplete}, event="schedule", started=ago(days=1), info=False)
        self.add_run({f"{UPDATE}/first": result(UPDATE, [["09-verified"]], cost=0.2),
                      f"{UPDATE}/repeats": result(UPDATE, [[], []], cost=0.2)}, event="schedule", started=ago(days=2))
        self.all_passed(started=ago(days=1))  # by hand
        self.assertAlmostEqual(self.plan()["left"], 5 - incomplete["costUsd"] - 0.6, places=5)

    def test_a_call_that_left_no_readable_result_costs_its_reserve(self):
        self.add_run({f"{UPDATE}/first": result(UPDATE, [["09-verified"]], cost=0.2), f"{ADOPT}/first": "{cut off"},
                     event="schedule", started=ago(days=1), reported=(),
                     calls={UPDATE: ["first", "repeats"], ADOPT: ["first"], NEW: ["first"]})
        # UPDATE's repeats left nothing (2 runs), ADOPT's file is unreadable and NEW left nothing (1 run each)
        self.assertAlmostEqual(self.plan()["left"], 5 - 0.2 - 4 * artifacts.RESERVE, places=5)

    def test_reserve_cost_agrees_between_spent_and_outcome(self):
        scenarios = {
            "unstarted": ({}, None),
            "missing first": ({}, {NEW: ["first"]}),
            "corrupt first": ({f"{ADOPT}/first": "{cut off"}, {ADOPT: ["first"]}),
            "corrupt first without started": ({f"{ADOPT}/first": "{cut off"}, None),
            "missing repeats": ({f"{UPDATE}/first": result(UPDATE, [["09-verified"]], cost=0.2)},
                                {UPDATE: ["first", "repeats"]}),
            "corrupt repeats": ({f"{UPDATE}/first": result(UPDATE, [["09-verified"]], cost=0.2),
                                 f"{UPDATE}/repeats": "{cut off"}, {UPDATE: ["first", "repeats"]}),
        }
        for label, (files, calls) in scenarios.items():
            with self.subTest(label):
                shutil.rmtree(self.past / "1", ignore_errors=True)
                self.runs.clear()
                self.add_run(files, event="schedule", started=ago(days=1), reported=(), calls=calls)
                run_dir = self.past / "1"
                started = artifacts.read_started(run_dir)
                outcome_total = sum(artifacts.outcome(run_dir, c, started=started.get(c, ())).cost for c in ALL)
                plan = self.plan()
                spent_total = artifacts.spent(self.past, NOW, artifacts.past_runs(self.past))
                self.assertAlmostEqual(spent_total, outcome_total, places=6)
                self.assertAlmostEqual(plan["left"], round(max(0.0, artifacts.CEILING - outcome_total), 6), places=6)

    def test_an_unreadable_list_of_calls_does_not_stop_the_plan(self):
        for text in ("{cut off", "[1]", '{"x": 1}', '{"x": [{}]}'):
            self.add_run({f"{UPDATE}/first": result(UPDATE, cost=0.5)}, event="schedule", started=ago(days=1))
            (self.past / str(len(self.runs)) / "started.json").write_text(text)
        self.assertEqual(self.plan()["left"], 3.0)

    def test_never_below_zero(self):
        self.add_run({f"{UPDATE}/first": result(UPDATE, cost=6.0)}, event="schedule", started=ago(days=1))
        self.assertEqual(self.plan()["left"], 0)


def make_plan(*cases, left=5.0, scheduled=True, days=1, record="a" * 40):
    return {"run": {"commit": "c" * 40, "tag": "v1.0.0"}, "scheduled": scheduled, "left": left,
            "due": [{"case": c, "since": ago(days=days).isoformat(), "reasons": ["changed files"],
                     "commits": ["b" * 40], "record": record} for c in cases]}


class RunCase(Case):
    """`run` and then `report`, with the results each call would leave."""

    def run_plan(self, plan, results, max_cost=None):
        """`results`: {(case, part): result, or None for a call that leaves no file}."""
        self.calls = []

        def call(root, out, case, name, limit):
            self.calls.append((case, name, round(limit, 4)))
            if (raw := results[case, name]) is not None:
                (out / case / name).mkdir(parents=True)
                (out / case / name / "aggregate-result.json").write_text(json.dumps(raw))

        with contextlib.redirect_stdout(io.StringIO()):
            return runner.run_plan(CHECKOUT, plan, self.out, max_cost, call)

    def report(self, plan, evals_result="success", issues=(), now=NOW, fails=lambda data: False, earlier=()):
        """(summary, red, writes to GitHub). `fails`: whether GitHub refuses a write. `earlier`: reported before."""
        writes = []
        self.issue_fetches = 0

        def gh(*args, data=None):
            if fails(data):
                raise subprocess.CalledProcessError(1, "gh")
            if data is None:
                self.issue_fetches += 1
                return [list(issues)]
            writes.append((args[0], data))
            return {"number": 100 + len(writes)} if args[0].endswith("/issues") else {}

        seen = artifacts.read_outcomes(CHECKOUT, plan, self.out)
        summary, red = report.summarise(plan, seen, evals_result, now)
        self.reported = self.tmp / "reported.json"
        self.reported.unlink(missing_ok=True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.unreported = report.report_cases(plan, seen, set(earlier), ENV, self.reported, call=gh)
        return summary, red, writes

    def saved(self):
        return json.loads(self.reported.read_text()) if self.reported.exists() else None


class Run(RunCase):
    def test_the_command(self):
        with mock.patch.object(runner.subprocess, "run") as run:
            runner.run_evals(CHECKOUT, Path("/x"), ADOPT, "repeats", 1.5)
        self.assertEqual(run.call_args.args[0], [
            str(CHECKOUT / "scripts/run-evals.sh"), "repo-adopt", "--case", "adopt-poetry-library", "--runs", "2",
            "--ablation", "none", "--threshold", "0", "--no-publish", "--max-cost-usd", "1.5000",
            "--output-dir", f"/x/{ADOPT}/repeats", "--report", f"/x/{ADOPT}/repeats/report.html"])

    def test_a_pass_runs_once(self):
        self.assertTrue(self.run_plan(make_plan(UPDATE), {(UPDATE, "first"): recorded("update-1-run-pass")}))
        self.assertEqual(self.calls, [(UPDATE, "first", 5.0)])

    def test_a_miss_runs_twice_more_with_what_is_left(self):
        with mock.patch.object(artifacts, "read_result", wraps=artifacts.read_result) as read_result:
            ok = self.run_plan(make_plan(UPDATE), {
                (UPDATE, "first"): result(UPDATE, [["09-verified"]], cost=0.25),
                (UPDATE, "repeats"): result(UPDATE, [[], []])})
        self.assertTrue(ok)
        self.assertEqual(self.calls, [(UPDATE, "first", 5.0), (UPDATE, "repeats", 4.75)])
        self.assertEqual(read_result.call_count, 2, "each call's result is read once, not rescanned")

    def test_a_file_the_agent_did_not_write_is_a_miss(self):
        """Run 51563600331 (2026-12-24): the agent stopped to ask a question, so ci-local.yml was never there."""
        path = "acme-utils/.github/workflows/ci-local.yml"
        first = result(ADOPT, [["06-pins-actions"]])
        grader = next(g for g in first["cases"][0]["arms"]["with"][0]["graders"] if g["name"] == "06-pins-actions")
        grader["explanation"] = (f'grader threw: case "adopt-poetry-library" grader focus file "{path}": '
                                 f'path "{path}" does not exist')
        plan = make_plan(ADOPT)
        self.assertTrue(self.run_plan(plan, {(ADOPT, "first"): first, (ADOPT, "repeats"): result(ADOPT, [[], []])}))
        self.assertEqual([name for _, name, _ in self.calls], ["first", "repeats"])
        summary, red, _ = self.report(plan)
        self.assertIn("A miss that didn't repeat", summary)
        self.assertFalse(red)

    def test_a_check_that_threw_for_another_reason_breaks_the_run(self):
        first = result(ADOPT, [["06-pins-actions"]])
        first["cases"][0]["arms"]["with"][0]["graders"][0]["explanation"] = "grader threw: judge call failed: 529 Overloaded"
        self.assertFalse(self.run_plan(make_plan(ADOPT), {(ADOPT, "first"): first}))

    def test_the_reserve(self):
        results = {(c, "first"): result(c, cost=0.10) for c in (UPDATE, ADOPT)}
        self.assertTrue(self.run_plan(make_plan(UPDATE, ADOPT, left=0.34), results))
        self.assertEqual(self.calls, [])
        self.assertTrue(self.run_plan(make_plan(UPDATE, ADOPT, left=0.44), results))
        self.assertEqual(self.calls, [(UPDATE, "first", 0.44)], "the longest due runs, the other is deferred")
        summary, red, _ = self.report(make_plan(UPDATE, ADOPT, left=0.44))
        self.assertIn(f"| `{ADOPT}` | 2026-12-19 | changed files | Not started |", summary)
        self.assertIn("$0.34 of the $5.00", summary)
        self.assertFalse(red)

    def test_repeats_that_do_not_fit(self):
        plan = make_plan(UPDATE, ADOPT, left=0.79)
        self.assertTrue(self.run_plan(plan, {
            (UPDATE, "first"): result(UPDATE, [["09-verified"]], cost=0.10), (ADOPT, "first"): result(ADOPT)}))
        self.assertEqual(self.calls, [(UPDATE, "first", 0.79), (ADOPT, "first", 0.69)])
        summary, red, writes = self.report(plan)
        self.assertIn("`09-verified` (1 of 1)", summary)
        self.assertIn("unconfirmed", summary)
        self.assertEqual((red, writes), (False, []))

    def test_a_call_without_a_readable_result_uses_up_its_reserve(self):
        plan = make_plan(UPDATE, ADOPT, NEW, left=1.45)
        self.assertFalse(self.run_plan(plan, {
            (UPDATE, "first"): result(UPDATE, [["09-verified"]], cost=0.10), (UPDATE, "repeats"): None,
            (ADOPT, "first"): {"cases": "x"}}))
        self.assertEqual(self.calls, [(UPDATE, "first", 1.45), (UPDATE, "repeats", 1.35), (ADOPT, "first", 0.65)],
                         "$0.30 is left, so the third case is deferred")
        summary, _, _ = self.report(plan, evals_result="failure")
        self.assertIn("| $0.80 ($0.70 assumed) |", summary)
        self.assertIn("This run cost $1.15. $0.30 of the $5.00", summary)

    def test_by_hand_the_ceiling_does_not_apply(self):
        plan = make_plan(UPDATE, left=0.0, scheduled=False)
        self.run_plan(plan, {(UPDATE, "first"): result(UPDATE, [["09-verified"]]),
                             (UPDATE, "repeats"): result(UPDATE, [[], []])}, max_cost=8)
        self.assertEqual(self.calls, [(UPDATE, "first", 8), (UPDATE, "repeats", 8)])

    def test_the_allowance_stops_the_catch_up_and_stays_green(self):
        plan = make_plan(NEW, ADOPT)
        hit_in_run = runs_of("new-3-runs-hit-allowance", NEW, [1])
        self.assertTrue(self.run_plan(plan, {(NEW, "first"): hit_in_run}))
        self.assertEqual(len(self.calls), 1)
        summary, red, writes = self.report(plan)
        self.assertIn("the Claude allowance ran out", summary)
        self.assertEqual((red, writes), (False, []))

    def test_the_allowance_in_a_judge_call(self):
        plan = make_plan(UPDATE, ADOPT)
        self.assertTrue(self.run_plan(plan, {(UPDATE, "first"): recorded("update-1-run-judge-hit-allowance")}))
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.report(plan)[1])

    def test_the_input_limit_skipped_the_judges(self):
        plan = make_plan(UPDATE, scheduled=False)
        raw = result(UPDATE, partialReason="cost_ceiling")
        raw["cases"][0]["arms"]["with"][0]["skippedPaidGraders"] = True
        self.assertTrue(self.run_plan(plan, {(UPDATE, "first"): raw}, max_cost=0.05))
        self.assertFalse(self.report(plan)[1])

    def test_broken_runs_are_red_and_the_next_case_still_runs(self):
        auth = result(UPDATE, [], partial=True, partialReason="auth_failed")
        unknown_check = result(UPDATE)
        unknown_check["cases"][0]["arms"]["with"][0]["graders"][0]["name"] = "@someone [x](https://example.com)"
        for name, raw in {
            "API error": with_error(result(UPDATE), "exit 1: API Error: 529 Overloaded"),
            "rejected token": auth,
            "case doesn't load": None,
            "not a result": {"cases": "x"},
            "unknown check": unknown_check,
        }.items():
            with self.subTest(name):
                shutil.rmtree(self.out, ignore_errors=True)
                plan = make_plan(UPDATE, ADOPT)
                self.assertFalse(self.run_plan(plan, {(UPDATE, "first"): raw, (ADOPT, "first"): result(ADOPT)}))
                self.assertEqual(len(self.calls), 2)
                summary, red, writes = self.report(plan, evals_result="failure")
                self.assertIn(f"`{UPDATE}` broke", summary)
                self.assertNotIn("@someone", summary)
                self.assertEqual((red, writes), (True, []))


class Drop(RunCase):
    def drop(self, name, case):
        """The recorded with-plugin runs of a batch, as a catch-up's first run and repeats."""
        missed = [i for i, r in enumerate(recorded_runs(name, case)) if any(not g["passed"] for g in r["graders"])]
        order = missed[:1] + [i for i in range(3) if i != missed[0]]
        plan = make_plan(case)
        self.run_plan(plan, {(case, "first"): runs_of(name, case, order[:1]),
                             (case, "repeats"): runs_of(name, case, order[1:])})
        return artifacts.read_outcomes(CHECKOUT, plan, self.out)[case]

    def test_one_miss_is_noise(self):
        seen = self.drop("github-setup-3-runs-one-miss", AUDIT)
        self.assertEqual((seen.state, seen.drop, len(seen.misses)), ("complete", {}, 2))

    def test_two_misses_of_different_checks_are_noise(self):
        seen = self.drop("github-setup-3-runs-two-different-misses", SETUP)
        self.assertEqual((seen.state, seen.drop), ("complete", {}))
        self.assertEqual(seen.misses, {"01-dry-run-first": 1, "04-secret-instructions": 1})

    def test_the_same_check_missed_twice_is_a_drop(self):
        self.assertEqual(self.drop("adopt-3-runs-same-miss-twice", ADOPT).drop, {"06-pins-actions": 2})


def recorded_runs(name, case):
    return next(c for c in recorded(name)["cases"] if c["dir"] == f"evals/{case}")["arms"]["with"]


class Report(RunCase):
    TITLE = f"Skill eval drop: {UPDATE}"

    def issue(self, login="github-actions[bot]", title=TITLE, **kw):
        return {"number": 9, "title": title, "user": {"login": login}, **kw}

    def dropped(self, **kw):
        plan = make_plan(UPDATE, **kw)
        miss = ["09-verified"]
        self.run_plan(plan, {(UPDATE, "first"): result(UPDATE, [miss]), (UPDATE, "repeats"): result(UPDATE, [miss, []])})
        return plan

    def test_a_drop_opens_an_issue(self):
        plan = self.dropped()
        # Someone else's issue, and a pull request, with the same title don't count.
        summary, red, writes = self.report(plan, issues=[self.issue(login="stranger"), self.issue(pull_request={})])
        (endpoint, data), = writes
        self.assertEqual(endpoint, "repos/example/demo/issues")
        self.assertEqual((data["title"], data["labels"], data["assignees"]), (self.TITLE, ["needs-triage"], ["example"]))
        for text in ("`09-verified` failed in 2 of 3 runs", "https://github.com/example/demo/actions/runs/77",
                     f"https://github.com/example/demo/commit/{'b' * 40}",
                     f"https://github.com/example/demo/compare/{'a' * 40}...{'c' * 40}"):
            self.assertIn(text, data["body"])
        self.assertIn("**Drop**", summary)
        self.assertFalse(red)

    def test_a_drop_with_no_record_has_no_comparison(self):
        _, _, writes = self.report(self.dropped(record=None))
        self.assertNotIn("/compare/", writes[0][1]["body"])

    def test_a_drop_comments_on_the_open_issue(self):
        plan = self.dropped()
        for login in ("github-actions[bot]", "example"):
            _, _, writes = self.report(plan, issues=[self.issue(login=login)])
            self.assertEqual([w[0] for w in writes], ["repos/example/demo/issues/9/comments"])
            self.assertIn("`09-verified` failed in 2 of 3 runs", writes[0][1]["body"])

    def test_a_recovery_comments_on_the_open_issue(self):
        plan = make_plan(UPDATE)
        self.run_plan(plan, {(UPDATE, "first"): result(UPDATE)})
        _, _, writes = self.report(plan, issues=[self.issue()])
        self.assertEqual([w[0] for w in writes], ["repos/example/demo/issues/9/comments"])
        self.assertIn("without a drop", writes[0][1]["body"])
        self.assertEqual(self.report(plan)[2], [], "and nothing if no issue is open")

    def two_drops(self):
        plan, miss = make_plan(UPDATE, ADOPT), {UPDATE: ["09-verified"], ADOPT: ["06-pins-actions"]}
        self.run_plan(plan, {(c, part_): result(c, [m] * n) for c, m in miss.items()
                             for part_, n in artifacts.RUNS.items()})
        return plan

    def test_open_issues_is_fetched_once_across_multiple_completed_cases(self):
        plan = self.two_drops()
        _, _, writes = self.report(plan)
        self.assertEqual(self.issue_fetches, 1)
        self.assertEqual(len(writes), 2)
        self.assertEqual(self.saved(), [UPDATE, ADOPT])

    def test_update_issue_tracks_created_issue_in_memory(self):
        plan = self.dropped()
        seen = artifacts.read_outcomes(CHECKOUT, plan, self.out)[UPDATE]
        issues, calls = {}, []

        def gh(*args, data=None):
            calls.append((args[0], data))
            return {"number": 42} if args[0].endswith("/issues") else {}

        report.update_issue(plan["due"][0], seen, plan, ENV, issues=issues, call=gh)
        self.assertEqual(issues, {self.TITLE: 42})
        report.update_issue(plan["due"][0], seen, plan, ENV, issues=issues, call=gh)
        self.assertEqual([c[0] for c in calls], ["repos/example/demo/issues", "repos/example/demo/issues/42/comments"])

    def test_reported_path_writes_without_touching_cwd(self):
        plan = make_plan(UPDATE)
        self.run_plan(plan, {(UPDATE, "first"): result(UPDATE)})
        cwd = self.tmp / "clean-cwd"
        cwd.mkdir()
        target = self.tmp / "out" / "custom-reported.json"
        prev = os.getcwd()
        os.chdir(cwd)
        self.addCleanup(os.chdir, prev)
        seen = artifacts.read_outcomes(CHECKOUT, plan, self.out)
        with contextlib.redirect_stdout(io.StringIO()):
            failed = report.report_cases(plan, seen, set(), ENV, target, call=lambda *a, data=None: [[]])
        self.assertEqual(failed, [])
        self.assertEqual(json.loads(target.read_text()), [UPDATE])
        self.assertFalse((cwd / artifacts.REPORTED_FILE).exists())

    def test_a_failed_github_call_does_not_lose_the_other_cases(self):
        plan = self.two_drops()
        _, _, writes = self.report(plan, fails=lambda data: data and UPDATE in data.get("title", ""))
        self.assertEqual([w[1]["title"] for w in writes], [f"Skill eval drop: {ADOPT}"])
        self.assertEqual((self.unreported, self.saved()), ([UPDATE], [ADOPT]))

    def test_when_github_is_down_nothing_counts_as_reported(self):
        self.report(self.two_drops(), fails=lambda data: True)
        self.assertEqual((self.unreported, self.saved()), ([UPDATE, ADOPT], None))

    def test_the_report_job_run_again_reports_only_the_rest(self):
        _, _, writes = self.report(self.two_drops(), issues=[self.issue()], earlier=[UPDATE])
        self.assertEqual([w[1].get("title") for w in writes], [f"Skill eval drop: {ADOPT}"])
        self.assertEqual((self.unreported, self.saved()), ([], [ADOPT]))

    def test_an_incomplete_case_is_not_reported(self):
        plan = make_plan(UPDATE)
        self.run_plan(plan, {(UPDATE, "first"): recorded("update-1-run-judge-hit-allowance")})
        self.report(plan)
        self.assertEqual(self.issue_fetches, 0)
        self.assertEqual((self.unreported, self.saved()), ([], None))

    def test_the_command_is_red_and_says_so_when_a_case_was_not_reported(self):
        plan = self.two_drops()
        summary = self.tmp / "summary.md"
        self.reported = self.tmp / "reported.json"
        for fails, code in ((False, 0), (True, 1)):
            summary.write_text("")

            def gh(*args, data=None, fails=fails):
                if fails:
                    raise subprocess.CalledProcessError(1, "gh")
                return [[]] if data is None else {}

            argv = ["report", "--results", str(self.out), "--evals-result", "success",
                    "--earlier", str(self.tmp / "none")]
            self.reported.unlink(missing_ok=True)
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli.main(
                    argv=argv,
                    stdin=io.StringIO(json.dumps(plan)),
                    env={**ENV, "GITHUB_STEP_SUMMARY": str(summary)},
                    gh_call=gh,
                    now=NOW,
                    reported_path=self.reported,
                )
            self.assertEqual(rc, code)
            self.assertIn("**Drop**", summary.read_text())
            self.assertEqual("couldn't be reported" in summary.read_text(), fails)
            self.assertEqual(self.saved(), None if fails else [UPDATE, ADOPT])

    def test_judge_and_agent_text_never_reaches_github(self):
        plan = make_plan(UPDATE)
        miss = [["09-verified"]]
        raws = [result(UPDATE, miss), result(UPDATE, miss * 2)]
        for raw in raws:
            for run in raw["cases"][0]["arms"]["with"]:
                for g in run["graders"]:
                    g["explanation"] = "INJECTED"
        self.run_plan(plan, {(UPDATE, "first"): raws[0], (UPDATE, "repeats"): raws[1]})
        summary, _, writes = self.report(plan)
        self.assertEqual(len(writes), 1)
        self.assertNotIn("INJECTED", summary + json.dumps(writes))

    def test_due_for_7_and_for_8_days(self):
        self.out.mkdir()
        self.assertFalse(self.report(make_plan(UPDATE, days=7))[1])
        summary, red, _ = self.report(make_plan(UPDATE, days=8))
        self.assertTrue(red)
        self.assertIn("more than 7 days", summary)

    def test_a_case_that_completed_is_not_overdue(self):
        plan = make_plan(UPDATE, days=30)
        self.run_plan(plan, {(UPDATE, "first"): result(UPDATE)})
        self.assertFalse(self.report(plan)[1])

    def test_a_failed_job_is_red_and_nothing_due_is_green(self):
        self.out.mkdir()
        self.assertTrue(self.report(make_plan(UPDATE), evals_result="failure")[1])  # e.g. the sandbox preflight
        summary, red, _ = self.report(make_plan(), evals_result="skipped")
        self.assertIn("Nothing was due", summary)
        self.assertFalse(red)


if __name__ == "__main__":
    unittest.main()
