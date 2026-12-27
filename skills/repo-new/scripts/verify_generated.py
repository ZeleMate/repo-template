"""Local verification for a trusted generated repo. Run via verify-generated.sh."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import yaml

WORKFLOW_ERRORS = (OSError, KeyError, TypeError, ValueError, yaml.YAMLError)


@dataclass(frozen=True)
class Check:
    name: str
    run: str
    tool: str | None


@dataclass(frozen=True)
class Language:
    id: str
    directory: Path
    toolchain: str
    checks: list[Check]


def callers_path() -> str:
    """PATH without the entry uvx put first, so a check gets the user's python, not this script's."""
    entries = os.environ.get("PATH", os.defpath).split(os.pathsep)
    if sys.prefix != sys.base_prefix and entries[0] == str(Path(sys.executable).parent):
        entries.pop(0)
    return os.pathsep.join(entries)


def field(obj: dict, key: str) -> str:
    value = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"expected a non-empty string for {key!r}")
    return value


def read_answers(path: Path) -> tuple[list[str], str]:
    answers = yaml.safe_load(path.read_text())
    languages = answers.get("languages") if isinstance(answers, dict) else None
    if not isinstance(languages, list) or not all(
        isinstance(item, str) and item.strip() for item in languages
    ):
        raise ValueError("expected a list of language ids, or [] for a baseline repo")
    if len(set(languages)) != len(languages):
        raise ValueError("duplicate language in answers")
    return languages, str(answers.get("author_email") or "")


def read_profiles(repo: Path, languages: list[str]) -> list[Language]:
    """Validate the entire plan before running any profile command (ADR 0006)."""
    path = repo / ".github/language-profiles.json"
    if not languages and not path.exists():
        return []  # Baseline repos can predate language profiles.
    data = json.loads(path.read_text())
    profiles = data.get("languages") if isinstance(data, dict) else None
    if not isinstance(profiles, list) or [field(p, "id") for p in profiles] != languages:
        raise ValueError(f"expected profiles for {languages} in the order recorded by Copier")

    result = []
    for profile in profiles:
        name = profile["id"]
        folder = Path(field(profile, "dir"))
        directory = (repo / folder).resolve()
        if folder.is_absolute() or not directory.is_relative_to(repo) or not directory.is_dir():
            raise ValueError(f"{name}: expected an existing directory inside the repo, got {folder}")
        checks = profile.get("checks")
        if not isinstance(checks, list) or not checks:
            raise ValueError(f"{name}: expected a non-empty list of checks")
        commands = [
            Check(field(c, "name"), field(c, "run"), field(c, "tool") if "tool" in c else None)
            for c in checks
        ]
        result.append(Language(name, directory, field(profile, "toolchain"), commands))
    return result


class Checks:
    """Collect independent failures and keep command output bounded, even for builds."""

    def __init__(self, repo: Path):
        self.repo = repo
        self.failed = False

    def fail(self, name: str, reason: object) -> None:
        self.failed = True
        print(f"    FAIL {name}")
        print(f"         {reason}")

    def run(
        self,
        name: str,
        *args: str | Path,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        success: int = 0,
    ) -> bool:
        cwd = cwd or self.repo
        # Go tools trust PWD. When the caller came in through a symlink, actionlint would see the repo at
        # another path than its workflows and drop the rules in .github/actionlint.yaml.
        env = dict(env or os.environ, PWD=str(cwd))
        with tempfile.TemporaryFile(mode="w+t", errors="replace") as log:
            try:
                process = subprocess.run(
                    args,
                    check=False,
                    cwd=cwd,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            except OSError as error:
                self.fail(name, error)
                return False
            if process.returncode != success:
                self.fail(name, f"{args[0]} exited {process.returncode}")
                log.seek(0)
                for line in deque(log, maxlen=25):
                    print("         " + line.rstrip())
                return False
        print(f"    ok   {name}")
        return True


def check_languages(checks: Checks, profiles: list[Language]) -> None:
    # CI fails on a Go older than go.mod's floor instead of downloading a toolchain.
    env = dict(os.environ, GOTOOLCHAIN="local")
    for language in profiles:
        print(f"==> {language.id} ({language.directory})")
        if not shutil.which(language.toolchain):
            print(f"    skip ({language.toolchain} not installed)")
            continue
        for check in language.checks:
            if check.tool and not shutil.which(check.tool):
                print(f"    skip {check.name} ({check.tool} not installed)")
                continue
            # Only the profile's run field is shell code. Paths and tool names are data.
            checks.run(f"{check.name}: {check.run}", "sh", "-c", check.run, cwd=language.directory, env=env)


def workflow(path: Path) -> dict:
    # Preserve the literal key "on" instead of YAML 1.1's boolean True.
    data = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
    if not isinstance(data, dict):
        raise TypeError(f"{path}: expected a workflow")
    return data


def central_pin(ci: dict) -> tuple[str, str]:
    # Other jobs can move independently. Use the actual repo-lint call, even in a fork.
    call = field(ci["jobs"]["repo-lint"], "uses")
    match = re.fullmatch(
        r"([\w.-]+/[\w.-]+)/\.github/workflows/repo-lint\.yml@([0-9a-f]{40})", call, re.ASCII
    )
    if not match:
        raise ValueError("repo-lint must call a central workflow at a full SHA")
    return match.groups()


def pre_commit(checks: Checks, central: Path, tools: list, scratch: Path) -> None:
    try:
        config = workflow(central / ".github/workflows/repo-lint.yml")
        skip = field(config["on"]["workflow_call"]["inputs"]["skip-hooks"], "default")
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=False,
            cwd=checks.repo,
            capture_output=True,
            text=True,
        )
        if top.returncode and (checks.repo / ".git").exists():
            checks.fail("pre-commit hooks", top.stderr.strip())
            return
        if top.returncode or Path(top.stdout.rstrip("\n")).resolve() != checks.repo:
            print("    skip pre-commit (not its own git repo yet; the bootstrap script runs git init)")
            return

        # Include untracked files without changing the user's staged changes. Start from
        # their index so tracked files that now match .gitignore stay visible to hooks.
        index = subprocess.check_output(
            ["git", "rev-parse", "--git-path", "index"],
            cwd=checks.repo,
            text=True,
        )
        source = checks.repo / index.rstrip("\n")
        target = scratch / "index"
        if source.exists():
            shutil.copy2(source, target)  # Git compares file times with the index's
        env = dict(os.environ, GIT_INDEX_FILE=str(target), SKIP=skip)
        if checks.run("prepare pre-commit index", "git", "add", "-A", env=env):
            checks.run(f"pre-commit hooks (SKIP={skip})", *tools, "pre-commit", "run", "--all-files", env=env)
    except (*WORKFLOW_ERRORS, subprocess.CalledProcessError) as error:
        checks.fail("pre-commit hooks", error)


def check_semgrep(checks: Checks, ci: dict, tools: list) -> None:
    # Up to template v3.0.1 a separate security.yml held the weekly scan, with its own setting.
    weekly = checks.repo / ".github/workflows/security.yml"
    try:
        callers = [ci]
        if weekly.exists():
            callers.append(workflow(weekly))
        flags = [field(c["jobs"]["security"]["with"], "sast").lower() for c in callers]
        if set(flags) - {"true", "false"}:
            raise ValueError("expected true or false for the security workflow's sast input")
    except WORKFLOW_ERRORS as error:
        checks.fail("semgrep configuration", error)
        return
    if "true" in flags:
        config = ["--config", "p/default"]
        if (checks.repo / ".semgrep").is_dir():
            config.extend(["--config", ".semgrep"])
        checks.run(
            "semgrep (as in the central security workflow)",
            *tools,
            "semgrep",
            "scan",
            *config,
            "--error",
            "--metrics",
            "off",
            "--disable-version-check",
            "--quiet",
            ".",
            env=dict(os.environ, EIO_BACKEND="posix"),
        )


def check_central(checks: Checks, scratch: Path) -> None:
    workflows = checks.repo / ".github/workflows"
    try:
        ci = workflow(workflows / "ci.yml")
        repo, sha = central_pin(ci)
    except WORKFLOW_ERRORS as error:
        checks.fail("central workflow pin", f"ci.yml: {error}. Run copier update to restore it.")
        return

    if os.environ.get("CENTRAL_DIR"):
        central = Path(os.environ["CENTRAL_DIR"]).resolve()
    else:
        central = scratch / "central"
        url = f"https://github.com/{repo}.git"
        if not checks.run("initialize central repo", "git", "init", "-q", central):
            return
        if not checks.run("fetch central pin", "git", "fetch", "-q", "--depth", "1", url, sha, cwd=central):
            return
        if not checks.run("checkout central pin", "git", "checkout", "-q", sha, cwd=central):
            return

    tools = ["uv", "run", "--locked", "--no-build", "--project", central / "tools"]
    pre_commit(checks, central, tools, scratch)
    checks.run(
        "merge gate lists every job",
        *tools,
        "python",
        central / "scripts/check_merge_gate.py",
        workflows / "ci.yml",
        "ci-ok",
    )
    check_semgrep(checks, ci, tools)


def check_json(checks: Checks) -> None:
    errors = []
    for path in (
        ".claude/settings.json",
        ".github/rulesets/main.json",
        ".github/settings-requirements.json",
        ".github/secret-requirements.json",
        "release-please-config.json",
        ".release-please-manifest.json",
    ):
        try:
            json.loads((checks.repo / path).read_text())
        except FileNotFoundError:
            continue  # Some files are conditional or absent in older template releases.
        except (OSError, ValueError) as error:
            errors.append(f"{path}: {error}")
    if errors:
        checks.fail("json valid", "\n         ".join(errors))
    else:
        print("    ok   json valid")


def available(tool: str) -> bool:
    if shutil.which(tool):
        return True
    print(f"    skip {tool} (not installed)")
    return False


def check_repo(checks: Checks) -> None:
    repo = checks.repo
    if available("actionlint"):
        config = ".github/actionlint.yaml"
        flags = ["-config-file", config] if (repo / config).is_file() else []
        # actionlint matches config globs against paths from PWD, which may be a symlink to repo.
        workflows = sorted(
            path.relative_to(repo)
            for path in repo.glob(".github/workflows/*")
            if path.suffix in {".yml", ".yaml"} and path.is_file()
        )
        checks.run("actionlint", "actionlint", "-no-color", *flags, *workflows)
    if available("zizmor"):
        checks.run("zizmor", "zizmor", "--offline", "--min-severity", "medium", ".github/workflows")
    if (repo / "scripts/bootstrap-github.sh").is_file():
        checks.run("bootstrap syntax", "bash", "-n", "scripts/bootstrap-github.sh")
    check_json(checks)
    # ADR 0010 moved Copier's lock after v2.3.0. The plugin also runs on earlier releases.
    for tools in (".copier", ".github/tools"):
        if (repo / tools / "pyproject.toml").is_file():
            checks.run(f"{tools} lock", "uv", "lock", "--check", "--project", tools)

    with tempfile.TemporaryDirectory() as scratch:
        check_central(checks, Path(scratch))

    if available("osv-scanner"):
        lock = repo / "evals/run.py.lock"
        flags = ["--lockfile", f"uv.lock:{lock}"] if lock.is_file() else []
        checks.run("osv-scanner", "osv-scanner", "scan", "source", "--recursive", *flags, repo)

    # grep returns 1 for no matches. A read error (2) must fail the check too.
    checks.run(
        "no unrendered template tags",
        "grep",
        "-rIlE",
        "--exclude-dir=node_modules",
        "--exclude-dir=.venv",
        "--exclude-dir=target",
        "--exclude-dir=.git",
        "--exclude=pnpm-lock.yaml",
        "-e",
        r"\[\[ [A-Za-z_]",
        "-e",
        r"\[% ",
        ".",
        success=1,
    )
    if (repo / "evals/run.py").is_file():
        print("==> evals (mock)")
        checks.run("evals --mock", "uv", "run", "--locked", "evals/run.py", "--mock")


def main(repo: Path) -> int:
    repo = repo.resolve()
    answers = repo / ".copier-answers.yml"
    if not answers.is_file():
        print(f"No .copier-answers.yml in {repo}; is this a repo-template repo?")
        return 2

    checks = Checks(repo)
    try:
        languages, email = read_answers(answers)
    except (OSError, ValueError, yaml.YAMLError) as error:
        checks.fail("Copier answers", f"{answers}: {error}")
        return 1

    print(f"==> repo-wide ({repo}; languages: {' '.join(languages) or 'none, a baseline repo'})")
    try:
        profiles = read_profiles(repo, languages)
    except (OSError, ValueError) as error:
        checks.fail("language profiles", f".github/language-profiles.json: {error}. Run copier update.")
        profiles = []

    check_repo(checks)
    check_languages(checks, profiles)
    if not email or email.endswith(("@example.com", "@example.org", ".test")) or "noreply" in email:
        print(
            f"\n    note: author_email '{email}' is the vulnerability-report contact in SECURITY.md; "
            "use a monitored address"
        )

    print("\nSOME CHECKS FAILED" if checks.failed else "\nALL CHECKS PASSED")
    return int(checks.failed)


if __name__ == "__main__":
    os.environ["PATH"] = callers_path()
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
