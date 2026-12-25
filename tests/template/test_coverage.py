"""Regression tests for the answer-set coverage check."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from check_coverage import path_gaps, question_gaps
from jinja2 import Environment


class Coverage(unittest.TestCase):
    def test_choice_values_and_conditions(self):
        questions = {
            "tools": {"choices": {"One": "a", "Two": "b"}, "multiselect": True},
            "publish": {"type": "bool", "when": "conditional"},
            "computed": {"when": False},
        }
        records = [{"tools": ["a"], "publish": True}]
        self.assertCountEqual(
            question_gaps(questions, records),
            ["tools: missing 'b'", "publish: never skipped", "publish: missing False"],
        )
        records.extend([{"tools": ["b"], "publish": False}, {"tools": []}])
        self.assertEqual(list(question_gaps(questions, records)), [])

    def test_nested_condition_needs_a_reachable_parent(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            parent = source / "{% if enabled %}a{% endif %}"
            parent.mkdir(parents=True)
            (parent / "{% if extra %}b{% endif %}.jinja").touch()
            repos = {root / "one": {"enabled": False}, root / "two": {"enabled": True, "extra": True}}
            (root / "two/a").mkdir(parents=True)
            gaps = list(path_gaps(Environment(), source, repos))
            self.assertTrue(any("never omitted" in gap for gap in gaps))
            self.assertTrue(any("missing" in gap for gap in gaps))
            (root / "two/a/b").touch()
            (root / "three/a").mkdir(parents=True)
            repos[root / "three"] = {"enabled": True, "extra": False}
            self.assertEqual(list(path_gaps(Environment(), source, repos)), [])


if __name__ == "__main__":
    unittest.main()
