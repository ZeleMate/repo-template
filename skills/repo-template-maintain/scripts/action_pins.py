"""Template-pins inventory, verification, and central-pin updates.

Pure Python 3.10+ stdlib so the maintenance skill runs standalone and offline-capable
without third-party packages. Run from the template root (or pass a root path).
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

KEY = re.compile(r"""^\s*(?:-\s+)?(?:uses|"uses"|'uses')\s*:\s*""")
FLOW_KEY = re.compile(r"""(?:[{,]|%\])\s*['"]?uses['"]?\s*:""")
REMOTE = re.compile(
    r"""(?P<quote>['"]?)(?P<target>[\w.-]+/[\w.-]+(?:/[\w.-]+)*)@"""
    r"(?P<sha>[a-f0-9]{40})(?P=quote)\s+#\s*(?P<tag>v?\d+\.\d+\.\d+)\s*",
    re.ASCII,
)
LOCAL_REF = re.compile(r"""^(['"]?)(?:\./|\$/)[\w./-]+\1$""")

SEMVER_TAG = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")
COMMIT_SHA = re.compile(r"^[0-9a-f]{40}$")
VERSION_PATTERN = re.compile(r"^v?(\d+(?:\.\d+)*)(?:[.-]?([A-Za-z][A-Za-z0-9.-]*))?$")
PRERELEASE_TOKEN = re.compile(r"\d+|[A-Za-z]+")

HOOK_CONFIG_FILES = (".pre-commit-config.yaml", "template/.pre-commit-config.yaml.jinja")
HOOK_REPO_LINE = re.compile(r"^\s*(?:-\s+)?repo:\s*(\S+)")
GITHUB_REPO_URL = re.compile(r"^https://github\.com/([^/\s]+/[^/\s#]+?)(?:\.git)?/?$")
HOOK_REV_LINE = re.compile(r"^\s*rev:\s*([0-9a-f]{40})\s+#\s*frozen:\s*(\S+)\s*$")

BINARY_REPOS: dict[str, str] = {
    "ACTIONLINT_VERSION": "rhysd/actionlint",
    "OSV_VERSION": "google/osv-scanner",
    "GITLEAKS_VERSION": "gitleaks/gitleaks",
    "GOLANGCI_LINT_VERSION": "golangci/golangci-lint",
}
GENERAL_BINARY_PATTERN = re.compile(r'\b(ACTIONLINT_VERSION|OSV_VERSION|GITLEAKS_VERSION):\s*"([^"]+)"')
GOLANGCI_LINT_PATTERN = re.compile(r'\bGOLANGCI_LINT_VERSION:\s*"([^"]+)"')

CLI_TOOL_DIRS = ("template", "scripts", ".github")
CLI_TOOL_PATTERN = re.compile(r"\b(uvx|pnpm dlx|npx) ([a-z0-9_-]+)@([0-9][0-9.]*)")

COPIER_FLOOR_PATTERN = re.compile(r'"copier>=([0-9][0-9.]*)"')
MIN_COPIER_PATTERN = re.compile(
    r'^_min_copier_version:\s*"?([0-9]+(?:\.[0-9]+)*)"?\s*(?:#.*)?$', re.MULTILINE
)
SKILL_COPIER_PATTERN = re.compile(r"\buvx [^\n`]*?copier@([0-9][0-9.]*)")

TOOLCHAIN_DEFAULT_KEYS = (
    "python_version",
    "node_version",
    "rust_toolchain",
    "rust_msrv",
    "go_version",
)
YAML_TOP_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(.*)$")
YAML_CHILD_KEY = re.compile(r"^([ \t]+)([A-Za-z_][A-Za-z0-9_-]*):(.*)$")
YAML_BLOCK_SCALAR = re.compile(r"^[|>][+-]?\d*(?:\s+#.*)?$")


class UsageError(ValueError):
    """CLI usage or input format error (exit code 2)."""


class UpstreamLookupError(RuntimeError):
    """Fatal upstream lookup failure such as auth, network, or unexpected HTTP status."""


@dataclass(frozen=True)
class Pin:
    path: Path
    line: int
    target: str
    sha: str
    tag: str

    @property
    def repo(self) -> str:
        return "/".join(self.target.split("/")[:2])

    @property
    def central(self) -> bool:
        return self.path.is_relative_to("template/.github/workflows") and "/.github/workflows/" in self.target


@dataclass(frozen=True)
class HookPin:
    path: Path
    line: int
    repo: str
    sha: str
    version: str


@dataclass(frozen=True)
class BinaryPin:
    env_var: str
    repo: str
    version: str
    note: str
    paths: tuple[Path, ...]


@dataclass(frozen=True)
class CliToolPin:
    runner: str
    name: str
    version: str
    paths: tuple[Path, ...]


@dataclass(frozen=True)
class SkillCopierPin:
    path: Path
    line: int
    command: str
    version: str


@dataclass(frozen=True)
class CopierPins:
    floor: str | None
    min_version: str | None
    dev_tools_version: str | None
    skill_pins: tuple[SkillCopierPin, ...]


@dataclass(frozen=True)
class TemplatePins:
    actions: tuple[Pin, ...]
    hooks: tuple[HookPin, ...]
    binaries: tuple[BinaryPin, ...]
    cli_tools: tuple[CliToolPin, ...]
    dev_tools: dict[str, str]
    copier: CopierPins
    toolchain_defaults: dict[str, str]
    newest_versions: dict[str, str]


@dataclass(frozen=True)
class ActionPinCheckResult:
    checked: int
    errors: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors


class UpstreamLookup(Protocol):
    """Adapter seam for every upstream registry, Git, and GitHub API query."""

    def check_github_auth(self) -> None: ...
    def resolve_commit(self, repo: str, sha: str) -> str | None: ...
    def resolve_tag_commit(self, repo: str, tag: str) -> str | None: ...
    def list_remote_tag_refs(self, repo: str, tag: str) -> list[tuple[str, str]]: ...
    def latest_github_release(self, repo: str) -> str: ...
    def latest_pypi_version(self, package: str) -> str: ...
    def latest_npm_version(self, package: str) -> str: ...
    def latest_go_minor(self) -> str: ...


class ProductionUpstreamLookup:
    """Production upstream lookup using gh, git ls-remote, and HTTPS JSON endpoints."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout
        self._github_latest: dict[str, str] = {}
        self._pypi_latest: dict[str, str] = {}
        self._npm_latest: dict[str, str] = {}
        self._go_latest: str | None = None

    def _run(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(args, check=False, capture_output=True, text=True)
        except FileNotFoundError as error:
            raise UpstreamLookupError(f"{args[0]} CLI not found") from error

    def _gh_api_jq(self, endpoint: str, jq_expr: str) -> str | None:
        result = self._run(["gh", "api", endpoint, "--jq", jq_expr])
        if result.returncode == 0:
            return result.stdout.strip()
        output = "\n".join(part for part in (result.stderr.strip(), result.stdout.strip()) if part)
        if "(HTTP 404)" in output or "(HTTP 422)" in output:
            return None
        raise UpstreamLookupError(f"gh api {endpoint}: {output}")

    def check_github_auth(self) -> None:
        result = self._run(["gh", "api", "rate_limit", "--silent"])
        if result.returncode != 0:
            raise UpstreamLookupError("needs an authenticated gh")

    def resolve_commit(self, repo: str, sha: str) -> str | None:
        return self._gh_api_jq(f"repos/{repo}/git/commits/{sha}", ".sha")

    def resolve_tag_commit(self, repo: str, tag: str) -> str | None:
        return self._gh_api_jq(f"repos/{repo}/commits/{tag}", ".sha")

    def list_remote_tag_refs(self, repo: str, tag: str) -> list[tuple[str, str]]:
        url = f"https://github.com/{repo}.git"
        result = self._run(["git", "ls-remote", url, f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"])
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip()
            raise UpstreamLookupError(f"git ls-remote {url}: {detail}")
        refs: list[tuple[str, str]] = []
        for line in result.stdout.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                refs.append((parts[0], parts[1]))
        return refs

    def latest_github_release(self, repo: str) -> str:
        if repo in self._github_latest:
            return self._github_latest[repo]
        latest = self._resolve_latest_github_release(repo)
        self._github_latest[repo] = latest
        return latest

    def _resolve_latest_github_release(self, repo: str) -> str:
        # A moving tag such as v1 says nothing about the newest version, so require X.Y.Z.
        try:
            release = self._run(["gh", "api", f"repos/{repo}/releases/latest", "--jq", ".tag_name"])
        except UpstreamLookupError:
            release = None
        if release and release.returncode == 0:
            tag = release.stdout.strip()
            if tag.count(".") >= 2:
                return tag

        try:
            ls_remote = self._run(["git", "ls-remote", "--tags", "--refs", f"https://github.com/{repo}"])
        except UpstreamLookupError:
            ls_remote = None
        if ls_remote and ls_remote.returncode == 0:
            semver_tags: list[str] = []
            for line in ls_remote.stdout.splitlines():
                _, _, tag = line.partition("refs/tags/")
                if re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", tag):
                    semver_tags.append(tag)
            if semver_tags:
                return max(semver_tags, key=functools.cmp_to_key(compare_versions))

        try:
            tags = self._run(["gh", "api", f"repos/{repo}/tags", "--jq", ".[0].name"])
        except UpstreamLookupError:
            tags = None
        if tags and tags.returncode == 0:
            first = tags.stdout.strip()
            if first:
                return first

        return "?"

    def _fetch_json(self, url: str) -> object | None:
        if not url.startswith("https://"):
            raise ValueError(f"refusing non-HTTPS URL: {url}")
        request = urllib.request.Request(url, headers={"User-Agent": "repo-template-action-pins"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (OSError, urllib.error.URLError, ValueError):
            return None

    def latest_pypi_version(self, package: str) -> str:
        if package in self._pypi_latest:
            return self._pypi_latest[package]
        quoted = urllib.parse.quote(package, safe="")
        data = self._fetch_json(f"https://pypi.org/pypi/{quoted}/json")
        version = "?"
        if isinstance(data, dict):
            info = data.get("info")
            if isinstance(info, dict) and isinstance(info.get("version"), str) and info["version"]:
                version = info["version"]
        self._pypi_latest[package] = version
        return version

    def latest_npm_version(self, package: str) -> str:
        if package in self._npm_latest:
            return self._npm_latest[package]
        quoted = urllib.parse.quote(package, safe="@/")
        data = self._fetch_json(f"https://registry.npmjs.org/{quoted}/latest")
        version = "?"
        if isinstance(data, dict) and isinstance(data.get("version"), str) and data["version"]:
            version = data["version"]
        self._npm_latest[package] = version
        return version

    def latest_go_minor(self) -> str:
        if self._go_latest is not None:
            return self._go_latest
        data = self._fetch_json("https://go.dev/dl/?mode=json")
        version = "?"
        if isinstance(data, list) and data and isinstance(data[0], dict):
            raw = str(data[0].get("version") or "")
            match = re.match(r"^go([0-9]+\.[0-9]+)", raw)
            if match:
                version = match.group(1)
        self._go_latest = version
        return version


def _parse_version(raw: str) -> tuple[tuple[int, ...], bool, tuple[tuple[int, int | str], ...]]:
    cleaned = raw.strip()
    match = VERSION_PATTERN.fullmatch(cleaned)
    if not match:
        raise ValueError(f"invalid version: {raw!r}")
    core = tuple(int(part) for part in match.group(1).split("."))
    suffix = match.group(2)
    if suffix is None:
        return core, True, ()
    tokens: list[tuple[int, int | str]] = []
    for token in PRERELEASE_TOKEN.findall(suffix):
        if token.isdigit():
            tokens.append((0, int(token)))
        else:
            tokens.append((1, token.lower()))
    return core, False, tuple(tokens)


def compare_versions(left: str, right: str) -> int:
    """Compare two version strings numerically, handling optional leading 'v' and prereleases."""
    left_core, left_final, left_pre = _parse_version(left)
    right_core, right_final, right_pre = _parse_version(right)
    width = max(len(left_core), len(right_core))
    left_padded = left_core + (0,) * (width - len(left_core))
    right_padded = right_core + (0,) * (width - len(right_core))
    if left_padded != right_padded:
        return -1 if left_padded < right_padded else 1
    if left_final != right_final:
        return 1 if left_final else -1
    if left_pre != right_pre:
        return -1 if left_pre < right_pre else 1
    return 0


def is_update_available(current: str, latest: str) -> bool:
    """Return True when latest is a valid version strictly newer than current."""
    if not current or not latest or current in ("?", "-") or latest in ("?", "-"):
        return False
    try:
        _parse_version(latest)
    except ValueError:
        return False
    parts = [part.strip() for part in current.split(",") if part.strip()]
    if not parts:
        return False
    for part in parts:
        try:
            if compare_versions(part, latest) < 0:
                return True
        except ValueError:
            continue
    return False


def parse(path: Path, text: str) -> Iterator[Pin]:
    """Parse all external GitHub Actions / reusable workflow uses: lines from a file."""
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
        if LOCAL_REF.fullmatch(_strip_inline_comment(value)):
            continue
        match = REMOTE.fullmatch(value)
        if not match:
            raise ValueError(f"{path}:{number}: expected owner/repo[/path]@<40-char SHA>  # vX.Y.Z")
        yield Pin(path, number, *match.group("target", "sha", "tag"))


def inventory(root: Path = Path(".")) -> list[Pin]:
    """Discover and validate all external GitHub Actions pins under .github/ and template/."""
    files: set[Path] = set()
    for base in (root / ".github", root / "template"):
        if not base.is_dir():
            continue
        workflows = base / "workflows" if base.name == ".github" else base / ".github/workflows"
        if workflows.is_dir():
            files.update(p for p in workflows.glob("*") if p.is_file() and re.search(r"\.ya?ml\b", p.name))
        files.update(
            p
            for p in base.rglob("action.y*")
            if p.is_file() and re.fullmatch(r"action\.ya?ml(?:\.jinja)?", p.name)
        )
    pins = [
        pin
        for path in sorted(files)
        for pin in parse(path.relative_to(root), path.read_text(encoding="utf-8"))
    ]
    if not pins:
        raise ValueError("no external actions found")
    return pins


def central_calls(pins: Sequence[Pin]) -> list[Pin]:
    """Return every central workflow call and verify they agree on one repo, SHA, and vX.Y.Z tag."""
    calls = [pin for pin in pins if pin.central]
    if not calls:
        raise ValueError("no central workflow calls found")
    if len({(p.repo, p.sha, p.tag) for p in calls}) != 1 or not SEMVER_TAG.fullmatch(calls[0].tag):
        raise ValueError(
            "expected one central repo, SHA and vX.Y.Z tag across all calls:\n"
            + "\n".join(f"{p.path}:{p.line}: {p.repo}@{p.sha} # {p.tag}" for p in calls)
        )
    return calls


def _iter_files(root: Path, relative_dirs: Sequence[str]) -> Iterator[Path]:
    for rel in relative_dirs:
        base = root / rel
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                yield path


def discover_hooks(root: Path = Path(".")) -> list[HookPin]:
    """Discover pinned pre-commit hooks from root and template pre-commit configs."""
    hooks: list[HookPin] = []
    for rel in HOOK_CONFIG_FILES:
        path = root / rel
        if not path.is_file():
            continue
        current_repo: str | None = None
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            repo_match = HOOK_REPO_LINE.match(line)
            if repo_match:
                url_match = GITHUB_REPO_URL.fullmatch(repo_match.group(1))
                current_repo = url_match.group(1) if url_match else None
                continue
            if current_repo is None:
                continue
            rev_match = HOOK_REV_LINE.match(line)
            if rev_match:
                hooks.append(
                    HookPin(
                        path=Path(rel),
                        line=number,
                        repo=current_repo,
                        sha=rev_match.group(1),
                        version=rev_match.group(2),
                    )
                )
    return hooks


def discover_binaries(root: Path = Path(".")) -> list[BinaryPin]:
    """Discover checksum-verified scanner and linter binary version env pairs."""
    general: dict[tuple[str, str], set[Path]] = defaultdict(set)
    for path in _iter_files(root, ("template", ".github/workflows")):
        rel = path.relative_to(root)
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in GENERAL_BINARY_PATTERN.finditer(text):
            general[match.group(1), match.group(2)].add(rel)

    binaries = [
        BinaryPin(
            env_var=env_var,
            repo=BINARY_REPOS[env_var],
            version=version,
            note="update the SHA256 too",
            paths=tuple(sorted(paths)),
        )
        for (env_var, version), paths in sorted(general.items())
    ]

    ci_workflow = root / ".github/workflows/ci.yml"
    if ci_workflow.is_file():
        match = GOLANGCI_LINT_PATTERN.search(ci_workflow.read_text(encoding="utf-8", errors="ignore"))
        if match:
            binaries.append(
                BinaryPin(
                    env_var="GOLANGCI_LINT_VERSION",
                    repo=BINARY_REPOS["GOLANGCI_LINT_VERSION"],
                    version=match.group(1),
                    note=".github/workflows/ci.yml (match central go.yml; update the SHA256 too)",
                    paths=(Path(".github/workflows/ci.yml"),),
                )
            )
    return binaries


def discover_cli_tools(root: Path = Path(".")) -> list[CliToolPin]:
    """Discover versioned CLI tools invoked via uvx, pnpm dlx, or npx."""
    found: dict[tuple[str, str, str], set[Path]] = defaultdict(set)
    for path in _iter_files(root, CLI_TOOL_DIRS):
        rel = path.relative_to(root)
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in CLI_TOOL_PATTERN.finditer(text):
            raw_runner, name, version = match.groups()
            runner = "pnpm-dlx" if raw_runner == "pnpm dlx" else raw_runner
            found[runner, name, version].add(rel)
    return [
        CliToolPin(runner=runner, name=name, version=version, paths=tuple(sorted(paths)))
        for (runner, name, version), paths in sorted(found.items())
    ]


def discover_dev_tools(root: Path = Path(".")) -> dict[str, str]:
    """Read pinned development tools from scripts/dev-tools.json."""
    path = root / "scripts/dev-tools.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in data.items()
    ):
        raise ValueError(f"{path}: expected a JSON object mapping tool names to version strings")
    return dict(data)


def discover_copier_pins(root: Path = Path(".")) -> CopierPins:
    """Discover Copier version pins across pyproject floor, copier.yml, dev-tools.json, and skills/."""
    floor: str | None = None
    pyproject = root / "template/.copier/pyproject.toml.jinja"
    if pyproject.is_file():
        match = COPIER_FLOOR_PATTERN.search(pyproject.read_text(encoding="utf-8"))
        if match:
            floor = match.group(1)

    min_version: str | None = None
    copier_yml = root / "copier.yml"
    if copier_yml.is_file():
        match = MIN_COPIER_PATTERN.search(copier_yml.read_text(encoding="utf-8"))
        if match:
            min_version = match.group(1)

    dev_tools_version = discover_dev_tools(root).get("copier")

    skill_pins: list[SkillCopierPin] = []
    for path in _iter_files(root, ("skills",)):
        rel = path.relative_to(root)
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            for match in SKILL_COPIER_PATTERN.finditer(line):
                skill_pins.append(
                    SkillCopierPin(
                        path=rel,
                        line=number,
                        command=match.group(0),
                        version=match.group(1),
                    )
                )

    return CopierPins(
        floor=floor,
        min_version=min_version,
        dev_tools_version=dev_tools_version,
        skill_pins=tuple(skill_pins),
    )


def _strip_inline_comment(value: str) -> str:
    """Strip an inline `# ...` YAML comment preceded by whitespace without regex backtracking."""
    for index, char in enumerate(value):
        if char == "#" and index > 0 and value[index - 1].isspace():
            return value[:index].rstrip()
    return value.rstrip()


def _parse_yaml_scalar(raw: str) -> str:
    value = raw.strip()
    if not value:
        return ""
    if value[0] in ('"', "'"):
        quote = value[0]
        end = value.find(quote, 1)
        if end == -1:
            raise ValueError(f"unterminated quoted YAML scalar: {raw!r}")
        return value[1:end]
    return _strip_inline_comment(value)


def parse_copier_defaults(text: str) -> dict[str, str]:
    """Extract scalar `default:` values for top-level questions in copier.yml without PyYAML."""
    defaults: dict[str, str] = {}
    current_key: str | None = None
    section_indent: int | None = None
    block_indent: int | None = None

    for line in text.splitlines():
        stripped = line.strip()
        if block_indent is not None:
            if not stripped:
                continue
            indent = len(line) - len(line.lstrip(" "))
            if indent > block_indent:
                continue
            block_indent = None

        if not stripped or stripped.startswith("#"):
            continue

        if not line[0].isspace():
            top_match = YAML_TOP_KEY.match(line)
            if top_match:
                current_key = top_match.group(1)
                section_indent = None
                if YAML_BLOCK_SCALAR.fullmatch(top_match.group(2).strip()):
                    block_indent = 0
            else:
                current_key = None
                section_indent = None
            continue

        if current_key is None:
            continue

        child_match = YAML_CHILD_KEY.match(line)
        if not child_match:
            continue

        indent = len(child_match.group(1))
        field = child_match.group(2)
        raw_value = child_match.group(3).strip()

        if section_indent is None:
            section_indent = indent
        if indent > section_indent:
            continue
        if indent < section_indent:
            section_indent = indent

        if YAML_BLOCK_SCALAR.fullmatch(raw_value):
            block_indent = indent
            continue

        if field == "default":
            defaults[current_key] = _parse_yaml_scalar(raw_value)

    return defaults


def discover_toolchain_defaults(
    root: Path = Path("."),
    keys: Sequence[str] = TOOLCHAIN_DEFAULT_KEYS,
) -> dict[str, str]:
    """Read toolchain question defaults from copier.yml using pure stdlib parsing."""
    path = root / "copier.yml"
    defaults = parse_copier_defaults(path.read_text(encoding="utf-8"))
    result: dict[str, str] = {}
    for key in keys:
        if key not in defaults or not defaults[key]:
            raise ValueError(f"missing default for {key!r} in {path}")
        result[key] = defaults[key]
    return result


def discover_newest_versions(root: Path = Path(".")) -> dict[str, str]:
    """Read newest known language versions from includes/languages.json."""
    path = root / "includes/languages.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    newest: dict[str, str] = {}
    for lang, profile in data.items():
        if isinstance(profile, dict) and isinstance(profile.get("newest"), str) and profile["newest"]:
            newest[lang] = profile["newest"]
    return newest


def discover_all(root: Path = Path(".")) -> TemplatePins:
    """Discover all 8 pin categories across the template checkout."""
    return TemplatePins(
        actions=tuple(inventory(root)),
        hooks=tuple(discover_hooks(root)),
        binaries=tuple(discover_binaries(root)),
        cli_tools=tuple(discover_cli_tools(root)),
        dev_tools=discover_dev_tools(root),
        copier=discover_copier_pins(root),
        toolchain_defaults=discover_toolchain_defaults(root),
        newest_versions=discover_newest_versions(root),
    )


def format_row(kind: str, name: str, current: str, latest: str, where: str) -> str:
    """Format one aligned row of the pin inventory report, flagging available updates."""
    flag = "  <- update" if is_update_available(current, latest) else ""
    return f"{kind:<8} {name:<44} {current:<12} {latest:<12} {where}{flag}"


def render_pin_report(root: Path = Path("."), lookup: UpstreamLookup | None = None) -> str:
    """Render the full human-readable pin report comparing pinned versions against upstream."""
    if not (root / "copier.yml").is_file():
        raise UsageError(f"{root} has no copier.yml; pass the template root")
    adapter = lookup or ProductionUpstreamLookup()
    pins = discover_all(root)

    lines: list[str] = [f"{'KIND':<8} {'NAME':<44} {'CURRENT':<12} {'LATEST':<12} FILES"]

    lines.append("# GitHub Actions (uses: owner/repo@sha  # version)")
    action_files: dict[tuple[str, str], set[Path]] = defaultdict(set)
    for pin in pins.actions:
        action_files[pin.target, pin.tag].add(pin.path)
    for (target, tag), paths in sorted(action_files.items()):
        repo = "/".join(target.split("/")[:2])
        lines.append(
            format_row("action", target, tag, adapter.latest_github_release(repo), f"{len(paths)} file(s)")
        )

    lines.append("# pre-commit hooks (rev: sha  # frozen: version)")
    for hook in pins.hooks:
        lines.append(
            format_row(
                "hook",
                hook.repo,
                hook.version,
                adapter.latest_github_release(hook.repo),
                str(hook.path),
            )
        )

    lines.append("# checksum-verified binaries (VERSION + SHA256 env pairs)")
    lines.append(
        "#   (Gitleaks and OSV-Scanner are pinned in ZeleMate/workflows, security.yml, since the central workflows;"
    )
    lines.append(
        "#    golangci-lint in its go.yml, and govulncheck and gocover-cobertura in its tools/go/go.mod)"
    )
    for binary in pins.binaries:
        current = binary.version if binary.version.startswith("v") else f"v{binary.version}"
        lines.append(
            format_row(
                "binary", binary.repo, current, adapter.latest_github_release(binary.repo), binary.note
            )
        )

    lines.append("# tools run by version (uvx tool@version from PyPI, pnpm dlx/npx tool@version from npm)")
    for tool in pins.cli_tools:
        latest = (
            adapter.latest_pypi_version(tool.name)
            if tool.runner == "uvx"
            else adapter.latest_npm_version(tool.name)
        )
        lines.append(
            format_row(
                "tool", f"{tool.name} ({tool.runner})", tool.version, latest, f"{len(tool.paths)} file(s)"
            )
        )
    for tool_name, version in pins.dev_tools.items():
        lines.append(
            format_row(
                "tool",
                f"{tool_name} (development)",
                version,
                adapter.latest_pypi_version(tool_name),
                "scripts/dev-tools.json",
            )
        )

    lines.append(
        "# Copier (generated repos lock it in .copier/uv.lock, which Dependabot moves; these are the floors)"
    )
    copier_latest = adapter.latest_pypi_version("copier")
    copier_floor = pins.copier.floor or "?"
    lines.append(
        format_row(
            "tool",
            "copier (.copier floor)",
            copier_floor,
            copier_latest,
            "template/.copier/pyproject.toml.jinja",
        )
    )
    skill_versions = ",".join(sorted({p.version for p in pins.copier.skill_pins})) or "?"
    lines.append(
        format_row(
            "tool",
            "copier (skills' uvx pin)",
            skill_versions,
            copier_latest,
            "skills/{repo-new,repo-adopt,repo-template-update} (SKILL.md and compare-update.sh: one version, at or above the floor)",
        )
    )
    min_copier = pins.copier.min_version or "?"
    floor_note = pins.copier.floor or "the tools floor"
    lines.append(
        format_row(
            "tool",
            "copier (_min_copier_version)",
            min_copier,
            "-",
            f"copier.yml (raise only for a new Copier feature; at most {floor_note})",
        )
    )

    lines.append("# toolchain defaults in copier.yml")
    for key, value in pins.toolchain_defaults.items():
        lines.append(format_row("default", key, value, "-", "copier.yml (check upstream support windows)"))

    if "python" in pins.newest_versions:
        lines.append(
            format_row(
                "default",
                "newest Python (CI matrix)",
                pins.newest_versions["python"],
                "-",
                "includes/languages.json",
            )
        )
    if "go" in pins.newest_versions:
        lines.append(
            format_row(
                "default",
                "newest Go (CI matrix, release builds)",
                pins.newest_versions["go"],
                adapter.latest_go_minor(),
                "includes/languages.json (move central golangci-lint first)",
            )
        )

    return "\n".join(lines)


def verify_action_pins(root: Path = Path("."), lookup: UpstreamLookup | None = None) -> ActionPinCheckResult:
    """Verify every external action pin is a commit SHA matching its version tag comment."""
    # Validate every external reference locally before making any network calls.
    pins = inventory(root)
    unique = sorted({(p.repo, p.sha, p.tag) for p in pins})
    adapter = lookup or ProductionUpstreamLookup()
    adapter.check_github_auth()

    errors: list[str] = []
    for repo, sha, tag in unique:
        got = adapter.resolve_commit(repo, sha)
        if got != sha:
            errors.append(
                f"{repo}@{sha}  # {tag}: not a commit (a tag object's SHA, or gone). "
                f"Use: gh api repos/{repo}/commits/<tag> --jq .sha"
            )
            continue
        want = adapter.resolve_tag_commit(repo, tag)
        if want != sha:
            errors.append(f"{repo}@{sha}  # {tag}: {tag} is {want or 'missing'}")

    return ActionPinCheckResult(checked=len(unique), errors=tuple(errors))


def dereference_tag(refs: Sequence[tuple[str, str]], tag: str) -> str | None:
    """Resolve a tag from git ls-remote output, preferring annotated-tag peel refs/tags/<tag>^{}."""
    peeled_ref = f"refs/tags/{tag}^{{}}"
    direct_ref = f"refs/tags/{tag}"
    direct_sha: str | None = None
    for sha, ref in refs:
        if ref == peeled_ref:
            return sha
        if ref == direct_ref and direct_sha is None:
            direct_sha = sha
    return direct_sha


def rewrite(calls: Sequence[Pin], sha: str, tag: str, root: Path = Path(".")) -> None:
    """Rewrite all central workflow calls in place after validating every edit in memory."""
    if not COMMIT_SHA.fullmatch(sha) or not SEMVER_TAG.fullmatch(tag):
        raise ValueError("invalid central SHA or tag")
    edits: dict[Path, list[str]] = {}
    for pin in calls:
        full_path = root / pin.path
        if full_path not in edits:
            edits[full_path] = full_path.read_text(encoding="utf-8").splitlines(keepends=True)
        lines = edits[full_path]
        line = lines[pin.line - 1]
        if list(parse(pin.path, line)) != [replace(pin, line=1)]:
            raise ValueError(f"{pin.path}:{pin.line}: pin changed since discovery")
        prefix, sep, comment = line.partition("#")
        lines[pin.line - 1] = prefix.replace("@" + pin.sha, "@" + sha) + sep + comment.replace(pin.tag, tag)
    for full_path, lines in edits.items():
        full_path.write_text("".join(lines), encoding="utf-8")


def bump_central_pin(
    tag: str,
    *,
    force: bool = False,
    root: Path = Path("."),
    lookup: UpstreamLookup | None = None,
) -> list[Pin]:
    """Resolve a central release tag, refuse downgrades unless forced, rewrite, and verify."""
    if not SEMVER_TAG.fullmatch(tag):
        raise UsageError("usage: bump-central-pin.sh vX.Y.Z [--force]")

    calls = central_calls(inventory(root))
    central_repo = calls[0].repo
    current_tag = calls[0].tag

    if not force and compare_versions(tag, current_tag) < 0:
        raise ValueError(f"refusing to move the pin back from {current_tag} to {tag} (pass --force)")

    adapter = lookup or ProductionUpstreamLookup()
    refs = adapter.list_remote_tag_refs(central_repo, tag)
    sha = dereference_tag(refs, tag)
    if sha is None or not COMMIT_SHA.fullmatch(sha):
        raise ValueError(f"tag {tag} not found in https://github.com/{central_repo}.git")

    rewrite(calls, sha, tag, root=root)

    verified = central_calls(inventory(root))
    first = verified[0]
    if len(verified) != len(calls) or first.repo != central_repo or first.sha != sha or first.tag != tag:
        raise ValueError("central pins failed post-rewrite consistency check")
    return verified


def _format_central_summary(calls: Sequence[Pin]) -> str:
    first = calls[0]
    return f"central pins agree: {first.repo} {first.sha} {first.tag} ({len(calls)} calls)"


def main(argv: Sequence[str] | None = None, lookup: UpstreamLookup | None = None) -> int:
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
    commands.add_parser("report")
    commands.add_parser("check-actions")
    bump = commands.add_parser("bump-central")
    bump.add_argument("tag", nargs="?", default="")
    bump.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "report":
        print(render_pin_report(Path("."), lookup=lookup))
        return 0

    if args.command == "check-actions":
        try:
            result = verify_action_pins(Path("."), lookup=lookup)
        except UpstreamLookupError as error:
            print(f"check-action-pins: {error}", file=sys.stderr)
            return 2
        for error in result.errors:
            print(error, file=sys.stderr)
        if not result.ok:
            return 1
        print(f"action pins are commits matching their version comments: {result.checked} pins")
        return 0

    if args.command == "bump-central":
        verified = bump_central_pin(args.tag, force=args.force, root=Path("."), lookup=lookup)
        print(_format_central_summary(verified))
        return 0

    pins = inventory()
    if args.command == "verify":
        for row in sorted({(p.repo, p.sha, p.tag) for p in pins}):
            print(*row)
        return 0

    if args.command == "list":
        files: dict[tuple[str, str], set[Path]] = defaultdict(set)
        for pin in pins:
            files[pin.target, pin.tag].add(pin.path)
        for (target, tag), paths in sorted(files.items()):
            print(target, tag, len(paths))
        return 0

    calls = central_calls(pins)
    if args.command == "rewrite":
        rewrite(calls, args.sha, args.tag)
    elif args.field:
        print(getattr(calls[0], args.field))
    else:
        print(_format_central_summary(calls))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except UsageError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2) from error
    except UpstreamLookupError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2) from error
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
