"""Rules that every workflow must keep (tools/ci/README.md)."""

from __future__ import annotations

import glob
import importlib.util
import re
import string
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bandit_scan = load("ci_workflows_bandit_scan", "tools/ci/bandit_scan.py")
sync = load("ci_workflows_sync", "tools/review-gate/sync.py")

CUTOFF = f"UV_EXCLUDE_NEWER: '{bandit_scan.EXCLUDE_NEWER}'"
UV_CALL = re.compile(r"\b(?:uvx|uv\s+(?:run|tool))\b")
EXACT_NPM = re.compile(r"(@[\w.-]+/)?[\w.-]+@\d+\.\d+\.\d+")
EXACT_PIP = re.compile(r"[\w.\[\],-]+==\d+(\.\d+)+")
# Not scanned: test code, fixtures and stubs only. "*" does not cross "/".
EXCLUDED = {
    "tools/ci/tests/*.py": "unit tests",
    "tools/plugin-evals/tests/*.py": "unit tests and their support code",
    "tools/plugin-quality/tests/*.py": "unit tests",
    "tools/review-gate/tests/*.py": "unit tests",
    "plugins/devops-sdlc/tests/*.py": "unit tests and test harnesses",
    "plugins/devops-sdlc/tests/fixtures/bin/gh": "stub of the gh CLI",
    "plugins/devops-sdlc/tests/fixtures/k3d/probe/server.py": "fixture service",
}


def workflows() -> dict[str, str]:
    """Workflow texts without comment lines, continued lines joined."""
    found = {}
    for path in sorted((ROOT / ".github" / "workflows").glob("*.y*ml")):
        text = re.sub(r"(?m)^\s*#.*\n", "", path.read_text(encoding="utf-8"))
        found[path.name] = re.sub(r"\\\n\s*", "", text)
    return found


def blocks(text: str, indent: int) -> dict[str, str]:
    """The body of each mapping key at exactly ``indent`` spaces."""
    parts = re.split(rf"(?m)^ {{{indent}}}([\w-]+):", text)
    return dict(zip(parts[1::2], parts[2::2]))


def cutoff_problems(text: str) -> list[str]:
    """Jobs that call uv without the cutoff, and settings that differ from it."""
    problems = [
        line.strip()
        for line in text.splitlines()
        if re.search("UV_EXCLUDE_NEWER|exclude-newer", line) and line.strip() != CUTOFF
    ]
    top = blocks(text, 0)
    for name, job in blocks(top.get("jobs", ""), 2).items():
        env = top.get("env", "") + blocks(job, 4).get("env", "")
        if UV_CALL.search(job) and CUTOFF not in env:
            problems.append(f"job {name} calls uv without the cutoff")
    return problems


def unpinned(text: str) -> list[str]:
    """``npx`` and ``pip install`` commands without an exact version."""
    found = []
    for command in re.split(r"\n|\|\||&&|;|\|", text):
        match = re.search(r"\b(npx|pip3?\s+install)\s+(.*)", command)
        if not match:
            continue
        words = [word.strip("'\"") for word in match[2].split()]
        if match[1] == "npx":
            # Any other option before the package is refused as unpinned.
            words = [w for w in words if w not in ("--yes", "-y")][:1]
            exact = EXACT_NPM
        else:
            words = [w for w in words if not w.startswith("-")]
            exact = EXACT_PIP
        if not all(exact.fullmatch(word) for word in words):
            found.append(command.strip())
    return found


def scan_targets(text: str) -> list[str]:
    """The paths a workflow passes to the guard, variables and globs resolved."""
    env = dict(re.findall(r"(?m)^  (\w+): (.+)$", blocks(text, 0).get("env", "")))
    targets = []
    for arguments in re.findall(r"\bpython3 tools/ci/bandit_scan\.py (.+)", text):
        for word in string.Template(arguments).substitute(env).split():
            targets += glob.glob(word, root_dir=ROOT) or [word]
    return targets


def tracked_python() -> set[str]:
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    found = set()
    for name in filter(None, listed.split("\0")):
        path = ROOT / name
        if name.endswith(".py"):
            found.add(name)
        elif not path.suffix and path.is_file():
            with path.open("rb") as handle:
                if re.match(rb"#!.*python", handle.readline()):
                    found.add(name)
    return found


def scanned() -> set[str]:
    return {
        Path(found).relative_to(ROOT).as_posix()
        for text in workflows().values()
        for target in scan_targets(text)
        for found in bandit_scan.expected_files(str(ROOT / target))
    }


def synced_copies(sources: set[str]) -> set[str]:
    """Plugin copies whose shared source is among ``sources``."""
    return {
        (plugin / rel).relative_to(ROOT).as_posix()
        for rel, source in sync.source_map(ROOT).items()
        if source.relative_to(ROOT).as_posix() in sources
        for plugin in sync.plugin_dirs(ROOT)
    }


def excluded() -> dict[str, set[str]]:
    return {pattern: set(glob.glob(pattern, root_dir=ROOT)) for pattern in EXCLUDED}


class TestCutoff(unittest.TestCase):
    def test_every_job_that_calls_uv_has_the_guards_date(self):
        texts = workflows()
        self.assertTrue(any(UV_CALL.search(text) for text in texts.values()))
        for name, text in texts.items():
            with self.subTest(workflow=name):
                self.assertEqual(cutoff_problems(text), [])

    def test_a_missing_or_different_date_is_recognised(self):
        job = "jobs:\n  a:\n    steps:\n      - run: uv run x\n"
        self.assertEqual(cutoff_problems(f"env:\n  {CUTOFF}\n{job}"), [])
        self.assertTrue(cutoff_problems(job))
        other = "UV_EXCLUDE_NEWER: '2000-01-01T00:00:00Z'"
        self.assertTrue(cutoff_problems(f"env:\n  {other}\n{job}"))


class TestExactVersions(unittest.TestCase):
    def test_no_workflow_installs_an_unversioned_package(self):
        for name, text in workflows().items():
            with self.subTest(workflow=name):
                self.assertEqual(unpinned(text), [])

    def test_unversioned_commands_are_recognised(self):
        for line in (
            "npx --yes bats x",
            "npx -p bats@1.0.0 bats",
            "npx bats@latest",
            "a || python3 -m pip install --quiet pyyaml",
            "pip3 install 'pyyaml>=6'",
        ):
            with self.subTest(line=line):
                self.assertTrue(unpinned(line))
        self.assertEqual(unpinned("npx -y @a/b@1.2.3 x; pip install c==1.0"), [])


class TestScannedFiles(unittest.TestCase):
    def test_every_tracked_python_file_is_scanned_copied_or_excluded(self):
        covered = scanned()
        rest = tracked_python() - covered - synced_copies(covered)
        self.assertEqual(sorted(rest.difference(*excluded().values())), [])

    def test_each_exclusion_is_test_code_that_no_scan_covers(self):
        covered = scanned()
        for pattern, matches in excluded().items():
            with self.subTest(pattern=pattern):
                self.assertIn("/tests/", pattern)
                self.assertTrue(matches - covered)


if __name__ == "__main__":
    unittest.main()
