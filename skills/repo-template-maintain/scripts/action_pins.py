"""One inventory of external actions and reusable workflows, including raw Jinja files.

The maintenance skill ships this module so it can also inspect another template checkout.
Run from the template root. External calls use a literal, single-line uses key and tag comment.
"""

import argparse
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

KEY = re.compile(r"""^\s*(?:-\s+)?(?:uses|"uses"|'uses')\s*:\s*""")
FLOW_KEY = re.compile(r"""(?:[{,]|%\])\s*['"]?uses['"]?\s*:""")
REMOTE = re.compile(
    r"""(?P<quote>['"]?)(?P<target>[\w.-]+/[\w.-]+(?:/[\w.-]+)*)@"""
    r"(?P<sha>[a-f0-9]{40})(?P=quote)\s+#\s*(?P<tag>v?\d+\.\d+\.\d+)\s*",
    re.ASCII,
)


@dataclass(frozen=True)
class Pin:
    path: Path
    line: int
    target: str
    sha: str
    tag: str

    @property
    def repo(self):
        return "/".join(self.target.split("/")[:2])

    @property
    def central(self):
        return self.path.is_relative_to("template/.github/workflows") and "/.github/workflows/" in self.target


def parse(path, text):
    # Raw template workflow names and bodies can both contain Jinja, so YAML
    # parsing belongs to the rendered-file tests. Fail closed on unsupported uses.
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        key = KEY.match(line)
        if not key:
            if FLOW_KEY.search(line):
                raise ValueError(f"{path}:{number}: put uses on its own line")
            continue
        value = line[key.end() :]
        if re.fullmatch(r"""(['"]?)(?:\./|\$/)[\w./-]+\1(?:\s+#.*)?\s*""", value):
            continue
        match = REMOTE.fullmatch(value)
        if not match:
            raise ValueError(f"{path}:{number}: expected owner/repo[/path]@<40-char SHA>  # vX.Y.Z")
        yield Pin(path, number, *match.group("target", "sha", "tag"))


def inventory():
    files = set()
    for root in (Path(".github"), Path("template")):
        workflows = root / "workflows" if root.name == ".github" else root / ".github/workflows"
        files.update(p for p in workflows.glob("*") if re.search(r"\.ya?ml\b", p.name))
        files.update(p for p in root.rglob("action.y*") if re.fullmatch(r"action\.ya?ml(?:\.jinja)?", p.name))
    pins = [pin for path in sorted(files) for pin in parse(path, path.read_text())]
    if not pins:
        raise ValueError("no external actions found")
    return pins


def central_calls(pins):
    calls = [pin for pin in pins if pin.central]
    if not calls:
        raise ValueError("no central workflow calls found")
    if len({(p.repo, p.sha, p.tag) for p in calls}) != 1 or not calls[0].tag.startswith("v"):
        raise ValueError(
            "expected one central repo, SHA and vX.Y.Z tag across all calls:\n"
            + "\n".join(f"{p.path}:{p.line}: {p.repo}@{p.sha} # {p.tag}" for p in calls)
        )
    return calls


def rewrite(calls, sha, tag):
    if not re.fullmatch("[a-f0-9]{40}", sha) or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("invalid central SHA or tag")
    edits = {}
    for pin in calls:
        if pin.path not in edits:
            edits[pin.path] = pin.path.read_text().splitlines(keepends=True)
        lines = edits[pin.path]
        line = lines[pin.line - 1]
        if list(parse(pin.path, line)) != [replace(pin, line=1)]:
            raise ValueError(f"{pin.path}:{pin.line}: pin changed since discovery")
        prefix, sep, comment = line.partition("#")
        lines[pin.line - 1] = prefix.replace("@" + pin.sha, "@" + sha) + sep + comment.replace(pin.tag, tag)
    for path, lines in edits.items():
        path.write_text("".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify")
    commands.add_parser("list")
    central = commands.add_parser("central")
    group = central.add_mutually_exclusive_group()
    for key in ("repo", "sha", "tag"):
        group.add_argument("--" + key, action="store_const", const=key, dest="field")
    update = commands.add_parser("rewrite")
    update.add_argument("sha")
    update.add_argument("tag")
    args = parser.parse_args()
    pins = inventory()
    if args.command == "verify":
        for row in sorted({(p.repo, p.sha, p.tag) for p in pins}):
            print(*row)
    elif args.command == "list":
        files = defaultdict(set)
        for pin in pins:
            files[pin.target, pin.tag].add(pin.path)
        for (target, tag), paths in sorted(files.items()):
            print(target, tag, len(paths))
    else:
        calls = central_calls(pins)
        first = calls[0]
        if args.command == "rewrite":
            rewrite(calls, args.sha, args.tag)
        elif args.field:
            print(getattr(first, args.field))
        else:
            print(f"central pins agree: {first.repo} {first.sha} {first.tag} ({len(calls)} calls)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
