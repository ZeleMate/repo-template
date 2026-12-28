"""Shared Copier config and Jinja evaluation helpers for template tests."""

import json
from pathlib import Path
from types import SimpleNamespace

import yaml
from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: Path = ROOT / "copier.yml") -> dict:
    return yaml.safe_load(path.read_text())


def make_env(config: dict, *, has_previous: bool = False) -> Environment:
    """Build the template's Jinja environment with Copier's fileglob filter stubbed."""
    env = Environment(undefined=StrictUndefined, **config["_envops"])
    env.filters["fileglob"] = (lambda path: [path]) if has_previous else (lambda _: [])
    return env


def base_context(*, dst_path: str = ".", previous: dict | None = None) -> dict:
    return {
        "_copier_conf": SimpleNamespace(dst_path=dst_path),
        "_external_data": {"previous": previous},
    }


def render_field(env: Environment, config: dict, question: str, data: dict, field: str = "default") -> str:
    return env.from_string(str(config[question][field])).render(data)


def eval_default(env: Environment, config: dict, question: str, data: dict):
    rendered = render_field(env, config, question, data)
    kind = config[question].get("type")
    if kind == "json":
        return json.loads(rendered)
    if kind == "bool":
        return yaml.safe_load(rendered)
    return rendered


def evaluate_defaults(env: Environment, config: dict, answers: dict, *, previous: dict | None = None) -> dict:
    """Fill computed questions and skipped boolean defaults in Copier's declaration order."""
    data = base_context(previous=previous) | answers
    for name, question in config.items():
        if name.startswith("_") or name in data or "default" not in question:
            continue
        if question.get("when") is False or question.get("type") == "bool":
            data[name] = eval_default(env, config, name, data)
    return data
