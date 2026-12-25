"""Confirm that awkward free-text answers arrive intact in every target format."""

import ast
import json
import pathlib
import subprocess
import sys
import tomllib

d, desc, author = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]


def toml(f):
    return tomllib.loads((d / f).read_text())


py, rs, ts = (
    toml("python/pyproject.toml")["project"],
    toml("rust/Cargo.toml")["package"],
    json.loads((d / "typescript/package.json").read_text()),
)
line = next(
    line
    for line in (d / "scripts/bootstrap-github.sh").read_text().splitlines()
    if line.startswith("DESCRIPTION=")
)
sh = subprocess.run(
    ["bash", "-c", line + '\nprintf %s "$DESCRIPTION"'], cwd=d, capture_output=True, text=True, check=True
).stdout
got = {
    "pyproject description": (py["description"], desc),
    "pyproject author": (py["authors"][0]["name"], author),
    "Cargo.toml description": (rs["description"], desc),
    "package.json description": (ts["description"], desc),
    "package.json author": (ts["author"], author),
    "bootstrap description": (sh, desc),
    "Python docstring": (
        ast.get_docstring(ast.parse((d / "python/src/demo_app/__init__.py").read_text())),
        '"Demo" App.',
    ),
    "REUSE.toml copyright": (toml("REUSE.toml")["annotations"][0]["SPDX-FileCopyrightText"], author),
}
problems = [f"{k}: {have!r}, want {want!r}" for k, (have, want) in got.items() if have != want]
problems += ["the description ran as a command"] if (d / "pwned").exists() else []
sys.exit("\n".join(problems) or None)
