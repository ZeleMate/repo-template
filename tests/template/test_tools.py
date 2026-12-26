"""Development tools and the independently distributed plugin must agree."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def version(value):
    return tuple(map(int, value.split(".")))


class Tools(unittest.TestCase):
    def test_pins(self):
        pins = json.loads((ROOT / "scripts/dev-tools.json").read_text())
        for tool in ("copier", "pre-commit", "pyyaml"):
            self.assertRegex(pins[tool], r"^\d+\.\d+\.\d+$")
        for path in (
            "repo-new/SKILL.md",
            "repo-adopt/SKILL.md",
            "repo-template-update/SKILL.md",
            "repo-template-update/scripts/compare-update.sh",
        ):
            with self.subTest(path=path):
                text = (ROOT / "skills" / path).read_text()
                commands = re.findall(r"\buvx .*?copier\S*", text)
                self.assertEqual(
                    set(commands), {f'uvx --no-build --exclude-newer "7 days" copier@{pins["copier"]}'}
                )

        # Installed skills work independently of the template development checkout.
        for script in ("repo-new/scripts/verify-generated.sh", "repo-template-maintain/scripts/list-pins.sh"):
            with self.subTest(script=script):
                text = (ROOT / "skills" / script).read_text()
                self.assertIn(f"--from pyyaml=={pins['pyyaml']} python", text)

        project = (ROOT / "template/.copier/pyproject.toml.jinja").read_text()
        floor = re.search(r'"copier>=([\d.]+)"', project)[1]
        minimum = re.search(r'_min_copier_version: *"([\d.]+)"', (ROOT / "copier.yml").read_text())[1]
        self.assertLessEqual(version(minimum), version(floor))
        self.assertLessEqual(version(floor), version(pins["copier"]))

    def test_eval_scaffolds_run_the_pinned_copier(self):
        # They run outside the eval sandbox, next to the process that holds the Claude token.
        for script in (ROOT / "evals").glob("*/*/place-files.sh"):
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
