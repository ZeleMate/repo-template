"""Offline Copier config and Jinja template model for template tests."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, meta

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: Path = ROOT / "copier.yml") -> dict:
    return yaml.safe_load(path.read_text())


class CopierModel:
    """Offline model of copier.yml and its Jinja template environment."""

    def __init__(self, config: dict, root: Path = ROOT):
        self.config = config
        self.root = root

    @classmethod
    def load(cls, path: Path = ROOT / "copier.yml") -> CopierModel:
        return cls(load_config(path), root=path.parent)

    @property
    def template_dir(self) -> Path:
        return self.root / self.config.get("_subdirectory", "template")

    def env(self, *, has_previous: bool = False) -> Environment:
        """Build Copier's Jinja environment with FileSystemLoader(root) and stubbed fileglob."""
        env = Environment(
            loader=FileSystemLoader(self.root),
            undefined=StrictUndefined,
            **self.config["_envops"],
        )
        env.filters["fileglob"] = (lambda path: [path]) if has_previous else (lambda _: [])
        env.filters["to_json"] = lambda value, **kwargs: json.dumps(value, **kwargs)
        return env

    def base_context(self, *, dst_path: str = ".", previous: dict | None = None) -> dict:
        return {
            "_copier_conf": SimpleNamespace(
                dst_path=dst_path,
                answers_file=self.config.get("_answers_file", ".copier-answers.yml"),
            ),
            "_external_data": {"previous": previous},
        }

    def skip_if_exists(self) -> list[str]:
        return list(self.config.get("_skip_if_exists", []))

    def validated_questions(self) -> list[str]:
        return [
            name
            for name, question in self.config.items()
            if not name.startswith("_") and isinstance(question, dict) and "validator" in question
        ]

    def _eval_when(self, env: Environment, question: dict, data: dict) -> bool:
        when = question.get("when", True)
        if isinstance(when, bool):
            return when
        return bool(yaml.safe_load(env.from_string(str(when)).render(data)))

    def eval_default(self, question: str, data: dict, *, env: Environment | None = None):
        spec = self.config[question]
        raw = spec["default"]
        if not isinstance(raw, str):
            if isinstance(raw, list):
                return list(raw)
            if isinstance(raw, dict):
                return dict(raw)
            return raw
        env = env or self.env(has_previous=data.get("_external_data", {}).get("previous") is not None)
        rendered = env.from_string(raw).render(data)
        kind = spec.get("type")
        if kind == "json":
            return json.loads(rendered)
        if kind == "bool":
            return yaml.safe_load(rendered)
        return rendered

    def evaluate(
        self,
        answers: dict,
        *,
        previous: dict | None = None,
        dst_path: str = ".",
        until: str | None = None,
    ) -> dict:
        """Evaluate defaults and computed fields in Copier's declaration order."""
        env = self.env(has_previous=previous is not None)
        data = self.base_context(dst_path=dst_path, previous=previous) | answers
        globals_keys = set(env.globals)
        while True:
            progressed = False
            for name, question in self.config.items():
                if name.startswith("_"):
                    continue
                if until is not None and name == until:
                    break
                if name in data or "default" not in question:
                    continue
                always = question.get("when") is False or question.get("type") == "bool"
                if not always:
                    when = question.get("when", True)
                    if isinstance(when, str):
                        when_deps = meta.find_undeclared_variables(env.parse(when))
                        if not (when_deps <= data.keys() | globals_keys):
                            continue
                        if not self._eval_when(env, question, data):
                            continue
                    raw = question["default"]
                    if isinstance(raw, str):
                        deps = meta.find_undeclared_variables(env.parse(raw))
                        if not (deps <= data.keys() | globals_keys):
                            continue
                data[name] = self.eval_default(name, data, env=env)
                progressed = True
            if not progressed:
                break
        return data

    def validate(
        self,
        question: str,
        answers: dict,
        *,
        previous: dict | None = None,
        dst_path: str = ".",
    ) -> str:
        """Evaluate a question's validator: Jinja expression and return stripped refusal or ''."""
        spec = self.config[question]
        if "validator" not in spec:
            raise ValueError(f"Question {question!r} has no validator")
        env = self.env(has_previous=previous is not None)
        data = self.evaluate(answers, previous=previous, dst_path=dst_path, until=question)
        if question not in data and "default" in spec:
            data[question] = self.eval_default(question, data, env=env)
        return env.from_string(str(spec["validator"])).render(data).strip()

    def render_template_file(
        self,
        rel_path: str | Path,
        answers: dict,
        *,
        previous: dict | None = None,
        dst_path: str = ".",
    ) -> str:
        """Render a .jinja file under template/ using Copier's _envops and FileSystemLoader(ROOT)."""
        rel = Path(rel_path)
        if not (self.root / rel).is_file():
            subdir = self.config.get("_subdirectory", "template")
            rel = Path(subdir) / rel
        env = self.env(has_previous=previous is not None)
        data = self.evaluate(answers, previous=previous, dst_path=dst_path)
        return env.get_template(rel.as_posix()).render(data)
