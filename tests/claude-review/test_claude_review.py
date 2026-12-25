#!/usr/bin/env python3
"""Offline tests for the scripts inside .github/workflows/claude-review.yml and its copy in template/.

    python3 tests/claude-review/test_claude_review.py

The scripts are inline so that a PR can't supply the code that checks its own review. These tests take
them out of the workflow file and run them as the job does. No test calls Claude or GitHub: the session
log is written here, and gh is a stub that prints comment ids.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "claude-review.yml"
TEMPLATE = (WORKFLOWS.parents[1] / "template" / ".github" / "workflows"
            / "[% if 'claude' in ai_reviewers %]claude-review.yml[% endif %]")


def script(step, workflow=WORKFLOW):
    """The run: block of the step with this name."""
    body = workflow.read_text(encoding="utf-8").split(f"- name: {step}\n", 1)[1]
    block = re.search(r"^        run: \|\n((?:          .*\n|\n)+)", body, re.M)
    return textwrap.dedent(block[1])


SPLIT = script("Split the diff into readable parts")
CHECK = script("Check that the review is complete")


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / ".review" / "diff").mkdir(parents=True)
        self.log = self.dir / "log.json"
        self.summary = self.dir / "summary.md"

    def run_script(self, text, **env):
        return subprocess.run([sys.executable, "-I", "-c", text], cwd=self.dir, capture_output=True, text=True,
                              env={**os.environ, "GITHUB_STEP_SUMMARY": str(self.summary), **env})

    def split(self, diff):
        """Split `diff`; the step's outputs and the text of each part."""
        (self.dir / "pr.diff").write_text(diff, encoding="utf-8")
        output = self.dir / "output"
        output.unlink(missing_ok=True)
        done = self.run_script(SPLIT, RUNNER_TEMP=str(self.dir), GITHUB_OUTPUT=str(output))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.out = dict(line.split("=", 1) for line in output.read_text().splitlines())
        paths = sorted((self.dir / ".review" / "diff").iterdir())
        self.assertEqual(len(paths), int(self.out["parts"]))
        self.assertEqual(paths[-1].name, self.out["last"])
        self.parts = [p.read_text(encoding="utf-8") for p in paths]
        return self.parts

    def check(self, messages, comments="1\n"):
        """Run the last step on this session log; its exit code and output."""
        if messages is not None:
            self.log.write_text(json.dumps(messages))
        bin_dir = self.dir / "bin"
        bin_dir.mkdir(exist_ok=True)
        gh = bin_dir / "gh"
        gh.write_text(f"#!/bin/sh\nprintf '{comments}'\n")
        gh.chmod(0o755)
        done = self.run_script(CHECK, PATH=f"{bin_dir}:{os.environ['PATH']}", EXECUTION_FILE=str(self.log),
                               PARTS=self.out["parts"], MARKER=self.out["marker"], STARTED=self.out["started"],
                               GITHUB_REPOSITORY="example/demo", PR="7")
        return done.returncode, done.stdout + done.stderr


def big_diff(lines=3000):
    added = "".join(f"+line {n} of the new file\n" for n in range(1, lines + 1))
    return ("diff --git a/docs/big.md b/docs/big.md\nnew file mode 100644\n--- /dev/null\n+++ b/docs/big.md\n"
            f"@@ -0,0 +1,{lines} @@\n{added}")


def read(n, text, **result):
    """The two messages of one Read call."""
    return [{"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": f"t{n}", "name": "Read", "input": {}}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"t{n}", "content": text, **result}]}}]


DONE = [{"type": "result", "subtype": "success", "is_error": False}]


class Copies(unittest.TestCase):
    def test_generated_repos_get_the_same_scripts_and_limits(self):
        for step in ("Fetch the PR as data", "Split the diff into readable parts", "Post the summary",
                     "Check that the review is complete"):
            self.assertEqual(script(step), script(step, TEMPLATE), step)
        ours, theirs = (re.search(r"claude_args: \|\n((?: {12}.*\n)+)", f.read_text(encoding="utf-8"))[1]
                        for f in (WORKFLOW, TEMPLATE))
        self.assertEqual(ours, theirs)

    def test_claude_reads_the_workspace_only(self):
        # A bare Read, Glob or Grep allows the whole disk, and what Claude reads can end up in a comment.
        text = WORKFLOW.read_text(encoding="utf-8")
        allowed = re.search(r'--allowedTools "(.*)"', text)[1].split(",")
        self.assertEqual(sorted(allowed), ["Edit(./.review/comment.md)", "Read(./**)",
                                           "mcp__github_inline_comment__create_inline_comment"])
        self.assertIn("Read(./.git/**)", re.search(r'--disallowedTools "(.*)"', text)[1].split(","))


class Split(ReviewTest):
    def test_a_large_diff_is_whole_and_each_part_fits_one_read(self):
        diff = big_diff()
        parts = self.split(diff)
        self.assertGreater(len(parts), 1)
        for part in parts:
            lines = part.splitlines()
            self.assertLess(len(part.encode()), 25_000)
            self.assertLess(len(lines), 2_000)
            self.assertIn("=== BEGIN part ", lines[0])
            self.assertIn("=== END part ", lines[-1])
        body = [line for part in parts for line in part.splitlines()[1:-1] if not line.startswith("(continues ")]
        self.assertEqual("\n".join(body) + "\n", diff)

    def test_a_continued_part_names_the_file_and_line(self):
        second = self.split(big_diff())[1].splitlines()
        line = int(re.search(r"^\(continues diff --git a/docs/big\.md .*: (\d+)\)$", second[1])[1])
        self.assertEqual(second[2], f"+line {line} of the new file")

    def test_a_line_too_long_for_read_is_wrapped(self):
        parts = self.split("diff --git a/x b/x\n@@ -0,0 +1 @@\n+" + "é" * 30_000 + "\n")
        self.assertTrue(all(len(line) < 2_000 for part in parts for line in part.splitlines()))
        self.assertEqual(sum(part.count("é") for part in parts), 30_000)


class Check(ReviewTest):
    def setUp(self):
        super().setUp()
        self.split(big_diff())

    def all_read(self):
        return [m for n, part in enumerate(self.parts) for m in read(n, part)]

    def assert_fails(self, messages, text, **kw):
        code, output = self.check(messages, **kw)
        self.assertEqual(code, 1, output)
        self.assertIn(text, output)
        self.assertIn("::error title=Claude review incomplete::", output)
        self.assertIn("Claude review incomplete", self.summary.read_text())

    def test_every_part_read_and_a_summary_posted_passes(self):
        code, output = self.check(self.all_read() + DONE)
        self.assertEqual(code, 0, output)

    def test_an_unread_part_fails(self):
        self.assert_fails(self.all_read()[:-2] + DONE, f"did not read diff part(s) {len(self.parts)} of")

    def test_a_truncated_part_fails(self):
        self.assert_fails(read("x", self.parts[0][:2_000]) + self.all_read()[2:] + DONE, "did not read diff part(s) 1 of")

    def test_a_denied_read_fails(self):
        self.assert_fails(read("x", self.parts[0], is_error=True) + self.all_read()[2:] + DONE,
                          "did not read diff part(s) 1 of")

    def test_a_part_read_by_a_subagent_fails(self):
        mine, theirs = self.all_read()[2:], read("x", self.parts[0])
        self.assert_fails([{**m, "parent_tool_use_id": "task"} for m in theirs] + mine + DONE,
                          "did not read diff part(s) 1 of")

    def test_no_summary_fails(self):
        self.assert_fails(self.all_read() + DONE, "no summary comment was posted", comments="")

    def test_a_usage_limit_fails_and_is_named(self):
        limit = {"type": "rate_limit_event", "rate_limit_info": {
            "status": "rejected", "rateLimitType": "five_hour", "resetsAt": 1_800_000_000}}
        self.assert_fails([limit, {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429}],
                          "usage_limit_reached, five_hour, resets 2027-01-15 08:00 UTC, http_429")

    def test_a_cut_off_session_fails(self):
        self.assert_fails(self.all_read(), "Claude stopped with an error")

    def test_no_session_log_fails(self):
        self.assert_fails(None, "stopped before Claude started")


if __name__ == "__main__":
    unittest.main()
