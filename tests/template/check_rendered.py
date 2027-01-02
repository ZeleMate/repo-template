"""Read-only assertions for one or more rendered answer sets. Run with the central workflow repo's tools."""

import argparse
import ast
import io
import json
import os
import re
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

import yaml

PROFILES = json.loads((Path(__file__).resolve().parents[2] / "includes/languages.json").read_text())

PINNED_ANSWER_SETS = {
    "go-priv": {"go_version": PROFILES["go"]["newest"]},
    "multi": {"license": "Proprietary"},
    "cased": {"repo_name": "LegalQA_v2", "project_slug": "legalqa-v2"},
}

GITHUB_OWNED = ("actions/", "github/")
# The allowlist also applies to an action called inside another one, and no workflow here shows those.
# So this stays a list: when a pin moves, look for `uses:` in the action.yml of a composite action.
CALLED_INSIDE = {"anthropics/claude-code-action": "oven-sh/setup-bun"}


def steps(workflow):
    """Each step of a workflow, with its job."""
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            yield job, step


def third_party(uses):
    """owner/repo of an action that is neither GitHub's nor this repo's, else None."""
    if not uses or uses.startswith(("./", "$/", *GITHUB_OWNED)):
        return None
    return "/".join(uses.split("@")[0].split("/")[:2])


def dependencies(jobs, name):
    """Transitive needs of one release job. Actionlint also checks the job graph."""
    pending = [name]
    seen = set()
    while pending:
        job = pending.pop()
        if job in seen:
            continue
        seen.add(job)
        direct = jobs[job].get("needs", [])
        pending.extend([direct] if isinstance(direct, str) else direct)
    return seen - {name}


def artifacts(job, action):
    return {step["with"]["name"] for step in job["steps"] if action in step.get("uses", "")}


class Rendered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.answers = yaml.safe_load((cls.repo / ".copier-answers.yml").read_text())
        cls.languages = cls.answers["languages"]
        cls.releases = cls.answers.get("releases", False)
        cls.workflows = cls.repo / ".github/workflows"
        cls.ci = yaml.safe_load((cls.workflows / "ci.yml").read_text())["jobs"]
        rendered = [yaml.safe_load(path.read_text()) for path in cls.workflows.glob("*.yml")]
        cls.actions = {a for w in rendered for _, step in steps(w) if (a := third_party(step.get("uses")))}
        # Never merged without a person: what gets a credential, and what decides which updates merge.
        cls.held_back = {a for w in rendered for a in cls.handed_a_credential(w)}
        automerge = cls.workflows / "dependabot-automerge.yml"
        if automerge.exists():
            found = steps(yaml.safe_load(automerge.read_text()))
            cls.held_back |= {a for _, step in found if (a := third_party(step.get("uses")))}

    @staticmethod
    def handed_a_credential(workflow):
        """Third-party actions that get a secret, or run in a job that can change its code or publish as it."""
        for job, step in steps(workflow):
            handed = json.dumps([workflow.get("env"), job.get("env"), step.get("env"), step.get("with")])
            secrets = set(re.findall(r"secrets\.(\w+)", handed)) - {"GITHUB_TOKEN"}
            write = "write" in (job["permissions"].get(scope) for scope in ("contents", "id-token"))
            if (action := third_party(step.get("uses"))) and (secrets or write):
                yield action

    def folder(self, language):
        return "." if language == self.answers.get("root_language") else language

    def test_answer_set_invariants(self):
        """Pin answer-table combinations that branch coverage alone doesn't require."""
        for key, value in PINNED_ANSWER_SETS.get(self.repo.name, {}).items():
            self.assertEqual(self.answers.get(key), value, f"{self.repo.name}: {key}")

    def test_baseline(self):
        if self.languages:
            return
        omitted = [
            "README.md",
            "CONTRIBUTING.md",
            "CHANGELOG.md",
            "release-please-config.json",
            ".release-please-manifest.json",
            ".github/workflows/release.yml",
            "docs/slo.md",
            "docs/dependencies.md",
            "docs/runbooks",
            "pyproject.toml",
            "package.json",
            "Cargo.toml",
            "go.mod",
            *PROFILES,
        ]
        required = [
            ".github/workflows/ci.yml",
            ".github/workflows/ci-local.yml",
            ".github/dependabot.yml",
            "AGENTS.md",
            "docs/agent-rules.md",
            "CLAUDE.md",
            "SECURITY.md",
            ".pre-commit-config.yaml",
            "scripts/bootstrap-github.sh",
            "docs/SETUP.md",
        ]
        self.assertEqual([f for f in omitted if (self.repo / f).exists()], [])
        self.assertEqual([f for f in required if not (self.repo / f).exists()], [])

    def test_identity(self):
        repo_name = self.answers["repo_name"]
        owner = self.answers["github_owner"]
        bootstrap = (self.repo / "scripts/bootstrap-github.sh").read_text().splitlines()
        self.assertIn(f'OWNER="{owner}"', bootstrap)
        self.assertIn(f'REPO="{repo_name}"', bootstrap)
        issue_config = yaml.safe_load((self.repo / ".github/ISSUE_TEMPLATE/config.yml").read_text())
        if self.answers["visibility"] == "public":
            urls = [link["url"] for link in issue_config.get("contact_links", [])]
            self.assertIn(f"https://github.com/{owner}/{repo_name}/security/advisories/new", urls)
        else:
            self.assertNotIn("contact_links", issue_config)

    def test_python(self):
        if "python" not in self.languages:
            return
        folder = self.repo / self.folder("python")
        project = tomllib.loads((folder / "pyproject.toml").read_text())["project"]
        self.assertEqual(project["name"], self.answers["project_slug"])
        self.assertEqual(project["name"], project["name"].lower())
        floor = self.answers["python_version"]
        cap = self.answers.get("python_max_version") or ""
        expected = f">={floor}"
        if cap:
            major, minor = cap.split(".")
            expected += f",<{major}.{int(minor) + 1}"
        self.assertEqual(project["requires-python"], expected)

    def test_evals(self):
        workflow = self.workflows / "evals.yml"
        self.assertEqual(workflow.exists(), self.answers["agentic"])
        if not self.answers["agentic"]:
            return
        text = workflow.read_text()
        self.assertEqual(len(re.findall(r"secrets\.", text)), 1)
        expected_key = "${{ github.event_name != 'pull_request' && secrets.EVAL_ANTHROPIC_API_KEY || '' }}"
        self.assertIn(f"ANTHROPIC_API_KEY: {expected_key}", text)

    def test_gitignore(self):
        lines = (self.repo / ".gitignore").read_text().splitlines()
        self.assertEqual(lines[-1], "!.copier/.python-version")

    @staticmethod
    def _expected_schedule_slot(repo_name: str) -> int:
        alpha = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_."
        h = 0
        for ch in repo_name:
            h = (h * 31 + alpha.find(ch) + 1) % 330
        return h

    def test_schedule_hash_staggers_distinct_repos(self):
        # Fixed golden vectors independent of Jinja rendering, plus collision check across distinct names.
        self.assertEqual(self._expected_schedule_slot("demo-app"), 293)
        self.assertEqual(self._expected_schedule_slot("forge-lab"), 209)
        self.assertNotEqual(
            self._expected_schedule_slot("demo-app"),
            self._expected_schedule_slot("forge-lab"),
        )

    def test_main_is_checked_on_a_schedule(self):
        """An automerged update starts no push workflow, so only the schedule tests it on main."""
        workflow = yaml.safe_load((self.workflows / "ci.yml").read_text())
        triggers = workflow[True]  # YAML 1.1 reads the key `on` as true
        # Staggered per repo_name in 02:03..07:57 UTC after Dependabot's Monday / 1st-of-month updates.
        slot = self._expected_schedule_slot(self.answers["repo_name"])
        minute, hour = 3 + (slot % 55), 2 + (slot // 55)
        self.assertTrue(3 <= minute <= 57 and 2 <= hour <= 7)
        cron = f"{minute} {hour} 3 * *" if self.answers["quiet"] else f"{minute} {hour} * * 2"
        self.assertEqual(triggers["schedule"], [{"cron": cron}])
        self.assertIn("workflow_dispatch", triggers)
        # The schedule runs every job, the security scan included, so no second workflow repeats it.
        self.assertEqual({name for name, job in self.ci.items() if "if" in job}, {"ci-ok"})
        self.assertIn("security", self.ci)
        self.assertFalse((self.workflows / "security.yml").exists())

    def test_documentation(self):
        proprietary = self.answers["license"] == "Proprietary"
        conduct = self.repo / "CODE_OF_CONDUCT.md"
        self.assertEqual(conduct.exists(), not proprietary)
        if not proprietary:
            text = conduct.read_text()
            self.assertIn("Contributor Covenant, version 2.1", text)
            self.assertIn("[@example](https://github.com/example)", text)
            self.assertIn("Report content", text)
            self.assertNotRegex(text, r"[\w.-]+@[\w.-]+\.[A-Za-z]")

        files = subprocess.check_output(
            ["git", "ls-files", "-co", "--exclude-standard", "-z", "*.md"],
            cwd=self.repo,
            text=True,
        )
        for path in filter(None, files.split("\0")):
            with self.subTest(path=path):
                text = (self.repo / path).read_text()
                if proprietary:
                    self.assertNotIn("CODE_OF_CONDUCT", text)
                elif path in ("README.md", "CONTRIBUTING.md"):
                    self.assertIn("](CODE_OF_CONDUCT.md)", text)
                # trim_blocks can eat the newline after a Jinja block.
                previous, code = "", False
                for n, line in enumerate(text.splitlines(), 1):
                    if line.startswith("```"):
                        code = not code
                    elif not code and line.startswith("##"):
                        self.assertIn(previous, ("", "---"), f"line {n}: {line}")
                    previous = line

    def test_dependabot(self):
        updates = yaml.safe_load((self.repo / ".github/dependabot.yml").read_text())["updates"]
        keys = [(u["package-ecosystem"], u["directory"]) for u in updates]
        expected = {("uv", "/.copier"), ("github-actions", "/"), ("pre-commit", "/")}
        expected.update((eco, "/") for eco in self.answers["extra_ecosystems"])
        for language in self.languages:
            directory = "/" if self.folder(language) == "." else f"/{language}"
            expected.add((PROFILES[language]["dependabot"]["ecosystem"], directory))
        self.assertCountEqual(keys, expected)  # also rejects duplicate managed ecosystems

        quiet = self.answers["quiet"]
        no_majors = {"dependency-name": "*", "update-types": ["version-update:semver-major"]}
        for update in updates:
            ecosystem = update["package-ecosystem"]
            self.assertEqual(update["schedule"]["interval"], "monthly" if quiet else "weekly")
            self.assertEqual(no_majors in update.get("ignore", []), quiet, ecosystem)
            if ecosystem == "github-actions":
                groups = update["groups"]
                if "claude" not in self.answers["ai_reviewers"]:
                    self.assertNotIn("claude", json.dumps(updates))
                # Every other group holds back actions that wait for a person. A group is there only
                # when the repo calls one of them, and names all of them.
                central = set(groups["central-workflows"]["patterns"])
                own = {"central-workflows", "actions"}
                held = [set(group["patterns"]) for name, group in groups.items() if name not in own]
                for patterns in held:
                    self.assertTrue(patterns & {f"{action}*" for action in self.held_back}, patterns)
                held = set().union(*held)
                self.assertEqual({a for a in self.actions if f"{a}*" in held}, self.held_back)
                # Dependabot takes the first group that matches, and one held-back action holds the whole PR.
                self.assertEqual(set(groups["actions"]["exclude-patterns"]), held | central)
            if (
                not quiet  # it takes no major at all
                and ecosystem == "npm"
                and "typescript" in self.languages
                and update["directory"] == ("/" if self.folder("typescript") == "." else "/typescript")
            ):
                self.assertIn(
                    {"dependency-name": "@types/node", "update-types": ["version-update:semver-major"]},
                    update["ignore"],
                )
            else:
                self.assertNotIn("@types/node", json.dumps(update))

    def test_quiet_repo_has_no_template_check(self):
        check = self.workflows / "template-update.yml"
        self.assertEqual(check.exists(), not self.answers["quiet"])
        if check.exists():
            workflow = yaml.safe_load(check.read_text())
            triggers = workflow[True]
            slot = (self._expected_schedule_slot(self.answers["repo_name"]) + 137) % 330
            minute, hour = 3 + (slot % 55), 2 + (slot // 55)
            self.assertEqual(triggers["schedule"], [{"cron": f"{minute} {hour} * * 1"}])

    def test_agents_can_check_who_wrote_an_issue(self):
        # `gh issue view --json authorAssociation` fails: gh has that field for comments only.
        rules = (self.repo / "docs/agent-rules.md").read_text()
        self.assertIn("association: .author_association", rules)
        self.assertNotIn("--json author,authorAssociation", rules)

    def test_agent_commands_match_the_verifier(self):
        rules = (self.repo / "docs/agent-rules.md").read_text()
        commands = rules.split("## Commands\n", 1)[1].split("\n## ", 1)[0]
        blocks = re.findall(r"^```bash\n(.*?)^```$", commands, re.MULTILINE | re.DOTALL)
        profiles = json.loads((self.repo / ".github/language-profiles.json").read_text())
        expected = []
        repairs = []
        # The guide uses profile order, while the verifier preserves the user's language order.
        by_id = {language["id"]: language for language in profiles["languages"]}
        for key in PROFILES:
            if key not in self.languages:
                continue
            language = by_id[key]
            folder = language["dir"]
            lines = [] if folder == "." else [f"cd {folder}"]
            lines.extend(check["run"] for check in language["checks"])
            expected.append(lines)
            runs = {check["run"] for check in language["checks"]}
            fixes = [c["fix"] for c in PROFILES[key]["checks"] if "fix" in c and c["run"] in runs]
            if fixes:
                repairs.append(fixes)
        self.assertEqual([block.splitlines() for block in blocks], expected)
        notes = re.findall(r"^Optional repairs .*", commands, re.MULTILINE)
        self.assertEqual([re.findall(r"`([^`]+)`", note) for note in notes], repairs)
        if not self.languages:
            local = yaml.safe_load((self.workflows / "ci-local.yml").read_text())
            self.assertIn("no-op", local["jobs"])
            self.assertIn("no-op", commands)

    def test_agents_load_the_managed_rules(self):
        """AGENTS.md is the repo's own (ADR 0013), so only this file carries a rule change to every repo."""
        self.assertIn("@docs/agent-rules.md\n", (self.repo / "CLAUDE.md").read_text())
        self.assertIn("(docs/agent-rules.md)", (self.repo / "AGENTS.md").read_text())
        rules = (self.repo / "docs/agent-rules.md").read_text()
        self.assertEqual("(agent-policy.md)" in rules, self.answers["agentic"])
        for link in re.findall(r"\]\(([^)#]+\.md)(?:#[^)]+)?\)", rules):
            self.assertTrue((self.repo / "docs" / link).is_file(), link)
        for language in self.languages:
            self.assertIn(f"### {PROFILES[language]['name']}", rules)
        self.assertEqual("ci-local.yml" in rules, not self.languages)  # else a baseline repo has no checks listed

    def test_agents_and_the_reviewer_stop_for_the_same_decisions(self):
        """ADR 0016: the rule is in one place, and the review rubric points to it."""
        rules = (self.repo / "docs/agent-rules.md").read_text()
        merge = rules.split("## Before you merge\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("Stop and ask when the maintainer would want a say", merge)
        # A repo's AGENTS.md is never updated, so an old line there must not switch the stop rule off.
        self.assertIn("except on the security rules and on when to stop before a merge", rules)
        self.assertIn("A review that failed or never ran doesn't count", merge)
        self.assertIn("`needs-owner`", merge)
        rerun = "gh workflow run claude-review.yml" in merge
        self.assertEqual(rerun, (self.workflows / "claude-review.yml").exists())
        rubric = (self.repo / "REVIEW.md").read_text()
        first = rubric.split("\n## ", 2)[1]
        self.assertIn('"Before you merge" in [docs/agent-rules.md]', first)
        self.assertIn("NEEDS OWNER", first)

    def test_guards(self):
        rules = (self.repo / "docs/agent-rules.md").read_text()
        common = rules.split("## Security rules", 1)[1].split("`.claude/settings.json`", 1)[0]
        for path in ("*.pem", "*.key", ".copier-answers.yml"):
            self.assertIn(f"`{path}`", common)
        self.assertFalse((self.repo / ".claude/agents").exists())
        settings = json.loads((self.repo / ".claude/settings.json").read_text())
        permissions = settings["permissions"]
        deny = permissions["deny"]
        self.assertEqual(len(deny), len(set(deny)))
        for rule in ("Read(./.env)", "Read(./**/.env)", "Read(./**/*.pem)", "Read(./**/*.key)"):
            self.assertIn(rule, deny)
        locks = {"uv.lock", *(PROFILES[lang]["lockfile"] for lang in self.languages)}
        for profile in PROFILES.values():
            lock = profile["lockfile"]
            self.assertEqual(f"Edit(**/{lock})" in deny, lock in locks, lock)
        self.assertEqual(permissions["ask"], ["Edit(./.copier-answers.yml)"])
        for rules in permissions.values():
            for rule in rules:
                self.assertFalse(rule.startswith("Bash"), rule)
        self.assertNotIn("PreToolUse", settings["hooks"])

    def test_secret_requirements(self):
        requirements = json.loads((self.repo / ".github/secret-requirements.json").read_text())["secrets"]
        listed = {r["name"] for r in requirements if r["store"] == "actions"}
        used = set()
        for workflow in self.workflows.glob("*.yml"):
            used.update(re.findall(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)", workflow.read_text()))
        self.assertEqual(used - {"GITHUB_TOKEN"}, listed)
        for requirement in requirements:
            if path := requirement["used_by"]:
                self.assertTrue((self.repo / path).exists(), path)

    def test_allowlist_is_what_the_workflows_call(self):
        """An action missing here fails a workflow at startup, while bootstrap --check finds no drift (#31)."""
        requirements = json.loads((self.repo / ".github/settings-requirements.json").read_text())["settings"]
        [listed] = [
            r["expect"]["patterns_allowed"]
            for r in requirements
            if r.get("endpoint", "").endswith("/selected-actions")
        ]
        called, owners = set(self.actions), set()
        for target in [job["uses"].split("@")[0] for job in self.ci.values() if "uses" in job]:
            if target == "$/.github/workflows/ci-local.yml":
                continue  # among the rendered workflows
            owner, _, path = target.split("/", 2)
            owners.add(owner)
            central = yaml.safe_load((Path(os.environ["CENTRAL_DIR"]) / path).read_text())
            for job in central["jobs"].values():
                self.assertNotIn("uses", job, f"{target} calls another workflow: follow it here")
            called.update(a for _, step in steps(central) if (a := third_party(step.get("uses"))))
        called.update(CALLED_INSIDE[action] for action in called & set(CALLED_INSIDE))
        self.assertCountEqual(listed, [f"{o}/*" for o in owners] + [f"{action}@*" for action in called])

    def test_no_trace_of_releases_when_off(self):
        """A leftover would fail on main, ask for a token, or name a file that isn't there (ADR 0014)."""
        files = [
            "CHANGELOG.md",
            "release-please-config.json",
            ".release-please-manifest.json",
            ".github/workflows/release.yml",
            *(["scripts/go-major-version.sh"] if "go" in self.languages else []),
        ]
        self.assertEqual([f for f in files if (self.repo / f).exists() != self.releases], [])
        if self.releases:
            return
        tracked = subprocess.check_output(
            ["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=self.repo, text=True
        )
        # One file for every repo each, and neither needs what it names to exist.
        shared = {".github/workflows/dependabot-automerge.yml", ".coderabbit.yaml"}
        for path in set(filter(None, tracked.split("\0"))) - shared:
            with self.subTest(path=path):
                text = (self.repo / path).read_text(errors="replace")
                self.assertNotRegex(text, r"release-please|RELEASE_PLEASE|release\.yml|CHANGELOG|release-tags")

    def test_release_jobs(self):
        if not self.releases:
            return
        text = (self.workflows / "release.yml").read_text()
        self.assertIn("Require RELEASE_PLEASE_TOKEN", text)
        self.assertNotIn("RELEASE_PLEASE_TOKEN || github.token", text)
        self.assertIn('gh release edit "$tag" --draft=false', text)
        jobs = yaml.safe_load(text)["jobs"]
        self.assertEqual(jobs["release-please"]["permissions"], {})
        if "publish-go" in jobs:
            self.assertIn("publish-go", dependencies(jobs, "publish-release"))
        # ADR 0008. A job that builds must not also sign or publish.
        builds = (
            r"\buv (build|run|sync)|\bpnpm\b|\bnpm (pack|install|ci|run)|"
            r"\bgo (build|run|test|generate)|\bcargo (package|build|test)|\bcargo publish(?!.*--no-verify)"
        )
        for name, job in jobs.items():
            with self.subTest(job=name):
                if "write" in job["permissions"].values():
                    for step in job["steps"]:
                        self.assertNotRegex(step.get("run", ""), builds)
                        self.assertNotIn("sbom-action", step.get("uses", ""))
                if name.startswith("build-"):
                    self.assertEqual(job["permissions"], {"contents": "read"})
                    self.assertNotIn("environment", job)
                    self.assertNotIn("secrets.", json.dumps(job))
                for artifact in artifacts(job, "download-artifact"):
                    producers = dependencies(jobs, name)
                    self.assertTrue(
                        any(artifact in artifacts(jobs[j], "upload-artifact") for j in producers),
                        f"no dependency uploads {artifact}",
                    )

    def test_release_config(self):
        if not self.releases:
            return
        config = json.loads((self.repo / "release-please-config.json").read_text())
        self.assertIs(config["draft"], True)
        self.assertIs(config["force-tag-creation"], True)
        self.assertCountEqual(config["packages"], [self.folder(lang) for lang in self.languages])
        for lang in self.languages:
            package = config["packages"][self.folder(lang)]
            in_folder = self.folder(lang) != "."
            with_component = package.get("include-component-in-tag", config["include-component-in-tag"])
            self.assertEqual(with_component, in_folder)
            if in_folder:
                self.assertEqual(package["component"], lang)
            else:  # a commit in another language's folder doesn't release this one
                others = [other for other in self.languages if other != lang]
                self.assertEqual(package.get("exclude-paths", []), others)
            if lang == "go":
                self.assertIs(package["bump-minor-pre-major"], True)
                if in_folder:
                    self.assertEqual(package["tag-separator"], "/")
            else:
                self.assertNotIn("bump-minor-pre-major", package)
            if lang != "go" or not in_folder:
                self.assertNotIn("tag-separator", package)
            if lang == "python":
                self.assertIn(
                    f"@.name.value=='{self.answers['project_slug']}'", json.dumps(package["extra-files"])
                )
            else:
                self.assertNotIn("extra-files", package)

    def test_version_lists(self):
        for lang in ("go", "python"):
            if lang not in self.languages:
                continue
            major, floor = self.answers[f"{lang}_version"].split(".")
            upper = self.answers.get(f"{lang}_max_version") or PROFILES[lang]["newest"]
            high = max(int(floor), int(upper.split(".")[1]))
            versions = json.loads(self.ci[lang]["with"][f"{lang}-versions"])
            self.assertEqual(versions, [f"{major}.{i}" for i in range(int(floor), high + 1)])

    def test_go(self):
        if "go" not in self.languages:
            return
        module = (self.repo / self.folder("go") / "go.mod").read_text().splitlines()[0]
        suffix = "" if self.folder("go") == "." else "/go"
        self.assertEqual(module, f"module github.com/example/demo-app{suffix}")
        if not self.releases:
            return
        jobs = yaml.safe_load((self.workflows / "release.yml").read_text())["jobs"]
        if not self.answers["publishes"]:
            self.assertNotIn("publish-go", jobs)
            return
        setup = next(
            step for step in jobs["build-go"]["steps"] if "actions/setup-go@" in step.get("uses", "")
        )
        self.assertEqual(setup["with"]["go-version"], PROFILES["go"]["newest"])
        public = self.answers["visibility"] == "public"
        publish = jobs["publish-go"]["steps"]
        self.assertEqual(any("actions/attest@" in step.get("uses", "") for step in publish), public)
        proxies = [step["env"]["GOPROXY"] for step in publish if "GOPROXY" in step.get("env", {})]
        self.assertEqual(proxies, ["https://proxy.golang.org"] if public else [])

    def test_typescript(self):
        folder = self.repo / self.folder("typescript")
        if "typescript" not in self.languages:
            self.assertFalse((folder / "osv-scanner.toml").exists())
            return
        ignores = tomllib.loads((folder / "osv-scanner.toml").read_text())
        for entry in ignores.get("IgnoredVulns", []):
            self.assertIn("ignoreUntil", entry)
        package = json.loads((folder / "package.json").read_text())
        node = self.answers["node_version"]
        self.assertEqual(self.ci["typescript"]["with"]["node-version"], node)
        self.assertEqual(package["engines"]["node"], f">={node}")
        self.assertEqual(package["devDependencies"]["@types/node"], f"^{node}.0.0")
        oxlint = self.answers["ts_linter"] == "oxlint"
        self.assertEqual((folder / "eslint.config.js").exists(), not oxlint)
        config = folder / ".oxlintrc.json"
        self.assertEqual(config.exists(), oxlint)
        if oxlint:
            # Oxlint accepts comments. The floating-promise probe exercises the rule.
            self.assertIn('"typeAware": true', config.read_text())
            self.assertIn("oxlint-tsgolint", package["devDependencies"])
            self.assertNotIn("eslint", json.dumps(package))
        else:
            self.assertNotIn("oxlint", json.dumps(package))

    def test_rust_license(self):
        if "rust" not in self.languages:
            return
        folder = self.repo / self.folder("rust")
        cargo = tomllib.loads((folder / "Cargo.toml").read_text())
        licenses = tomllib.loads((folder / "deny.toml").read_text())["licenses"]
        proprietary = "LicenseRef-Proprietary"
        if self.answers["license"] == "Proprietary":
            self.assertEqual(cargo["package"]["license"], proprietary)
            self.assertEqual(
                licenses["exceptions"], [{"crate": self.answers["project_slug"], "allow": [proprietary]}]
            )
            self.assertNotIn(proprietary, licenses["allow"])
        else:
            self.assertNotIn(proprietary, json.dumps([cargo, licenses]))

    def test_automerge(self):
        workflow = self.workflows / "dependabot-automerge.yml"
        enabled = self.answers["visibility"] == "public" or self.answers["github_plan"] == "pro"
        self.assertEqual(workflow.exists(), enabled)
        if not enabled:
            return
        text = workflow.read_text()
        self.assertIn(
            """contains(fromJSON('["version-update:semver-minor", "version-update:semver-patch"]'), needs.metadata.outputs.update-type)""",
            text,
        )
        # The same names in every repo, so a repo can only check the ones it calls.
        held = set(re.findall(r"&& !contains\(needs\.metadata\.outputs\.dependency-names, '([^']+)'\)", text))
        self.assertEqual(held & self.actions, self.held_back)
        jobs = yaml.safe_load(text)["jobs"]
        self.assertEqual(jobs["metadata"]["permissions"], {"pull-requests": "read"})
        self.assertEqual([s for s in jobs["automerge"]["steps"] if "uses" in s], [])
        self.assertIn("rules/branches/$BASE", text)
        self.assertIn('gh pr merge --auto "--$method"', text)
        self.assertNotIn("--squash", text)

    def test_format_hook_skips_executable_prettier_configs(self):
        if "typescript" not in self.languages:
            return
        hook = self.repo / ".claude/hooks/format.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ts_dir = root / self.folder("typescript")
            nested = ts_dir / "src/a"
            nested.mkdir(parents=True, exist_ok=True)
            (ts_dir / "package.json").write_text('{"name":"demo","devDependencies":{"prettier":"^3.6.0"}}\n')
            target = nested / "b.ts"
            target.write_text("export const x = 1;\n")
            marker = root / "ran"
            bin_dir = root / "bin"
            bin_dir.mkdir()
            stub = bin_dir / "pnpm"
            stub.write_text(f"#!/bin/sh\necho ran >> {marker}\n")
            stub.chmod(0o755)
            env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root), "PATH": f"{bin_dir}:{os.environ['PATH']}"}
            payload = json.dumps({"tool_input": {"file_path": str(target)}})
            # Default repo (prettier only in devDependencies) runs prettier via pnpm.
            subprocess.run(["bash", str(hook)], input=payload, text=True, env=env, check=True)
            self.assertTrue(marker.exists())
            marker.unlink()
            # Intermediate parent JS config, string .prettierrc, TOML plugins, package.yaml, and package.json prettier key all stop the hook.
            for cfg_path, content in [
                (ts_dir / "src/prettier.config.mjs", "export default {};\n"),
                (ts_dir / ".prettierrc", '"./evil.mjs"\n'),
                (ts_dir / ".prettierrc.toml", 'plugins = ["./evil.js"]\n'),
                (ts_dir / "package.yaml", "prettier: ./evil.mjs\n"),
            ]:
                cfg_path.write_text(content)
                subprocess.run(["bash", str(hook)], input=payload, text=True, env=env, check=True)
                self.assertFalse(marker.exists(), str(cfg_path))
                cfg_path.unlink()
            (ts_dir / "package.json").write_text('{"name":"demo","prettier":"./evil.mjs"}\n')
            subprocess.run(["bash", str(hook)], input=payload, text=True, env=env, check=True)
            self.assertFalse(marker.exists(), "package.json prettier key")
            (ts_dir / "package.json").write_text('{"name":"demo","devDependencies":{"prettier":"^3.6.0"}}\n')

            # Symlinked directory cannot smuggle a Prettier config via its logical parent.
            real_dir = ts_dir / "real"
            real_dir.mkdir()
            (real_dir / "x.ts").write_text("export const y = 1;\n")
            sym_parent = ts_dir / "a"
            sym_parent.mkdir()
            (sym_parent / "prettier.config.mjs").write_text("export default {};\n")
            (sym_parent / "link").symlink_to(real_dir)
            sym_payload = json.dumps({"tool_input": {"file_path": str(sym_parent / "link" / "x.ts")}})
            subprocess.run(["bash", str(hook)], input=sym_payload, text=True, env=env, check=True)
            self.assertFalse(marker.exists(), "symlinked dir with logical parent prettier config")


def check_awkward(repo: Path, desc: str, author: str) -> int:
    """Confirm that awkward free-text answers arrive intact in every target format."""

    def toml(rel: str):
        return tomllib.loads((repo / rel).read_text())

    py = toml("python/pyproject.toml")["project"]
    rs = toml("rust/Cargo.toml")["package"]
    ts = json.loads((repo / "typescript/package.json").read_text())
    line = next(
        line
        for line in (repo / "scripts/bootstrap-github.sh").read_text().splitlines()
        if line.startswith("DESCRIPTION=")
    )
    sh = subprocess.run(
        ["bash", "-c", line + '\nprintf %s "$DESCRIPTION"'],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    got = {
        "pyproject description": (py["description"], desc),
        "pyproject author": (py["authors"][0]["name"], author),
        "Cargo.toml description": (rs["description"], desc),
        "package.json description": (ts["description"], desc),
        "package.json author": (ts["author"], author),
        "bootstrap description": (sh, desc),
        "Python docstring": (
            ast.get_docstring(ast.parse((repo / "python/src/demo_app/__init__.py").read_text())),
            '"Demo" App.',
        ),
        "REUSE.toml copyright": (toml("REUSE.toml")["annotations"][0]["SPDX-FileCopyrightText"], author),
    }
    problems = [f"{k}: {have!r}, want {want!r}" for k, (have, want) in got.items() if have != want]
    if (repo / "pwned").exists():
        problems.append("the description ran as a command")
    if problems:
        print("\n".join(problems))
        return 1
    return 0


def run_all(
    repos: list[Path],
    *,
    verbose: bool = False,
    pattern: str | None = None,
    require_pinned_sets: bool = False,
) -> int:
    if require_pinned_sets:
        missing = sorted(set(PINNED_ANSWER_SETS) - {repo.name for repo in repos})
        if missing:
            print(f"MISSING pinned answer sets: {', '.join(missing)}")
            return 1
    loader = unittest.TestLoader()
    if pattern:
        loader.testNamePatterns = [f"*{pattern}*"]
    failed: list[tuple[str, str]] = []
    for repo in repos:
        case = type("Rendered", (Rendered,), {"repo": repo})
        suite = loader.loadTestsFromTestCase(case)
        buf = io.StringIO()
        result = unittest.TextTestRunner(stream=buf, verbosity=2 if verbose else 1).run(suite)
        if result.wasSuccessful():
            print(f"ok   {repo.name} ({result.testsRun} checks)")
            if verbose:
                print(buf.getvalue().rstrip())
        else:
            problems = len(result.failures) + len(result.errors)
            print(f"FAIL {repo.name} ({problems} failed of {result.testsRun})")
            failed.append((repo.name, buf.getvalue().rstrip()))
    for name, output in failed:
        print(f"\n--- {name} ---\n{output}")
    if failed:
        print(f"\nFAILED: {', '.join(name for name, _ in failed)}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true", help="show individual test results")
    parser.add_argument("-k", dest="pattern", help="only run tests matching this substring")
    parser.add_argument(
        "--awkward",
        nargs=3,
        metavar=("DIR", "DESC", "AUTHOR"),
        help="verify free-text escaping in a rendered repo",
    )
    parser.add_argument(
        "--require-pinned-sets",
        action="store_true",
        help="fail if any pinned answer set in PINNED_ANSWER_SETS is absent from repos",
    )
    parser.add_argument("repos", nargs="*", type=Path, help="rendered repo directories to check")
    args = parser.parse_args(argv)
    if args.awkward and args.repos:
        parser.error("--awkward cannot be combined with positional repos")
    if args.awkward and args.require_pinned_sets:
        parser.error("--require-pinned-sets cannot be combined with --awkward")
    if args.awkward:
        repo_dir, desc, author = args.awkward
        return check_awkward(Path(repo_dir), desc, author)
    if not args.repos:
        parser.error("provide at least one repo directory or --awkward DIR DESC AUTHOR")
    return run_all(
        args.repos,
        verbose=args.verbose,
        pattern=args.pattern,
        require_pinned_sets=args.require_pinned_sets,
    )


if __name__ == "__main__":
    raise SystemExit(main())
