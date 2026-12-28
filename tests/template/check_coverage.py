"""Measure coverage using recorded answers and the files Copier actually produced."""

import sys
from pathlib import Path

import yaml
from copier_context import ROOT, evaluate_defaults, load_config, make_env


def question_gaps(questions, records):
    for name, question in questions.items():
        if name.startswith("_") or question.get("when") is False:
            continue
        values = [answers[name] for answers in records if name in answers]
        if not values:
            yield f"{name}: never answered"
            continue
        if isinstance(question.get("when"), str) and len(values) == len(records):
            yield f"{name}: never skipped"
        choices = question.get("choices", [])
        if isinstance(choices, dict):
            choices = choices.values()
        if question.get("type") == "bool":
            choices = [True, False]
        if question.get("multiselect"):
            values = [item for selection in values for item in selection]
        for choice in choices:
            if choice not in values:
                yield f"{name}: missing {choice!r}"


def path_gaps(env, source, repos):
    # A missing parent does not exercise the false branch of a nested condition.
    for path in sorted(source.rglob("*")):
        if env.block_start_string not in path.name:
            continue
        relative = path.relative_to(source)
        parts = [env.from_string(part.removesuffix(".jinja")) for part in relative.parts]
        seen = set()
        for repo, data in repos.items():
            parent = repo
            for part in parts[:-1]:
                folder = part.render(data)
                if not folder:
                    break
                parent /= folder
            else:
                name = parts[-1].render(data)
                seen.add(bool(name))
                if name and not (parent / name).exists():
                    yield f"{repo.name}: missing {relative} rendered as {parent / name}"
        for state in (True, False):
            if state not in seen:
                yield f"{relative}: never {'included' if state else 'omitted'}"


def main(out, names):
    config = load_config()
    records = {out / name: yaml.safe_load((out / name / ".copier-answers.yml").read_text()) for name in names}
    env = make_env(config)
    repos = {repo: evaluate_defaults(env, config, answers) for repo, answers in records.items()}
    gaps = [*question_gaps(config, records.values()), *path_gaps(env, ROOT / "template", repos)]
    if gaps:
        raise SystemExit("Answer-set coverage gaps:\n" + "\n".join(gaps))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
