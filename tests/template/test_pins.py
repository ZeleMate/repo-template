"""Offline checks for template pin discovery, reporting, verification, and central-pin updates."""

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "skills/repo-template-maintain/scripts"
sys.path.insert(0, str(SCRIPTS))
import action_pins as pins

SHA = "a" * 40
OTHER = "b" * 40
TAG_OBJ_SHA = "c" * 40
ACTION = f"actions/checkout@{SHA}  # v1.2.3"
CENTRAL = "fork-name/ci.tools/.github/workflows/test_2.yml"


class FakeUpstreamLookup:
    """In-memory upstream lookup adapter with zero network access."""

    def __init__(
        self,
        *,
        auth_error: str | None = None,
        commits: dict[tuple[str, str], str | None | Exception] | None = None,
        tag_commits: dict[tuple[str, str], str | None | Exception] | None = None,
        remote_tag_refs: dict[tuple[str, str], list[tuple[str, str]] | Exception] | None = None,
        github_releases: dict[str, str] | None = None,
        pypi_versions: dict[str, str] | None = None,
        npm_versions: dict[str, str] | None = None,
        go_minor: str = "?",
    ) -> None:
        self.auth_error = auth_error
        self.commits = commits or {}
        self.tag_commits = tag_commits or {}
        self.remote_tag_refs = remote_tag_refs or {}
        self.github_releases = github_releases or {}
        self.pypi_versions = pypi_versions or {}
        self.npm_versions = npm_versions or {}
        self.go_minor = go_minor
        self.calls: list[tuple[str, ...]] = []

    def check_github_auth(self) -> None:
        self.calls.append(("check_github_auth",))
        if self.auth_error:
            raise pins.UpstreamLookupError(self.auth_error)

    def resolve_commit(self, repo: str, sha: str) -> str | None:
        self.calls.append(("resolve_commit", repo, sha))
        outcome = self.commits.get((repo, sha))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def resolve_tag_commit(self, repo: str, tag: str) -> str | None:
        self.calls.append(("resolve_tag_commit", repo, tag))
        outcome = self.tag_commits.get((repo, tag))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def list_remote_tag_refs(self, repo: str, tag: str) -> list[tuple[str, str]]:
        self.calls.append(("list_remote_tag_refs", repo, tag))
        outcome = self.remote_tag_refs.get((repo, tag), [])
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def latest_github_release(self, repo: str) -> str:
        self.calls.append(("latest_github_release", repo))
        return self.github_releases.get(repo, "?")

    def latest_pypi_version(self, package: str) -> str:
        self.calls.append(("latest_pypi_version", package))
        return self.pypi_versions.get(package, "?")

    def latest_npm_version(self, package: str) -> str:
        self.calls.append(("latest_npm_version", package))
        return self.npm_versions.get(package, "?")

    def latest_go_minor(self) -> str:
        self.calls.append(("latest_go_minor",))
        return self.go_minor


def write_synthetic_template(root: Path) -> Path:
    """Create a complete synthetic template checkout covering all 8 pin categories."""
    workflow = root / "template/.github/workflows/[% if agentic %]test.yml[% endif %].jinja"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow_content = (
        f"  uses: {CENTRAL}@{SHA}  # v1.2.3\n"
        f"  - uses: '{CENTRAL}@{SHA}' # v1.2.3\n"
        f"  - uses: {ACTION}\n"
        "  uses: $/.github/workflows/ci-local.yml\n"
        "  - uses: ./local/action\n"
        "  # uses: example/disabled@main\n"
    )
    workflow.write_text(workflow_content, encoding="utf-8")

    ci_yml = root / ".github/workflows/ci.yml"
    ci_yml.parent.mkdir(parents=True, exist_ok=True)
    ci_yml.write_text(
        f"- uses: {ACTION}\n"
        "env:\n"
        '  ACTIONLINT_VERSION: "1.7.12"\n'
        '  OSV_VERSION: "2.7.0"\n'
        '  GOLANGCI_LINT_VERSION: "2.15.0"\n'
        "run: uvx ruff@0.17.6 check .\n",
        encoding="utf-8",
    )

    template_sec = root / "template/.github/workflows/sec.yml.jinja"
    template_sec.write_text(
        'env:\n  GITLEAKS_VERSION: "8.30.1"\nrun: pnpm dlx prettier@3.5.0 --check .\n',
        encoding="utf-8",
    )

    helper_script = root / "scripts/helper.sh"
    helper_script.parent.mkdir(parents=True, exist_ok=True)
    helper_script.write_text(
        "npx eslint@9.20.0 .\nuvx ruff@0.17.6 format --check .\n",
        encoding="utf-8",
    )

    (root / ".pre-commit-config.yaml").write_text(
        "repos:\n"
        "  - repo: https://github.com/pre-commit/pre-commit-hooks\n"
        f"    rev: {SHA}  # frozen: v6.0.0\n"
        "  - repo: local\n"
        "    hooks:\n"
        "      - id: local-only\n",
        encoding="utf-8",
    )
    (root / "template/.pre-commit-config.yaml.jinja").write_text(
        "repos:\n"
        "  - repo: https://github.com/python-jsonschema/check-jsonschema.git\n"
        f"    rev: {OTHER}  # frozen: 0.39.0\n"
        "  - repo: https://example.com/other/hook\n"
        f"    rev: {SHA}  # frozen: v1.0.0\n",
        encoding="utf-8",
    )

    (root / "scripts/dev-tools.json").write_text(
        json.dumps({"copier": "9.19.1", "pre-commit": "4.7.0", "pyyaml": "6.0.4"}),
        encoding="utf-8",
    )

    pyproject = root / "template/.copier/pyproject.toml.jinja"
    pyproject.parent.mkdir(parents=True, exist_ok=True)
    pyproject.write_text('dependencies = [\n    "copier>=9.19",\n]\n', encoding="utf-8")

    skill_a = root / "skills/repo-new/SKILL.md"
    skill_a.parent.mkdir(parents=True, exist_ok=True)
    skill_a.write_text(
        'uvx --no-build --exclude-newer "7 days" copier@9.19.1 copy src dst\n',
        encoding="utf-8",
    )
    skill_b = root / "skills/repo-template-update/scripts/compare-update.sh"
    skill_b.parent.mkdir(parents=True, exist_ok=True)
    skill_b.write_text(
        'uvx --no-build --exclude-newer "7 days" copier@9.19.1 "$@"\n',
        encoding="utf-8",
    )

    (root / "copier.yml").write_text(
        '_min_copier_version: "9.4"\n'
        "python_version:\n"
        "  type: str\n"
        "  help: >-\n"
        "    Minimum Python version.\n"
        '    default: "0.0"  # inside block scalar, must be ignored\n'
        '  default: "3.13"  # trailing comment\n'
        "node_version:\n"
        "  type: str\n"
        '  choices: ["24", "26"]\n'
        "  default: '26'\n"
        "rust_toolchain:\n"
        "  type: str\n"
        "  default: 1.99.0\n"
        "rust_msrv:\n"
        "  type: str\n"
        '  default: "1.97"\n'
        "go_version:\n"
        "  type: str\n"
        "  help: |\n"
        "    Minimum Go version\n"
        '  default: "1.26"\n',
        encoding="utf-8",
    )

    languages = root / "includes/languages.json"
    languages.parent.mkdir(parents=True, exist_ok=True)
    languages.write_text(
        json.dumps(
            {
                "python": {"name": "Python", "newest": "3.14"},
                "typescript": {"name": "TypeScript"},
                "go": {"name": "Go", "newest": "1.27"},
            }
        ),
        encoding="utf-8",
    )
    return workflow


class Pins(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "template/.github/workflows/[% if agentic %]test.yml[% endif %].jinja"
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

    def cli(self, *args, success=True, exit_code=None):
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "action_pins.py"), *args],
            cwd=self.root,
            check=False,
            capture_output=True,
            text=True,
        )
        expected = exit_code if exit_code is not None else (0 if success else 1)
        self.assertEqual(result.returncode, expected, result.stderr)
        return (result.stdout if expected == 0 else result.stderr).strip()

    def run_main_in(self, root: Path, argv: list[str], lookup: FakeUpstreamLookup):
        stdout, stderr = io.StringIO(), io.StringIO()
        previous_cwd = Path.cwd()
        os.chdir(root)
        try:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = pins.main(argv, lookup=lookup)
        finally:
            os.chdir(previous_cwd)
        return code, stdout.getvalue(), stderr.getvalue()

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

    def test_all_eight_pin_parsers_on_synthetic_repo(self):
        write_synthetic_template(self.root)
        # Also test composite action discovery in category 1.
        composite = self.root / "template/.github/actions/setup/action.yml.jinja"
        composite.parent.mkdir(parents=True)
        composite.write_text(f"runs:\n  steps:\n    - uses: astral-sh/setup-uv@{OTHER}  # v10.4.2\n")

        all_pins = pins.discover_all(self.root)

        # 1. GitHub Actions
        action_targets = {(p.target, p.tag) for p in all_pins.actions}
        self.assertEqual(
            action_targets,
            {
                (CENTRAL, "v1.2.3"),
                ("actions/checkout", "v1.2.3"),
                ("astral-sh/setup-uv", "v10.4.2"),
            },
        )

        # 2. Pre-commit hooks (ignores repo: local and non-GitHub URLs, strips .git)
        self.assertEqual(
            [(h.path, h.repo, h.sha, h.version) for h in all_pins.hooks],
            [
                (Path(".pre-commit-config.yaml"), "pre-commit/pre-commit-hooks", SHA, "v6.0.0"),
                (
                    Path("template/.pre-commit-config.yaml.jinja"),
                    "python-jsonschema/check-jsonschema",
                    OTHER,
                    "0.39.0",
                ),
            ],
        )

        # 3. Checksum-verified binaries
        self.assertEqual(
            [(b.env_var, b.repo, b.version) for b in all_pins.binaries],
            [
                ("ACTIONLINT_VERSION", "rhysd/actionlint", "1.7.12"),
                ("GITLEAKS_VERSION", "gitleaks/gitleaks", "8.30.1"),
                ("OSV_VERSION", "google/osv-scanner", "2.7.0"),
                ("GOLANGCI_LINT_VERSION", "golangci/golangci-lint", "2.15.0"),
            ],
        )
        self.assertIn("match central go.yml", all_pins.binaries[-1].note)

        # 4. Versioned CLI tools
        self.assertEqual(
            [(t.runner, t.name, t.version, len(t.paths)) for t in all_pins.cli_tools],
            [
                ("npx", "eslint", "9.20.0", 1),
                ("pnpm-dlx", "prettier", "3.5.0", 1),
                ("uvx", "ruff", "0.17.6", 2),
            ],
        )

        # 5. scripts/dev-tools.json
        self.assertEqual(
            all_pins.dev_tools,
            {"copier": "9.19.1", "pre-commit": "4.7.0", "pyyaml": "6.0.4"},
        )

        # 6. Copier pins
        self.assertEqual(all_pins.copier.floor, "9.19")
        self.assertEqual(all_pins.copier.min_version, "9.4")
        self.assertEqual(all_pins.copier.dev_tools_version, "9.19.1")
        self.assertEqual(
            [(p.path, p.version) for p in all_pins.copier.skill_pins],
            [
                (Path("skills/repo-new/SKILL.md"), "9.19.1"),
                (Path("skills/repo-template-update/scripts/compare-update.sh"), "9.19.1"),
            ],
        )

        # 7. Toolchain defaults in copier.yml (stdlib parser, ignoring block scalars & comments)
        self.assertEqual(
            all_pins.toolchain_defaults,
            {
                "python_version": "3.13",
                "node_version": "26",
                "rust_toolchain": "1.99.0",
                "rust_msrv": "1.97",
                "go_version": "1.26",
            },
        )

        # 8. Newest known versions in includes/languages.json
        self.assertEqual(all_pins.newest_versions, {"python": "3.14", "go": "1.27"})

    def test_all_eight_pin_parsers_on_real_repo(self):
        all_pins = pins.discover_all(REPO_ROOT)

        self.assertTrue(all_pins.actions)
        self.assertTrue(pins.central_calls(all_pins.actions))

        hook_files = {h.path for h in all_pins.hooks}
        self.assertEqual(
            hook_files,
            {Path(".pre-commit-config.yaml"), Path("template/.pre-commit-config.yaml.jinja")},
        )
        self.assertIn("pre-commit/pre-commit-hooks", {h.repo for h in all_pins.hooks})

        binary_repos = {b.repo for b in all_pins.binaries}
        self.assertTrue({"rhysd/actionlint", "google/osv-scanner", "golangci/golangci-lint"} <= binary_repos)

        self.assertIsInstance(all_pins.cli_tools, tuple)
        self.assertTrue({"copier", "pre-commit", "pyyaml"} <= set(all_pins.dev_tools))
        self.assertIsNotNone(all_pins.copier.floor)
        self.assertIsNotNone(all_pins.copier.min_version)
        self.assertEqual(len(all_pins.copier.skill_pins), 4)
        self.assertEqual(set(all_pins.toolchain_defaults), set(pins.TOOLCHAIN_DEFAULT_KEYS))
        self.assertEqual(set(all_pins.newest_versions), {"python", "go"})

    def test_copier_defaults_missing_key_fails_closed(self):
        (self.root / "copier.yml").write_text('python_version:\n  default: "3.13"\n')
        with self.assertRaisesRegex(ValueError, "missing default for 'node_version'"):
            pins.discover_toolchain_defaults(self.root)

    def test_dev_tools_missing_and_invalid(self):
        self.assertEqual(pins.discover_dev_tools(self.root), {})
        dev_tools = self.root / "scripts/dev-tools.json"
        dev_tools.parent.mkdir(parents=True)
        dev_tools.write_text('["not", "an", "object"]')
        with self.assertRaises(ValueError):
            pins.discover_dev_tools(self.root)

    def test_version_comparison_and_update_flagging(self):
        self.assertEqual(pins.compare_versions("1.9.0", "1.10.0"), -1)
        self.assertEqual(pins.compare_versions("v1.2.3", "1.2.3"), 0)
        self.assertEqual(pins.compare_versions("9.19", "9.19.0"), 0)
        self.assertEqual(pins.compare_versions("9.19", "9.19.1"), -1)
        self.assertEqual(pins.compare_versions("2.0.0", "1.99.9"), 1)
        self.assertEqual(pins.compare_versions("1.2.0-rc.1", "1.2.0"), -1)
        self.assertEqual(pins.compare_versions("1.2.0", "1.2.0-rc.1"), 1)
        self.assertEqual(pins.compare_versions("1.2.0-rc.2", "1.2.0-rc.10"), -1)

        self.assertTrue(pins.is_update_available("v1.2.3", "v1.2.4"))
        self.assertTrue(pins.is_update_available("9.19", "9.19.1"))
        self.assertTrue(pins.is_update_available("9.18.0,9.19.1", "9.19.1"))
        self.assertFalse(pins.is_update_available("v1.2.3", "v1.2.3"))
        self.assertFalse(pins.is_update_available("v1.2.3", "v1.2.2"))
        self.assertFalse(pins.is_update_available("1.2.0", "1.2.0-rc.1"))
        self.assertFalse(pins.is_update_available("1.2.0", "?"))
        self.assertFalse(pins.is_update_available("1.2.0", "-"))
        self.assertFalse(pins.is_update_available("?", "1.2.0"))
        self.assertFalse(pins.is_update_available("1.2.0", "not-a-version"))

    def test_render_pin_report_with_fake_lookup(self):
        write_synthetic_template(self.root)
        fake = FakeUpstreamLookup(
            github_releases={
                "actions/checkout": "v1.3.0",
                "fork-name/ci.tools": "v1.2.3",
                "pre-commit/pre-commit-hooks": "v6.0.0",
                "python-jsonschema/check-jsonschema": "0.40.0",
                "rhysd/actionlint": "v1.8.0",
                "gitleaks/gitleaks": "v8.30.1",
                "google/osv-scanner": "v2.7.0",
                "golangci/golangci-lint": "v2.16.0",
            },
            pypi_versions={
                "ruff": "0.18.0",
                "copier": "9.20.0",
                "pre-commit": "4.7.0",
                "pyyaml": "6.0.4",
            },
            npm_versions={
                "prettier": "3.5.0",
                "eslint": "9.21.0",
            },
            go_minor="1.28",
        )

        report = pins.render_pin_report(self.root, lookup=fake)
        lines = report.splitlines()

        self.assertTrue(lines[0].startswith("KIND     NAME"))
        for heading in (
            "# GitHub Actions (uses: owner/repo@sha  # version)",
            "# pre-commit hooks (rev: sha  # frozen: version)",
            "# checksum-verified binaries (VERSION + SHA256 env pairs)",
            "# tools run by version (uvx tool@version from PyPI, pnpm dlx/npx tool@version from npm)",
            "# Copier (generated repos lock it in .copier/uv.lock, which Dependabot moves; these are the floors)",
            "# toolchain defaults in copier.yml",
        ):
            self.assertIn(heading, lines)

        rows = [line for line in lines if not line.startswith(("#", "KIND"))]

        def row_for(name: str) -> str:
            matches = [line for line in rows if f" {name} " in line]
            self.assertEqual(len(matches), 1, f"expected 1 row for {name!r}, got {matches}")
            return matches[0]

        # Outdated pins get flagged.
        self.assertTrue(row_for("actions/checkout").endswith("2 file(s)  <- update"))
        self.assertTrue(row_for("python-jsonschema/check-jsonschema").endswith("<- update"))
        self.assertTrue(row_for("rhysd/actionlint").endswith("<- update"))
        self.assertTrue(row_for("golangci/golangci-lint").endswith("<- update"))
        self.assertTrue(row_for("ruff (uvx)").endswith("2 file(s)  <- update"))
        self.assertTrue(row_for("eslint (npx)").endswith("1 file(s)  <- update"))
        self.assertTrue(row_for("copier (development)").endswith("<- update"))
        self.assertTrue(row_for("copier (.copier floor)").endswith("<- update"))
        self.assertTrue(row_for("copier (skills' uvx pin)").endswith("<- update"))
        self.assertTrue(row_for("newest Go (CI matrix, release builds)").endswith("<- update"))

        # Up-to-date and '-' rows are NOT flagged.
        self.assertFalse(row_for(CENTRAL).endswith("<- update"))
        self.assertFalse(row_for("pre-commit/pre-commit-hooks").endswith("<- update"))
        self.assertFalse(row_for("gitleaks/gitleaks").endswith("<- update"))
        self.assertFalse(row_for("prettier (pnpm-dlx)").endswith("<- update"))
        self.assertFalse(row_for("pre-commit (development)").endswith("<- update"))
        self.assertFalse(row_for("copier (_min_copier_version)").endswith("<- update"))
        self.assertFalse(row_for("python_version").endswith("<- update"))
        self.assertFalse(row_for("newest Python (CI matrix)").endswith("<- update"))

    def test_render_pin_report_on_real_repo_offline(self):
        fake = FakeUpstreamLookup(go_minor="1.27")
        report = pins.render_pin_report(REPO_ROOT, lookup=fake)
        self.assertIn("newest Go (CI matrix, release builds)", report)
        self.assertIn("copier (_min_copier_version)", report)

    def test_report_requires_copier_yml(self):
        err = self.cli("report", str(self.root), exit_code=2)
        self.assertIn("has no copier.yml", err)

    def test_verify_action_pins_success(self):
        fake = FakeUpstreamLookup(
            commits={
                ("actions/checkout", SHA): SHA,
                ("fork-name/ci.tools", SHA): SHA,
            },
            tag_commits={
                ("actions/checkout", "v1.2.3"): SHA,
                ("fork-name/ci.tools", "v1.2.3"): SHA,
            },
        )
        code, stdout, stderr = self.run_main_in(self.root, ["check-actions"], fake)
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(
            stdout.strip(),
            "action pins are commits matching their version comments: 2 pins",
        )

    def test_verify_action_pins_not_a_commit_and_tag_mismatch(self):
        fake = FakeUpstreamLookup(
            commits={
                ("actions/checkout", SHA): None,  # 404/422: tag object or gone
                ("fork-name/ci.tools", SHA): SHA,
            },
            tag_commits={
                ("fork-name/ci.tools", "v1.2.3"): OTHER,  # mismatch
            },
        )
        code, stdout, stderr = self.run_main_in(self.root, ["check-actions"], fake)
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("actions/checkout@" + SHA + "  # v1.2.3: not a commit", stderr)
        self.assertIn("fork-name/ci.tools@" + SHA + "  # v1.2.3: v1.2.3 is " + OTHER, stderr)

    def test_verify_action_pins_missing_tag_404(self):
        fake = FakeUpstreamLookup(
            commits={
                ("actions/checkout", SHA): SHA,
                ("fork-name/ci.tools", SHA): SHA,
            },
            tag_commits={
                ("actions/checkout", "v1.2.3"): SHA,
                ("fork-name/ci.tools", "v1.2.3"): None,  # 404/422
            },
        )
        code, stdout, stderr = self.run_main_in(self.root, ["check-actions"], fake)
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("fork-name/ci.tools@" + SHA + "  # v1.2.3: v1.2.3 is missing", stderr)

    def test_verify_action_pins_fatal_auth_and_network_errors(self):
        auth_fail = FakeUpstreamLookup(auth_error="needs an authenticated gh")
        code, stdout, stderr = self.run_main_in(self.root, ["check-actions"], auth_fail)
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("check-action-pins: needs an authenticated gh", stderr)

        net_fail = FakeUpstreamLookup(
            commits={
                ("actions/checkout", SHA): pins.UpstreamLookupError("gh api failed: HTTP 500"),
            }
        )
        code, stdout, stderr = self.run_main_in(self.root, ["check-actions"], net_fail)
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("check-action-pins: gh api failed: HTTP 500", stderr)

    def test_verify_action_pins_validates_locally_before_network(self):
        self.path.write_text("  - uses: actions/checkout@main\n")
        fake = FakeUpstreamLookup()
        with self.assertRaises(ValueError):
            pins.verify_action_pins(self.root, lookup=fake)
        self.assertEqual(fake.calls, [])

    def test_production_adapter_distinguishes_404_422_from_fatal_errors(self):
        adapter = pins.ProductionUpstreamLookup()

        with mock.patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, stdout=f"{SHA}\n", stderr=""),
        ):
            self.assertEqual(adapter.resolve_commit("actions/checkout", SHA), SHA)

        for status in ("(HTTP 404)", "(HTTP 422)"):
            with (
                self.subTest(status=status),
                mock.patch(
                    "subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        [], 1, stdout='{"message":"Not Found"}', stderr=f"gh: Not Found {status}"
                    ),
                ),
            ):
                self.assertIsNone(adapter.resolve_commit("actions/checkout", SHA))

        with (
            mock.patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess(
                    [], 1, stdout="", stderr="gh: Internal Server Error (HTTP 500)"
                ),
            ),
            self.assertRaises(pins.UpstreamLookupError),
        ):
            adapter.resolve_tag_commit("actions/checkout", "v1.2.3")

    def test_dereference_tag_prefers_annotated_peel(self):
        refs = [
            (TAG_OBJ_SHA, "refs/tags/v2.0.0"),
            (OTHER, "refs/tags/v2.0.0^{}"),
        ]
        self.assertEqual(pins.dereference_tag(refs, "v2.0.0"), OTHER)
        self.assertEqual(pins.dereference_tag(list(reversed(refs)), "v2.0.0"), OTHER)
        self.assertEqual(pins.dereference_tag([(OTHER, "refs/tags/v2.0.0")], "v2.0.0"), OTHER)
        self.assertIsNone(pins.dereference_tag([], "v2.0.0"))

    def test_bump_central_pin_upgrade_and_annotated_tag(self):
        fake = FakeUpstreamLookup(
            remote_tag_refs={
                ("fork-name/ci.tools", "v2.0.0"): [
                    (TAG_OBJ_SHA, "refs/tags/v2.0.0"),
                    (OTHER, "refs/tags/v2.0.0^{}"),
                ]
            }
        )
        code, stdout, stderr = self.run_main_in(self.root, ["bump-central", "v2.0.0"], fake)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertEqual(
            stdout.strip(),
            f"central pins agree: fork-name/ci.tools {OTHER} v2.0.0 (2 calls)",
        )
        expected = self.content.replace(SHA, OTHER, 2).replace("v1.2.3", "v2.0.0", 2)
        self.assertEqual(self.path.read_text(), expected)

    def test_bump_central_pin_refuses_downgrade_unless_forced(self):
        fake = FakeUpstreamLookup(
            remote_tag_refs={
                ("fork-name/ci.tools", "v1.0.0"): [(OTHER, "refs/tags/v1.0.0")],
            }
        )
        with self.assertRaisesRegex(ValueError, "refusing to move the pin back from v1.2.3 to v1.0.0"):
            pins.bump_central_pin("v1.0.0", root=self.root, lookup=fake)
        self.assertEqual(self.path.read_text(), self.content)

        verified = pins.bump_central_pin("v1.0.0", force=True, root=self.root, lookup=fake)
        self.assertEqual(len(verified), 2)
        self.assertEqual(verified[0].sha, OTHER)
        self.assertEqual(verified[0].tag, "v1.0.0")

    def test_bump_central_pin_invalid_tag_and_missing_remote_tag(self):
        for bad_tag in ("", "1.2.3", "v1.2", "v1.2.3-rc1", "main"):
            with (
                self.subTest(bad_tag=bad_tag),
                self.assertRaisesRegex(pins.UsageError, "usage: bump-central-pin.sh"),
            ):
                pins.bump_central_pin(bad_tag, root=self.root, lookup=FakeUpstreamLookup())
        self.assertEqual(self.path.read_text(), self.content)

        # CLI returns exit code 2 for invalid tag format.
        err = self.cli("bump-central", "not-a-tag", exit_code=2)
        self.assertIn("usage: bump-central-pin.sh", err)

        # Missing remote tag raises ValueError and leaves files untouched.
        with self.assertRaisesRegex(ValueError, "tag v2.0.0 not found"):
            pins.bump_central_pin("v2.0.0", root=self.root, lookup=FakeUpstreamLookup())
        self.assertEqual(self.path.read_text(), self.content)

    def test_bump_central_pin_verifies_post_rewrite_consistency(self):
        fake = FakeUpstreamLookup(
            remote_tag_refs={
                ("fork-name/ci.tools", "v2.0.0"): [(OTHER, "refs/tags/v2.0.0")],
            }
        )
        # Simulate a broken rewrite that only updates one of the two central calls.
        with (
            mock.patch.object(
                pins,
                "rewrite",
                side_effect=lambda *args, **kwargs: self.path.write_text(
                    self.content.replace(SHA, OTHER, 1).replace("v1.2.3", "v2.0.0", 1)
                ),
            ),
            self.assertRaisesRegex(ValueError, "expected one central repo"),
        ):
            pins.bump_central_pin("v2.0.0", root=self.root, lookup=fake)


if __name__ == "__main__":
    unittest.main()
