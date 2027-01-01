"""Development tools and the independently distributed plugin must agree."""

import re
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/repo-template-maintain/scripts"))
import action_pins


class Tools(unittest.TestCase):
    def test_pins(self):
        dev_tools = action_pins.discover_dev_tools(ROOT)
        for tool in ("copier", "pre-commit", "pyyaml"):
            self.assertRegex(dev_tools[tool], r"^\d+\.\d+\.\d+$")

        copier = action_pins.discover_copier_pins(ROOT)
        self.assertEqual(copier.dev_tools_version, dev_tools["copier"])
        expected_skill_files = {
            Path("skills/repo-new/SKILL.md"),
            Path("skills/repo-adopt/SKILL.md"),
            Path("skills/repo-template-update/SKILL.md"),
            Path("skills/repo-template-update/scripts/compare-update.sh"),
        }
        commands_by_file: dict[Path, set[str]] = defaultdict(set)
        for pin in copier.skill_pins:
            commands_by_file[pin.path].add(pin.command)
        self.assertEqual(set(commands_by_file), expected_skill_files)
        expected_command = f'uvx --no-build --exclude-newer "7 days" copier@{copier.dev_tools_version}'
        for path in sorted(expected_skill_files):
            with self.subTest(path=str(path)):
                self.assertEqual(commands_by_file[path], {expected_command})

        # Installed skills work independently of the template development checkout.
        verify_script = (ROOT / "skills/repo-new/scripts/verify-generated.sh").read_text()
        self.assertIn(f"--from pyyaml=={dev_tools['pyyaml']} python", verify_script)
        list_pins_script = (ROOT / "skills/repo-template-maintain/scripts/list-pins.sh").read_text()
        self.assertNotIn("pyyaml", list_pins_script)

        self.assertIsNotNone(copier.min_version)
        self.assertIsNotNone(copier.floor)
        self.assertIsNotNone(copier.dev_tools_version)
        self.assertLessEqual(action_pins.compare_versions(copier.min_version, copier.floor), 0)
        self.assertLessEqual(action_pins.compare_versions(copier.floor, copier.dev_tools_version), 0)

    def test_eval_scaffolds_run_the_pinned_copier(self):
        # They run outside the eval sandbox, next to the process that holds the Claude token.
        scaffolds = sorted((ROOT / "evals").glob("*/*/place-files.sh"))
        libs = sorted((ROOT / "evals/lib").glob("*.sh"))
        self.assertTrue(scaffolds, "expected at least one eval place-files.sh")
        self.assertTrue(libs, "expected at least one evals/lib/*.sh")
        for script in (*scaffolds, *libs):
            with self.subTest(script=script):
                self.assertNotRegex(script.read_text(), r"(?m)^[^#\n]*\buvx\b")

    def test_evals_get_no_github_token(self):
        workflow = (ROOT / ".github/workflows/skill-evals.yml").read_text()
        for step in re.split(r"\n      - ", workflow):
            if "secrets.CLAUDE_CODE_OAUTH_TOKEN }}" in step:
                self.assertNotIn("github.token", step)
        self.assertIn("env -u GH_TOKEN -u GITHUB_TOKEN claude", (ROOT / "scripts/run-evals.sh").read_text())


if __name__ == "__main__":
    unittest.main()
