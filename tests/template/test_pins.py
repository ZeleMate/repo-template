"""Offline checks for raw template workflows, local calls and central pin updates."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/repo-template-maintain/scripts"
sys.path.insert(0, str(SCRIPTS))
import action_pins as pins

SHA = "a" * 40
OTHER = "b" * 40
ACTION = f"actions/checkout@{SHA}  # v1.2.3"
CENTRAL = "fork-name/ci.tools/.github/workflows/test_2.yml"


class Pins(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = (
            self.root
            / "template/.github/workflows/[% if agentic %]test.yml[% endif %].jinja"
        )
        self.path.parent.mkdir(parents=True)
        self.content = (
            f"  uses: {CENTRAL}@{SHA}  # v1.2.3\n"
            f"  - uses: '{CENTRAL}@{SHA}' # v1.2.3\n"
            f"  - uses: {ACTION}\n"
            "  uses: $/.github/workflows/ci-local.yml\n"
            "  - uses: ./local/action\n"
            "  # uses: example/disabled@main\n"
        )
        self.path.write_text(self.content)

    def cli(self, *args, success=True):
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "action_pins.py"), *args],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        return (result.stdout if success else result.stderr).strip()

    def test_inventory(self):
        workflow = self.root / ".github/workflows/ci.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text(f"- uses: {ACTION}\n")
        self.assertEqual(self.cli("central", "--repo"), "fork-name/ci.tools")
        self.assertEqual(self.cli("central", "--tag"), "v1.2.3")
        self.assertEqual(self.cli("central", "--sha"), SHA)
        self.assertEqual(
            self.cli("list").splitlines(),
            ["actions/checkout v1.2.3 2", f"{CENTRAL} v1.2.3 1"],
        )
        self.assertEqual(
            self.cli("verify").splitlines(),
            [f"actions/checkout {SHA} v1.2.3", f"fork-name/ci.tools {SHA} v1.2.3"],
        )

    def test_bad_refs_are_reported_with_location(self):
        for value in (
            "actions/checkout@main",
            "actions/checkout@v1",
            "actions/checkout",
            f"actions/checkout@{SHA}",
            ACTION[:-2],
            ACTION.replace(SHA, SHA[:-1]),
            ACTION.replace(SHA, SHA + "a"),
            '"actions/checkout@main"',
            "",
        ):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "ci.yml:2:"),
            ):
                list(pins.parse(Path("ci.yml"), f"# ignored\n  - uses: {value}\n"))
        with self.assertRaises(ValueError):
            list(pins.parse(Path("ci.yml"), "- {uses: example/action@main}"))

    def test_rewrite_preserves_unrelated_pins_and_formatting(self):
        self.cli("rewrite", OTHER, "v2.0.1")
        expected = self.content.replace(SHA, OTHER, 2).replace("v1.2.3", "v2.0.1", 2)
        self.assertEqual(self.path.read_text(), expected)
        self.assertEqual(self.cli("central", "--sha"), OTHER)

    def test_inconsistent_calls_and_bad_input_prevent_writes(self):
        for text in (
            self.content.replace(SHA, OTHER, 1),
            self.content.replace("fork-name", "other", 1),
            self.content + "uses: example/action@v2\n",
        ):
            self.path.write_text(text)
            self.cli("rewrite", OTHER, "v2.0.0", success=False)
            self.assertEqual(self.path.read_text(), text)


if __name__ == "__main__":
    unittest.main()
