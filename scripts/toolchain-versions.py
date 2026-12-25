"""Read the same toolchain versions as the template for the test job."""

import json
import re
from pathlib import Path

import yaml

root = Path(__file__).resolve().parents[1]
questions = yaml.safe_load((root / "copier.yml").read_text())
profiles = json.loads((root / "includes/languages.json").read_text())
(package,) = (root / "template").glob("*/package.json.jinja")
(pnpm,) = re.findall(r'"packageManager":\s*"pnpm@([0-9.]+)"', package.read_text())
versions = {
    "pnpm": pnpm,
    "node": questions["node_version"]["default"],
    "rust": questions["rust_toolchain"]["default"],
    "go": profiles["go"]["newest"],
}
for name, value in versions.items():
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", value):
        raise SystemExit(f"Invalid {name} version: {value!r}")
    print(f"{name}={value}")
