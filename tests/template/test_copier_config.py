"""Offline tests for copier.yml validators, root_language (ADR 0012), and template invariants."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from copier_context import CopierModel

MODEL = CopierModel.load()
GO_MAJOR_TEMPLATE = "template/scripts/[% if releases and 'go' in languages %]go-major-version.sh[% endif %].jinja"


def render_root_language(languages, previous=None, given=None):
    """The folder of each language, or the validator's message. `previous`: the repo's last answers."""
    data = {"languages": languages}
    # Copier's order: the answer given with -d, else the recorded one if it is still valid, else the default.
    recorded = (previous or {}).get("root_language")
    if given is not None:
        if message := MODEL.validate("root_language", data | {"root_language": given}, previous=previous):
            return message
        data["root_language"] = given
    elif recorded is not None and not MODEL.validate(
        "root_language", data | {"root_language": recorded}, previous=previous
    ):
        data["root_language"] = recorded
    else:
        evaluated = MODEL.evaluate(data, previous=previous)
        root = evaluated["root_language"].strip()
        assert not MODEL.validate("root_language", data | {"root_language": root}, previous=previous)
        return evaluated["lang_dir"]
    return MODEL.evaluate(data, previous=previous)["lang_dir"]


def lang_answers(*languages, **root):
    return {"languages": list(languages), **{f"{k}_language": v for k, v in root.items()}}


# Each entry maps a validated copier.yml question to:
#   valid:   list of (answers_dict, previous_dict_or_None)
#   invalid: list of (answers_dict, previous_dict_or_None, expected_substring)
VALIDATOR_CASES = {
    "project_name": {
        "valid": [
            ({"project_name": "Demo App"}, None),
            ({"project_name": '"Demo" App'}, None),
            ({"project_name": "LegalQA_v2"}, None),
        ],
        "invalid": [
            ({"project_name": ""}, None, "Required"),
            ({"project_name": "   "}, None, "Required"),
            ({"project_name": "line1\nline2"}, None, "Use one line"),
            ({"project_name": "line1\n"}, None, "Use one line"),
            ({"project_name": "line1\r"}, None, "Use one line"),
            ({"project_name": r"back\slash"}, None, "without backslashes"),
            ({"project_name": 'a """ b'}, None, "triple quotes"),
        ],
    },
    "project_slug": {
        "valid": [
            ({"project_slug": "demo-app"}, None),
            ({"project_slug": "legalqa-v2"}, None),
            ({"project_slug": "a1"}, None),
        ],
        "invalid": [
            ({"project_slug": ""}, None, "lowercase letters"),
            ({"project_slug": "café"}, None, "lowercase letters"),
            ({"project_slug": "Demo-App"}, None, "lowercase letters"),
            ({"project_slug": "-demo"}, None, "no dash at either end"),
            ({"project_slug": "demo-"}, None, "no dash at either end"),
            ({"project_slug": "demo_app"}, None, "lowercase letters"),
            ({"project_slug": "demo app"}, None, "lowercase letters"),
        ],
    },
    "repo_name": {
        "valid": [
            ({"repo_name": "demo-app"}, None),
            ({"repo_name": "LegalQA_v2"}, None),
            ({"repo_name": "my.repo-1_2"}, None),
        ],
        "invalid": [
            ({"repo_name": ""}, None, "Use letters, digits"),
            ({"repo_name": "bad repo"}, None, "Use letters, digits"),
            ({"repo_name": "bad/repo"}, None, "Use letters, digits"),
            ({"repo_name": "café"}, None, "Use letters, digits"),
            ({"repo_name": 'bad"repo'}, None, "Use letters, digits"),
            ({"repo_name": "-evil"}, None, "Use letters, digits"),
            ({"repo_name": ".."}, None, "Use letters, digits"),
        ],
    },
    "package_name": {
        "valid": [
            ({"package_name": "demo_app"}, None),
            ({"package_name": "_private"}, None),
            ({"package_name": "pkg2"}, None),
        ],
        "invalid": [
            ({"package_name": "3d_tool"}, None, "Python identifier"),
            ({"package_name": "demo-app"}, None, "Python identifier"),
            ({"package_name": "café"}, None, "Python identifier"),
            ({"package_name": ""}, None, "Python identifier"),
        ],
    },
    "description": {
        "valid": [
            ({"description": ""}, None),
            ({"description": 'Ada\'s "quoted" tool: `touch pwned` \\ # é'}, None),
        ],
        "invalid": [
            ({"description": "line1\nline2"}, None, "Use one line"),
            ({"description": "line1\n"}, None, "Use one line"),
            ({"description": "line1\r"}, None, "Use one line"),
        ],
    },
    "author_name": {
        "valid": [
            ({"author_name": ""}, None),
            ({"author_name": 'Ada "Al" O\'Neil \\ Ünal'}, None),
        ],
        "invalid": [
            ({"author_name": "Ada\nLovelace"}, None, "Use one line"),
            ({"author_name": "Ada\n"}, None, "Use one line"),
            ({"author_name": "Ada\r"}, None, "Use one line"),
        ],
    },
    "author_email": {
        "valid": [
            ({"author_email": ""}, None),
            ({"author_email": "ada@example.com"}, None),
            ({"author_email": "ada+tag@sub.example.com"}, None),
        ],
        "invalid": [
            ({"author_email": "not-an-address"}, None, "plain address"),
            ({"author_email": "a@b@c.com"}, None, "plain address"),
            ({"author_email": "@example.com"}, None, "plain address"),
            ({"author_email": "ada@"}, None, "plain address"),
            ({"author_email": "ada @example.com"}, None, "plain address"),
            ({"author_email": "ada@example.com\n"}, None, "plain address"),
            ({"author_email": "ada@example.com\r"}, None, "plain address"),
            ({"author_email": 'ada"x@example.com'}, None, "plain address"),
            ({"author_email": r"ada\x@example.com"}, None, "plain address"),
            ({"author_email": "<ada@example.com>"}, None, "plain address"),
        ],
    },
    "github_owner": {
        "valid": [
            ({"github_owner": "example"}, None),
            ({"github_owner": "my-org_1"}, None),
        ],
        "invalid": [
            ({"github_owner": ""}, None, "GitHub login"),
            ({"github_owner": "-dash"}, None, "GitHub login"),
            ({"github_owner": 'bad owner"'}, None, "GitHub login"),
            ({"github_owner": "café"}, None, "GitHub login"),
        ],
    },
    "root_language": {
        "valid": [
            ({"languages": ["go"], "root_language": "go"}, None),
            ({"languages": ["python", "go"], "root_language": ""}, None),
            ({"languages": ["typescript", "rust"], "root_language": "typescript"}, lang_answers("typescript")),
        ],
        "invalid": [
            ({"languages": ["go"], "root_language": "ruby"}, None, "one of this repo's languages (go)"),
            (
                {"languages": ["go"], "root_language": "go"},
                lang_answers("python", "go"),
                "move go out of 'go'",
            ),
            (
                {"languages": ["python", "go"], "root_language": ""},
                lang_answers("python"),
                "move python out of '.'",
            ),
        ],
    },
    "sonar_organization": {
        "valid": [
            ({"sonar_organization": "my-org"}, None),
            ({"sonar_organization": "org_1.2"}, None),
        ],
        "invalid": [
            ({"sonar_organization": ""}, None, "organization key"),
            ({"sonar_organization": "bad org"}, None, "organization key"),
            ({"sonar_organization": "org/sub"}, None, "organization key"),
            ({"sonar_organization": "café"}, None, "organization key"),
        ],
    },
    "python_version": {
        "valid": [
            ({"python_version": "3.11"}, None),
            ({"python_version": "3.13"}, None),
        ],
        "invalid": [
            ({"python_version": "2.7"}, None, "Use 3.N"),
            ({"python_version": "3.13.1"}, None, "Use 3.N"),
            ({"python_version": "3.x"}, None, "Use 3.N"),
            ({"python_version": "3"}, None, "Use 3.N"),
            ({"python_version": "3.\u0661\u0663"}, None, "Use 3.N"),
        ],
    },
    "python_max_version": {
        "valid": [
            ({"python_version": "3.11", "python_max_version": ""}, None),
            ({"python_version": "3.11", "python_max_version": "3.11"}, None),
            ({"python_version": "3.11", "python_max_version": "3.13"}, None),
        ],
        "invalid": [
            (
                {"python_version": "3.11", "python_max_version": "3.10"},
                None,
                "Must not be older than the minimum (3.11)",
            ),
            ({"python_version": "3.11", "python_max_version": "2.7"}, None, "Use 3.N"),
            ({"python_version": "3.11", "python_max_version": "3.12.1"}, None, "Use 3.N"),
            ({"python_version": "3.11", "python_max_version": "3.\u0661\u0664"}, None, "Use 3.N"),
        ],
    },
    "rust_toolchain": {
        "valid": [
            ({"rust_toolchain": "1.99.0"}, None),
            ({"rust_toolchain": "nightly-2026-01-01"}, None),
            ({"rust_toolchain": "stable"}, None),
        ],
        "invalid": [
            ({"rust_toolchain": ""}, None, "toolchain name"),
            ({"rust_toolchain": '1.99"'}, None, "toolchain name"),
            ({"rust_toolchain": "1.99 0"}, None, "toolchain name"),
            ({"rust_toolchain": "1.99/0"}, None, "toolchain name"),
        ],
    },
    "rust_msrv": {
        "valid": [
            ({"rust_msrv": "1.97"}, None),
            ({"rust_msrv": "1.97.0"}, None),
        ],
        "invalid": [
            ({"rust_msrv": ""}, None, "Use a version"),
            ({"rust_msrv": "1.97-beta"}, None, "Use a version"),
            ({"rust_msrv": "1.97 "}, None, "Use a version"),
        ],
    },
    "go_version": {
        "valid": [
            ({"go_version": "1.24"}, None),
            ({"go_version": "1.26"}, None),
        ],
        "invalid": [
            ({"go_version": "2.0"}, None, "Use 1.N"),
            ({"go_version": "1.26.1"}, None, "Use 1.N"),
            ({"go_version": "1.x"}, None, "Use 1.N"),
            ({"go_version": "1"}, None, "Use 1.N"),
            ({"go_version": "1.\u00b2"}, None, "Use 1.N"),
        ],
    },
    "go_module": {
        "valid": [
            ({"go_module": "github.com/example/demo-app"}, None),
            ({"go_module": "github.com/example/demo_app/v2"}, None),
            ({"go_module": "go.example.com/~user/pkg"}, None),
        ],
        "invalid": [
            ({"go_module": "example/demo-app"}, None, "host with a dot first"),
            ({"go_module": 'github.com/example/demo"app'}, None, "Use a module path"),
            ({"go_module": "github.com/example/demo app"}, None, "Use a module path"),
            ({"go_module": "github.com/example/café"}, None, "Use a module path"),
            ({"go_module": "-evil.com/example/app"}, None, "Use a module path"),
        ],
    },
    "lang_dir": {
        "valid": [
            ({"languages": ["python"], "root_language": "python", "lang_dir": {"python": "."}}, None),
            ({"languages": ["python", "go"], "root_language": "", "lang_dir": {"python": "python", "go": "go"}}, None),
        ],
        "invalid": [
            (
                {"languages": ["python"], "root_language": "python", "lang_dir": {"python": "x'; touch pwned; '"}},
                None,
                "cannot be overridden",
            ),
        ],
    },
    "baseline": {
        "valid": [
            ({"languages": [], "baseline": True}, None),
            ({"languages": ["python"], "baseline": False}, None),
        ],
        "invalid": [
            ({"languages": ["python"], "baseline": True}, None, "cannot be overridden"),
        ],
    },
    "is_public": {
        "valid": [
            ({"visibility": "public", "is_public": True}, None),
            ({"visibility": "private", "is_public": False}, None),
        ],
        "invalid": [
            ({"visibility": "private", "is_public": True}, None, "cannot be overridden"),
        ],
    },
    "has_governance": {
        "valid": [
            ({"visibility": "public", "github_plan": "free", "has_governance": True}, None),
            ({"visibility": "private", "github_plan": "pro", "has_governance": True}, None),
            ({"visibility": "private", "github_plan": "free", "has_governance": False}, None),
        ],
        "invalid": [
            ({"visibility": "private", "github_plan": "free", "has_governance": True}, None, "cannot be overridden"),
        ],
    },
    "is_oss": {
        "valid": [
            ({"license": "MIT", "is_oss": True}, None),
            ({"license": "Proprietary", "is_oss": False}, None),
        ],
        "invalid": [
            ({"license": "Proprietary", "is_oss": True}, None, "cannot be overridden"),
        ],
    },
}


class RootLanguage(unittest.TestCase):
    def test_new_repo(self):
        self.assertEqual(render_root_language(["go"]), {"go": "."})
        self.assertEqual(render_root_language(["go"], given=""), {"go": "go"})
        self.assertEqual(render_root_language(["python", "go"]), {"python": "python", "go": "go"})
        self.assertEqual(render_root_language(["python", "go"], given="go"), {"python": "python", "go": "."})

    def test_first_language(self):
        self.assertEqual(render_root_language(["rust"], lang_answers()), {"rust": "."})
        self.assertEqual(render_root_language(["rust", "go"], lang_answers()), {"rust": "rust", "go": "go"})

    def test_adding_a_language_moves_nothing(self):
        want = {"typescript": ".", "rust": "rust"}
        for previous in (lang_answers("typescript"), lang_answers("typescript", root="typescript")):
            self.assertEqual(render_root_language(["typescript", "rust"], previous), want)
        for previous in (lang_answers("python", "go"), lang_answers("python", "go", root="")):
            self.assertEqual(
                render_root_language(["python", "rust", "go"], previous),
                {"python": "python", "rust": "rust", "go": "go"},
            )

    def test_removing_a_language_moves_nothing(self):
        self.assertEqual(render_root_language(["go"], lang_answers("python", "go")), {"go": "go"})
        self.assertEqual(
            render_root_language(["go"], lang_answers("python", "go", root="python")), {"go": "go"}
        )
        self.assertEqual(render_root_language(["go"], lang_answers("python", "go", root="go")), {"go": "."})

    def test_replacing_the_only_language(self):
        self.assertEqual(
            render_root_language(["rust"], lang_answers("typescript", root="typescript")), {"rust": "."}
        )

    def test_a_move_is_refused(self):
        self.assertIn(
            "move go out of 'go'", render_root_language(["go"], lang_answers("python", "go"), given="go")
        )
        self.assertIn(
            "move python out of '.'",
            render_root_language(["python", "go"], lang_answers("python"), given=""),
        )

    def test_unknown_language_is_refused(self):
        self.assertIn("one of this repo's languages (go)", render_root_language(["go"], given="rust"))


class CopierValidators(unittest.TestCase):
    def test_all_validators_are_covered(self):
        self.assertEqual(set(VALIDATOR_CASES), set(MODEL.validated_questions()))

    def test_validators(self):
        for question, cases in VALIDATOR_CASES.items():
            for answers, previous in cases["valid"]:
                with self.subTest(question=question, valid=answers):
                    self.assertEqual(MODEL.validate(question, answers, previous=previous), "")
            for answers, previous, expected in cases["invalid"]:
                with self.subTest(question=question, invalid=answers):
                    message = MODEL.validate(question, answers, previous=previous)
                    self.assertIn(expected, message)


class TemplateInvariants(unittest.TestCase):
    def test_skip_if_exists_patterns_are_rooted(self):
        patterns = MODEL.skip_if_exists()
        self.assertGreater(len(patterns), 1)
        not_from_root = [pattern for pattern in patterns if not pattern.startswith("/")]
        self.assertEqual(not_from_root, [])

    def test_required_answers_only_resolves_forward_when_defaults(self):
        """package_name references languages (declared later); Copier still computes its default."""
        required = {
            "project_name": "Demo App",
            "author_name": "Ada Lovelace",
            "author_email": "ada@example.com",
            "github_owner": "example",
        }
        evaluated = MODEL.evaluate(required)
        self.assertEqual(evaluated["languages"], ["python"])
        self.assertEqual(evaluated["package_name"], "demo_app")
        smoke = MODEL.render_template_file(
            "template/[% if 'python' in languages %][[ lang_dir.python ]][% endif %]/tests/test_smoke.py.jinja",
            required,
        )
        self.assertIn("from demo_app import greet", smoke)

    def test_languages_jinja_clamps_forged_lang_dir(self):
        from jinja2 import Undefined

        env = MODEL.env().overlay(undefined=Undefined)
        env.filters["from_json"] = json.loads
        env.filters["to_json"] = json.dumps
        tpl = env.get_template("template/.github/language-profiles.json.jinja")
        rendered = tpl.render(
            languages=["python"],
            lang_dir={"python": "x'; touch pwned; '"},
            _copier_answers={"python_type_checker": "pyright"},
        )
        profiles = json.loads(rendered)
        self.assertEqual([lang["dir"] for lang in profiles["languages"]], ["python"])

    def test_go_major_version_script(self):
        cases = [
            ("2.0.0", "/v2", 0),
            ("2.0.0", "", 1),
            ("1.4.0", "/v2", 0),
            ("1.4.0", "", 0),
            ("3.0.0", "/v2", 1),
            ("3.0.0", "/v3", 0),
        ]
        for go_dir in (".", "go"):
            rendered = MODEL.render_template_file(GO_MAJOR_TEMPLATE, {"lang_dir": {"go": go_dir}})
            with TemporaryDirectory() as temp:
                root = Path(temp)
                script = root / "go-major-version.sh"
                script.write_text(rendered)
                gomod = root / ("go.mod" if go_dir == "." else f"{go_dir}/go.mod")
                gomod.parent.mkdir(parents=True, exist_ok=True)
                manifest = root / ".release-please-manifest.json"
                base_module = "github.com/example/demo-app" + ("" if go_dir == "." else f"/{go_dir}")

                for version, suffix, want in cases:
                    with self.subTest(go_dir=go_dir, version=version, suffix=suffix):
                        manifest.write_text(json.dumps({go_dir: version}, indent=2) + "\n")
                        gomod.write_text(f"module {base_module}{suffix}\n\ngo 1.26\n")
                        result = subprocess.run(
                            ["sh", str(script)], cwd=root, capture_output=True, text=True
                        )
                        self.assertEqual(result.returncode, want, result.stderr)

                with self.subTest(go_dir=go_dir, case="missing_manifest_key"):
                    manifest.write_text(json.dumps({"other": "1.0.0"}, indent=2) + "\n")
                    gomod.write_text(f"module {base_module}\n\ngo 1.26\n")
                    result = subprocess.run(["sh", str(script)], cwd=root, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn("no version for", result.stderr)


if __name__ == "__main__":
    unittest.main()
