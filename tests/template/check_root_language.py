"""Which language sits at the repo root after an update, for the answers a repo can come from (ADR 0012)."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

import yaml
from jinja2 import Environment, StrictUndefined

CONFIG = yaml.safe_load((Path(__file__).resolve().parents[2] / "copier.yml").read_text())


def render(languages, previous=None, given=None):
    """The folder of each language, or the validator's message. `previous`: the repo's last answers."""
    env = Environment(undefined=StrictUndefined, **CONFIG["_envops"])
    env.filters["fileglob"] = lambda path: [path] if previous is not None else []
    data = {
        "languages": languages,
        "_copier_conf": SimpleNamespace(dst_path="."),
        "_external_data": {"previous": previous},
    }

    def field(question, name="default"):
        return env.from_string(CONFIG[question][name]).render(data).strip()

    def refusal(answer):
        data["root_language"] = answer
        return field("root_language", "validator")

    data["previous_dir"] = json.loads(field("previous_dir"))
    # Copier's order: the answer given with -d, else the recorded one if it is still valid, else the default.
    recorded = (previous or {}).get("root_language")
    if given is not None:
        if message := refusal(given):
            return message
    elif recorded is None or refusal(recorded):
        data["root_language"] = field("root_language")
        assert not refusal(data["root_language"])
    return json.loads(field("lang_dir"))


def answers(*languages, **root):
    return {"languages": list(languages), **{f"{k}_language": v for k, v in root.items()}}


class RootLanguage(unittest.TestCase):
    def test_new_repo(self):
        self.assertEqual(render(["go"]), {"go": "."})
        self.assertEqual(render(["go"], given=""), {"go": "go"})
        self.assertEqual(render(["python", "go"]), {"python": "python", "go": "go"})
        self.assertEqual(render(["python", "go"], given="go"), {"python": "python", "go": "."})

    def test_first_language(self):
        self.assertEqual(render(["rust"], answers()), {"rust": "."})
        self.assertEqual(render(["rust", "go"], answers()), {"rust": "rust", "go": "go"})

    def test_adding_a_language_moves_nothing(self):
        want = {"typescript": ".", "rust": "rust"}
        for previous in (answers("typescript"), answers("typescript", root="typescript")):
            self.assertEqual(render(["typescript", "rust"], previous), want)
        for previous in (answers("python", "go"), answers("python", "go", root="")):
            self.assertEqual(
                render(["python", "rust", "go"], previous), {"python": "python", "rust": "rust", "go": "go"}
            )

    def test_removing_a_language_moves_nothing(self):
        self.assertEqual(render(["go"], answers("python", "go")), {"go": "go"})
        self.assertEqual(render(["go"], answers("python", "go", root="python")), {"go": "go"})
        self.assertEqual(render(["go"], answers("python", "go", root="go")), {"go": "."})

    def test_replacing_the_only_language(self):
        self.assertEqual(render(["rust"], answers("typescript", root="typescript")), {"rust": "."})

    def test_a_move_is_refused(self):
        self.assertIn("move go out of 'go'", render(["go"], answers("python", "go"), given="go"))
        self.assertIn("move python out of '.'", render(["python", "go"], answers("python"), given=""))

    def test_unknown_language_is_refused(self):
        self.assertIn("one of this repo's languages (go)", render(["go"], given="rust"))


if __name__ == "__main__":
    unittest.main()
