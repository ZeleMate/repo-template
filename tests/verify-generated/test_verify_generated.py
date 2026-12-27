"""Exercise the plugin entry point with real Git and local stand-ins for central tools."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

VERIFY = Path(__file__).resolve().parents[2] / "skills/repo-new/scripts/verify-generated.sh"


class VerifyGenerated(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / 'a repo $(touch expanded) with "quotes"'
        workflows = self.repo / ".github/workflows"
        workflows.mkdir(parents=True)
        self.ci = workflows / "ci.yml"
        self.ci.write_text(
            "jobs:\n  repo-lint:\n"
            f"    uses: example/fork/.github/workflows/repo-lint.yml@{'a' * 40}\n"
            "  security: {with: {sast: false}}\n"
        )
        (workflows / "security.yml").write_text("jobs: {security: {with: {sast: false}}}\n")
        self.answers = self.repo / ".copier-answers.yml"
        self.answers.write_text("languages: []\n")
        self.profiles = self.repo / ".github/language-profiles.json"
        central = self.root / "central tools"
        config = central / ".github/workflows/repo-lint.yml"
        config.parent.mkdir(parents=True)
        config.write_text("on: {workflow_call: {inputs: {skip-hooks: {default: hook-a}}}}\n")

        tools = self.root / "bin"
        tools.mkdir()
        # Real uvx supplies PyYAML. No hook installs, network scans or language tools.
        for tool in ("actionlint", "zizmor", "osv-scanner"):
            (tools / tool).symlink_to("/usr/bin/true")
        uv = tools / "uv"
        uv.write_text(
            "#!/bin/sh\n"
            'case "$*" in\n'
            '  *pre-commit*) test "$SKIP" = hook-a && git ls-files > "$SEEN" ;;\n'
            "  *check_merge_gate.py*) exit 0 ;;\n"
            '  *semgrep*) echo "$*" >> "$SCANNED" ;;\n'
            "  *) exit 99 ;;\n"
            "esac\n"
        )
        uv.chmod(0o755)
        self.env = dict(
            os.environ,
            PATH=f"{tools}:{os.environ['PATH']}",
            CENTRAL_DIR=str(central),
            SEEN=str(self.root / "seen"),
            SCANNED=str(self.root / "scanned"),
        )

    def verify(self, expected, *messages, cwd=None):
        result = subprocess.run(
            ["bash", VERIFY, self.repo],
            cwd=cwd or self.root,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, expected, result.stdout)
        for message in messages:
            self.assertIn(message, result.stdout)
        self.assertEqual("ALL CHECKS PASSED" in result.stdout, expected == 0, result.stdout)
        self.assertNotIn("Traceback", result.stdout)
        self.assertFalse((self.root / "expanded").exists())
        self.assertFalse((self.repo / "expanded").exists())

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo)

    def test_missing_answers_is_a_usage_error(self):
        self.answers.unlink()
        self.verify(2, "No .copier-answers.yml")

    @unittest.skipUnless(shutil.which("actionlint"), "actionlint is not installed")
    def test_actionlint_paths_match_repo_relative_config_through_a_symlink(self):
        alias = self.root / "alias"
        alias.symlink_to(self.repo, target_is_directory=True)
        self.env["PWD"] = str(alias)
        (self.root / "bin/actionlint").unlink()
        config = VERIFY.parents[3] / "template/.github/actionlint.yaml"
        shutil.copyfile(config, self.repo / ".github/actionlint.yaml")
        (self.ci.parent / "security.yml").unlink()
        self.ci.write_text(
            "on: push\njobs:\n  repo-lint:\n"
            f"    uses: example/fork/.github/workflows/repo-lint.yml@{'a' * 40}\n"
            "  security:\n    uses: $/.github/workflows/scan.yml\n    with: {sast: false}\n"
        )
        self.verify(0, "ok   actionlint", cwd=alias)
        (self.ci.parent / "extra.yaml").write_text(self.ci.read_text() + "bogus_key: true\n")
        self.verify(1, "FAIL actionlint", "bogus_key", cwd=alias)

    def test_only_an_explicit_empty_list_is_a_baseline(self):
        self.verify(0, "a baseline repo")
        for value in ("[", "null", "''", "{}", "[null]", "[one, one]"):
            with self.subTest(value=value):
                self.answers.write_text(f"languages: {value}\n")
                self.verify(1, "FAIL Copier answers")
        self.answers.write_text("agentic: true\n")
        self.verify(1, "FAIL Copier answers")

    def test_profile_errors_do_not_hide_independent_failures(self):
        self.answers.write_text("languages: [one]\n")
        (self.repo / "NOTES.md").write_text("[[ project_name ]]\n")
        (self.repo / ".github/settings-requirements.json").write_text("{")
        self.verify(1, "FAIL language profiles", "FAIL json valid", "FAIL no unrendered template tags")

    def test_invalid_second_profile_prevents_all_language_commands(self):
        self.answers.write_text("languages: [one, two]\n")
        first = {
            "id": "one",
            "dir": ".",
            "toolchain": "sh",
            "checks": [{"name": "first", "run": "touch ran"}],
        }
        for change in (
            {"id": "other"},
            {"dir": ".."},
            {"dir": "missing"},
            {"checks": []},
            {"checks": [{"name": "bad", "run": " "}]},
            {"toolchain": None},
        ):
            with self.subTest(change=change):
                second = {**first, "id": "two", **change}
                self.profiles.write_text(json.dumps({"languages": [first, second]}))
                self.verify(1, "FAIL language profiles")
                self.assertFalse((self.repo / "ran").exists())

    def test_commands_run_in_order_and_failures_survive_later_success(self):
        self.answers.write_text("languages: [one, two, three]\n")
        (self.repo / "one").mkdir()
        (self.repo / "two").mkdir()
        self.profiles.write_text(
            json.dumps(
                {
                    "languages": [
                        {
                            "id": "one",
                            "dir": "one",
                            "toolchain": "sh",
                            "checks": [
                                {"name": "fail", "run": "echo expected-error >&2; exit 7"},
                                {"name": "optional", "tool": "missing-check-tool", "run": "exit 1"},
                                {"name": "next", "run": "printf first > result"},
                            ],
                        },
                        {
                            "id": "two",
                            "dir": "two",
                            "toolchain": "sh",
                            "checks": [
                                {"name": "last", "run": "cat ../one/result > result"},
                            ],
                        },
                        {
                            "id": "three",
                            "dir": ".",
                            "toolchain": "missing-toolchain",
                            "checks": [{"name": "unused", "run": "exit 1"}],
                        },
                    ]
                }
            )
        )
        self.verify(
            1,
            "FAIL fail:",
            "expected-error",
            "skip optional",
            "ok   last:",
            "skip (missing-toolchain not installed)",
        )
        self.assertEqual((self.repo / "two/result").read_text(), "first")

    def one_check(self, run):
        self.answers.write_text("languages: [one]\n")
        profile = {"id": "one", "dir": ".", "toolchain": "sh", "checks": [{"name": "probe", "run": run}]}
        self.profiles.write_text(json.dumps({"languages": [profile]}))

    def test_results_appear_while_later_checks_run(self):
        # A caller that times out must still see what passed. The check waits for the reader below.
        go = self.root / "go"
        self.one_check(f"for i in $(seq 100); do test -e '{go}' && exit 0; sleep 0.1; done; exit 1")
        with subprocess.Popen(
            ["bash", VERIFY, self.repo], env=self.env, stdout=subprocess.PIPE, text=True
        ) as process:
            for line in process.stdout:
                if line.startswith("==> one"):
                    go.touch()
            self.assertEqual(process.wait(), 0)

    def test_checks_run_with_the_callers_path(self):
        # uvx puts its own Python first on PATH. A repo's checks must not pass or fail because of it.
        self.one_check(f'test "$PATH" = "{self.env["PATH"]}"')
        self.verify(0, "ok   probe")

    def test_tools_see_the_real_path_when_the_caller_came_through_a_symlink(self):
        link = self.root / "link"
        link.symlink_to(self.repo)
        actionlint = self.root / "bin/actionlint"
        actionlint.unlink()  # a link to /usr/bin/true
        actionlint.write_text('#!/bin/sh\necho "PWD is $PWD"\ntest "$PWD" = "$(pwd -P)"\n')
        actionlint.chmod(0o755)
        result = subprocess.run(
            ["bash", VERIFY, "."],
            cwd=link,
            env=dict(self.env, PWD=str(link)),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertIn("ok   actionlint", result.stdout)

    def test_hooks_see_untracked_files_and_leave_partial_staging_intact(self):
        self.git("init", "-q")
        self.git("add", ".copier-answers.yml")
        staged = self.git("diff", "--cached")
        self.answers.write_text("languages: []\nagentic: false\n")
        self.verify(0, "ok   pre-commit hooks")
        self.assertIn(".github/workflows/ci.yml", (self.root / "seen").read_text())
        self.assertEqual(self.git("diff", "--cached"), staged)

    def test_never_stage_or_run_hooks_in_an_enclosing_repo(self):
        self.git("-C", str(self.root), "init", "-q")
        self.verify(0, "skip pre-commit")
        self.assertFalse((self.root / "seen").exists())
        self.assertEqual(self.git("ls-files"), b"")

    def test_broken_git_metadata_is_not_a_fresh_copy(self):
        (self.repo / ".git").write_text("gitdir: missing\n")
        self.verify(1, "FAIL pre-commit hooks")

    def test_commented_pin_does_not_count(self):
        self.ci.write_text(
            f"# uses: example/fork/.github/workflows/repo-lint.yml@{'b' * 40}\n"
            "jobs: {repo-lint: {uses: example/fork/.github/workflows/repo-lint.yml@main}}\n"
        )
        self.verify(1, "FAIL central workflow pin")

    def test_scanning_enabled_in_ci_uses_project_rules_even_when_weekly_is_off(self):
        (self.repo / ".semgrep").mkdir()
        self.ci.write_text(self.ci.read_text().replace("sast: false", "sast: true"))
        self.verify(0, "ok   semgrep")
        self.assertIn("--config p/default --config .semgrep", (self.root / "scanned").read_text())

    def test_unreadable_scan_setting_is_not_a_skip(self):
        self.ci.write_text(self.ci.read_text().replace("sast: false", "sast: []"))
        self.verify(1, "FAIL semgrep configuration")

    def test_a_failed_search_is_not_a_clean_repo(self):
        grep = self.root / "bin/grep"
        grep.write_text("#!/bin/sh\nexit 2\n")
        grep.chmod(0o755)
        self.verify(1, "FAIL no unrendered template tags", "grep exited 2")


if __name__ == "__main__":
    unittest.main()
