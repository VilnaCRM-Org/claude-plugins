"""Rules that every workflow must keep (tools/ci/README.md)."""

from __future__ import annotations

import glob
import importlib.util
import re
import shlex
import string
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bandit_scan = load("ci_workflows_bandit_scan", "tools/ci/bandit_scan.py")
sync = load("ci_workflows_sync", "tools/review-gate/sync.py")

DATE = bandit_scan.EXCLUDE_NEWER
GUARD = "tools/ci/bandit_scan.py"
README = (ROOT / "tools/ci/README.md").read_text(encoding="utf-8")
# Not scanned: test code, fixtures and stubs only. "*" does not cross "/".
# In a tests directory only test_*.py is a wildcard; support files go by name.
DEVOPS = "plugins/devops-sdlc/tests"
EXCLUDED = {
    "tools/ci/tests/test_*.py": "unit tests",
    "tools/plugin-evals/tests/test_*.py": "unit tests",
    "tools/plugin-evals/tests/__init__.py": "package marker of the unit tests",
    "tools/plugin-evals/tests/support.py": "paths and builders the unit tests share",
    "tools/plugin-quality/tests/test_*.py": "unit tests",
    "tools/plugin-quality/tests/__init__.py": "package marker of the unit tests",
    "tools/review-gate/tests/test_*.py": "unit tests",
    f"{DEVOPS}/test_*.py": "unit tests",
    f"{DEVOPS}/behavior_judge.py": "live behaviour simulations, run by hand",
    f"{DEVOPS}/citation_safety.py": "citation selection for prompt_judge.py",
    f"{DEVOPS}/component_state.py": "component totals the contract tests read",
    f"{DEVOPS}/crd_cases.py": "CRD manifests for the tests and fixtures_runner.py",
    f"{DEVOPS}/prompt_judge.py": "live prompt assessment, run by hand",
    f"{DEVOPS}/scenario_replay.py": "offline scenario replay for tests and by hand",
    f"{DEVOPS}/fixtures/bin/gh": "stub of the gh CLI",
    f"{DEVOPS}/fixtures/k3d/probe/server.py": "fixture service",
}

# Just enough shell: comments, separators, redirections and quoted words.
TOKEN = re.compile(
    r"""(?P<comment>(?<![^\s;&|()])\#[^\n]*)
    |(?P<redirect>&>>?|\d*(?:<<<|<<-?|>>|[<>])(?:&[\d-])?)
    |(?P<separator>[;&|()\n]+)
    |(?P<word>(?:'[^']*'|"(?:\\.|[^"\\])*"|\\.|[^\s;&|()<>'"\\])+)
    |(?P<other>\S)""",
    re.VERBOSE,
)


def nested(text: str):
    """The commands of a substitution or ``-c`` string: never proof of a failure."""
    return ((words, "nested") for words, _ in commands(text))


def commands(text: str):
    """``(words, separator)`` of each command; redirections are dropped."""
    words, target = [], False
    for match in TOKEN.finditer(text.replace("\\\n", "")):
        kind, token = match.lastgroup, match[0]
        if kind == "separator" and words:
            yield words, token
            words = []
        elif kind == "redirect":
            target = not re.search(r"&[\d-]$", token)
        elif kind == "word" and target:
            target = False
        elif kind == "word":
            words.append("".join(shlex.split(token)))
            if not token.startswith("'"):
                for inner in re.findall(r"\$\(([^()]*)\)", token):
                    yield from nested(inner)
            if words[-2:-1] == ["-c"] and words[0] in ("bash", "sh"):
                yield from nested(words[-1])
    if words:
        yield words, ""


def calls(words: list[str]):
    """``(program, arguments)`` for each word that may start a program."""
    if words[0] in ("which", "type") or {"command", "-v"} <= set(words):
        return
    for index, word in enumerate(words):
        yield word.rsplit("/", 1)[-1], words[index + 1 :]


def steps(workflow: dict):
    """``(job name, job, step, environment of the step)`` for every step."""
    for name, job in workflow.get("jobs", {}).items():
        for step in job.get("steps", []):
            env = {}
            for scope in (workflow, job, step):
                env |= scope.get("env", {})
            yield name, job, step, env


def resolves(program: str, arguments: list[str]) -> bool:
    """Whether a call is uv in a form that resolves packages."""
    forms = {"run", "tool", "pip", "sync"}
    return program == "uvx" or (program == "uv" and bool(forms & set(arguments)))


def values_of(key: str, node):
    """Every value of ``key`` at any depth of a parsed workflow."""
    if isinstance(node, dict):
        if key in node:
            yield node[key]
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            yield from values_of(key, item)


def cutoff_problems(workflow: dict) -> list[str]:
    """Jobs that resolve with uv without the cutoff, and anything that differs."""
    problems = [
        f"UV_EXCLUDE_NEWER is {value}"
        for value in values_of("UV_EXCLUDE_NEWER", workflow)
        if value != DATE
    ]
    for name, job, step, _ in steps(workflow):
        env = workflow.get("env", {}) | job.get("env", {})
        for words, _ in commands(step.get("run", "")):
            if any("exclude-newer" in w or "UV_EXCLUDE_NEWER" in w for w in words):
                problems.append(f"job {name} sets the cutoff in a command")
            if env.get("UV_EXCLUDE_NEWER") != DATE:
                if any(resolves(*call) for call in calls(words)):
                    problems.append(f"job {name} calls uv without the cutoff")
    return problems


RELEASE = r"(\.\d+)+((a|b|rc)\d+)?(\.post\d+)?(\.dev\d+)?(-[\w.-]+)?(\+[\w.]+)?"
EXTRAS = r"[\w.-]+(\[[\w.,-]+\])?"
NPM = re.compile(r"(@[\w.-]+/)?[\w.-]+@\d+\.\d+\.\d+(-[\w.-]+)?(\+[\w.-]+)?")
PIP = re.compile(rf"{EXTRAS}==\d+{RELEASE}")
UVX = re.compile(rf"{EXTRAS}(@|==)\d+{RELEASE}")
UV_VALUED = {"--with", "--from", "--python", "-p", "--directory", "--cache-dir"}
# A package named through a variable: the command that must set it, and why.
ALLOWED = {
    ("ci.yml", "@anthropic-ai/claude-code@$version"): (
        "version=$(cat tools/plugin-evals/claude-version)",
        "the eval runner and CI read one pin from that file",
    ),
}


def options(words: list[str], valued: set[str]):
    """``(option, value)`` pairs before the first positional, and the rest."""
    found, index = [], 0
    while index < len(words) and words[index].startswith("-"):
        name, equals, value = words[index].partition("=")
        index += 1
        if not equals and name in valued:
            value, index = "".join(words[index : index + 1]), index + 1
        found.append((name, value))
    return found, words[index:]


def positionals(words: list[str], valued: set[str]) -> list[str]:
    found = []
    while words:
        words = options(words, valued)[1]
        found, words = found + words[:1], words[1:]
    return found


def runner(arguments: list[str]) -> list[str]:
    """The package of ``npx``: any option but ``--yes`` counts as unpinned."""
    return [w for w in arguments if w not in ("--yes", "-y", "--")][:1]


def npm_packages(arguments: list[str]):
    command = positionals(arguments, {"--prefix"})
    if command[:1] and command[0] in ("install", "i", "add"):
        return [(package, NPM) for package in command[1:]]
    if command[:1] and command[0] in ("exec", "x"):
        after = arguments[arguments.index(command[0]) + 1 :]
        return [(package, NPM) for package in runner(after)]
    return []


def pipx_packages(arguments: list[str]):
    command = options(arguments, set())[1]
    valued = {"--python", "--pip-args", "--spec"}
    if command[:1] == ["install"]:
        return [(package, PIP) for package in positionals(command[1:], valued)]
    if command[:1] == ["run"]:
        found, rest = options(command[1:], valued)
        spec = [value for name, value in found if name == "--spec"]
        return [(package, PIP) for package in spec or rest[:1]]
    return []


def pip_packages(arguments: list[str]):
    if "install" not in arguments:
        return []
    found, words = [], iter(arguments[arguments.index("install") + 1 :])
    for word in words:
        if word.startswith(("-r", "--requirement")):
            if "--require-hashes" not in arguments:
                found.append(("-r without --require-hashes", PIP))
            if word in ("-r", "--requirement"):
                next(words, None)
        elif word in ("-c", "--constraint"):
            next(words, None)
        elif not word.startswith("-"):
            found.append((word, PIP))
    return found


def tool_packages(arguments: list[str]):
    """What ``uvx`` installs: the tool, or ``--from``, and each ``--with``."""
    found, rest = options(arguments, UV_VALUED)
    packages = [value for name, value in found if name in ("--with", "--from")]
    if not any(name == "--from" for name, _ in found):
        packages += rest[:1]
    return [(package, UVX) for package in packages]


def uv_packages(arguments: list[str]):
    command = options(arguments, UV_VALUED)[1]
    if command[:1] == ["run"]:
        found, _ = options(command[1:], UV_VALUED)
        return [(value, UVX) for name, value in found if name == "--with"]
    if command[:2] in (["tool", "run"], ["tool", "install"]):
        return tool_packages(command[2:])
    return []


INSTALLERS = {
    "npx": lambda args: [(package, NPM) for package in runner(args)],
    "npm": npm_packages,
    "pipx": pipx_packages,
    "pip": pip_packages,
    "pip3": pip_packages,
    "uvx": tool_packages,
    "uv": uv_packages,
}


def unpinned(name: str, workflow: dict) -> list[str]:
    """Packages that a command names without an exact version."""
    found = []
    for _, _, step, _ in steps(workflow):
        script = list(commands(step.get("run", "")))
        assigned = {w for words, _ in script for w in words if "=" in w}
        for words, _ in script:
            for program, arguments in calls(words):
                for package, exact in INSTALLERS.get(program, lambda _: [])(arguments):
                    needs = ALLOWED.get((name, package), (None,))[0]
                    if not (exact.fullmatch(package) or needs in assigned):
                        found.append(f"{program}: {package}")
    return found


def relaxes(words: list[str]) -> bool:
    """Whether a command switches a ``set`` option off, such as ``set +e``."""
    return words[0] == "set" and any(w.startswith("+") for w in words)


def swallowed(job: dict, step: dict, before: list, separator: str) -> bool:
    """Whether a failure of this command could leave the job green."""
    keys = {"if", "continue-on-error"}
    blocks = {"if", "for", "while", "until", "case", "{", "exit"}
    return bool(
        keys & set(job)
        or (keys | {"shell", "working-directory"}) & set(step)
        or separator.strip("\n")
        or any(blocks & set(words) or relaxes(words) for words, _ in before)
    )


def guard_targets(name: str, workflow: dict) -> tuple[list[str], list[str]]:
    """The targets of the guard calls that can fail a job, and the problems."""
    targets, problems = [], []
    for job_name, job, step, env in steps(workflow):
        script = list(commands(step.get("run", "")))
        for index, (words, separator) in enumerate(script):
            if not any(w.endswith(GUARD) for w in words):
                continue
            if not words[0].startswith("python"):
                if "python3" in words or "python" in words:
                    problems.append(f"{name}: guard call in {job_name} is not direct")
                continue
            if words[1:2] != [GUARD]:
                continue
            if swallowed(job, step, script[:index], separator):
                problems.append(f"{name}: guard call in {job_name} cannot fail it")
                continue
            for word in words[2:]:
                resolved = string.Template(word).safe_substitute(env)
                if "$" in resolved:
                    problems.append(f"{name}: unresolved target {word}")
                else:
                    targets += resolved.split()
    return targets, problems


def exclusion_problems(matches: dict[str, set], covered: set) -> list[str]:
    problems = []
    for pattern, found in matches.items():
        if "/tests/" not in pattern and "/evals/" not in pattern:
            problems.append(f"{pattern}: not under /tests/ or /evals/")
        name = pattern.rsplit("/", 1)[-1]
        if "/tests/" in pattern and "*" in name and name != "test_*.py":
            problems.append(f"{pattern}: wider than test_*.py")
        if not found:
            problems.append(f"{pattern}: matches no file")
        if found & covered:
            problems.append(f"{pattern}: overlaps a scan")
    return problems


def table_targets(text: str) -> dict[str, set[str]]:
    """The target table of the README: workflow to targets."""
    rows = re.findall(r"(?m)^\| `([\w.-]+\.ya?ml)` \|(.*)\|$", text)
    return {name: set(re.findall(r"`([^`]+)`", cell)) for name, cell in rows}


def workflows() -> dict[str, dict]:
    paths = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
    return {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in paths}


def is_python(root: Path, name: str) -> bool:
    """A regular file in the repository named or starting like Python."""
    path = root / name
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return False
    if path.suffix in (".py", ".pyw"):
        return True
    with path.open("rb") as handle:
        return bool(re.match(rb"#!.*python", handle.readline()))


def tracked_python() -> set[str]:
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return {name for name in filter(None, listed.split("\0")) if is_python(ROOT, name)}


def synced_copies(sources: set[str]) -> set[str]:
    """Plugin copies whose shared source is among ``sources``."""
    return {
        (plugin / rel).relative_to(ROOT).as_posix()
        for rel, source in sync.source_map(ROOT).items()
        if source.relative_to(ROOT).as_posix() in sources
        for plugin in sync.plugin_dirs(ROOT)
    }


def covered() -> set[str]:
    """Every file a scan proves, with the synced copies."""
    found = {
        Path(path).relative_to(ROOT).as_posix()
        for name, workflow in workflows().items()
        for target in guard_targets(name, workflow)[0]
        for match in glob.glob(target, root_dir=ROOT) or [target]
        for path in bandit_scan.expected_files(str(ROOT / match))
    }
    return found | synced_copies(found)


def excluded() -> dict[str, set[str]]:
    return {pattern: set(glob.glob(pattern, root_dir=ROOT)) for pattern in EXCLUDED}


def job(run: str, step: dict | None = None, **keys) -> dict:
    """A workflow with one job of one step; ``keys`` extend the job."""
    return {"jobs": {"a": {"steps": [{"run": run} | (step or {})]} | keys}}


class TestReading(unittest.TestCase):
    def test_comments_names_and_lookups_are_not_commands(self):
        workflow = yaml.safe_load(
            "jobs:\n  a:\n    steps:\n"
            "      - name: npx bats and uvx ruff and pip install x\n"
            "        run: |\n"
            "          # npx bats; uvx ruff; python3 tools/ci/bandit_scan.py x\n"
            "          command -v npx >/dev/null || command -v uvx  # pip install y\n"
            "          echo 'pip install z'\n"
        )
        self.assertEqual(unpinned("w.yml", workflow), [])
        self.assertEqual(cutoff_problems(workflow), [])
        self.assertEqual(guard_targets("w.yml", workflow), ([], []))


class TestCutoff(unittest.TestCase):
    def test_every_job_that_resolves_with_uv_has_the_guards_date(self):
        found = workflows()
        self.assertTrue(
            any(
                resolves(*call)
                for workflow in found.values()
                for _, _, step, _ in steps(workflow)
                for words, _ in commands(step.get("run", ""))
                for call in calls(words)
            )
        )
        for name, workflow in found.items():
            with self.subTest(workflow=name):
                self.assertEqual(cutoff_problems(workflow), [])

    def test_accepted_and_refused_workflows(self):
        dated = {"UV_EXCLUDE_NEWER": DATE}
        other = {"UV_EXCLUDE_NEWER": "2000-01-01T00:00:00Z"}
        for accepted in (
            job("uvx x", env=dated),
            {"env": dated} | job("uv sync"),
            job("uv --version; pipx install uv==1.0"),
        ):
            with self.subTest(accepted=accepted):
                self.assertEqual(cutoff_problems(accepted), [])
        for refused in (
            job("uvx x"),
            job("uv run x"),
            job("uv tool install x"),
            job("uv pip install x"),
            job("uv sync"),
            job("uv --directory d run x"),
            job('echo "$(uv run x)"'),
            job("bash -c 'uvx x'"),
            job("uvx x", step={"env": dated}),
            job("uvx x", env=other),
            job("true", step={"env": other}, env=dated),
            job("UV_EXCLUDE_NEWER=2000 uvx x", env=dated),
            job("uvx --exclude-newer 2000 x", env=dated),
        ):
            with self.subTest(refused=refused):
                self.assertTrue(cutoff_problems(refused))


class TestExactVersions(unittest.TestCase):
    def test_no_workflow_installs_an_unversioned_package(self):
        for name, workflow in workflows().items():
            with self.subTest(workflow=name):
                self.assertEqual(unpinned(name, workflow), [])

    def test_accepted_commands(self):
        for line in (
            "npx -y @a/b@1.2.3 x",
            "npx --yes b@1.2.3-rc.1 2>/dev/null",
            'npm install -g "@a/b@1.2.3" >/dev/null 2>&1',
            "npm --prefix d i --prefix e a@1.2.3 b@4.5.6",
            "npm exec --yes -- a@1.2.3 b",
            "npm ci && npm ls a",
            "pipx install 'a==1.0'",
            "pipx run a==1.0rc1 b",
            "pipx run --spec a==1.0 b",
            "pip --quiet install a[x]==1.0 --quiet",
            "pip3 install --require-hashes -r requirements.txt",
            "python -m pip install --break-system-packages a==1.0.post1",
            "uvx --with a==1.0 'b[toml]@1.8.6' c",
            "uvx --from a==1.0 b",
            "uv run --with a==1.0 --no-project python x.py",
            "uv tool install --python 3.12 a==1.0",
        ):
            with self.subTest(line=line):
                self.assertEqual(unpinned("w.yml", job(line)), [])

    def test_refused_commands(self):
        for line in (
            "npx --yes bats x",
            "npx -p bats@1.0.0 bats",
            "npx bats@latest",
            "if ! npm install -g a; then exit 1; fi",
            "npm i a@^1.2.3",
            "npm --prefix d exec a",
            "pipx install a",
            "pipx run a",
            "pipx run --spec a b",
            "a || python3 -m pip install --quiet pyyaml",
            "pip3 install 'pyyaml>=6'",
            "pip install --upgrade pip",
            "pip --no-cache-dir install a",
            "pip install a==1.0 --quiet b",
            "pip install -r requirements.txt",
            "pip install -rrequirements.txt",
            "pip install -e .",
            "uvx ruff",
            "uvx --with pyyaml coverage@7.6.7 run",
            "uv run --with=pyyaml python x.py",
            "uv tool run ruff",
            'npm install "@a/b@$version"',
        ):
            with self.subTest(line=line):
                self.assertTrue(unpinned("w.yml", job(line)))

    def test_the_variable_form_is_allowed_only_from_its_file(self):
        file = "tools/plugin-evals/claude-version"
        install = 'npm install "@anthropic-ai/claude-code@$version"'
        read = f'version="$(cat {file})"\n{install}'
        self.assertEqual(unpinned("ci.yml", job(read)), [])
        self.assertTrue(unpinned("other.yml", job(read)))
        self.assertTrue(unpinned("ci.yml", job(install)))
        self.assertTrue(unpinned("ci.yml", job(f"version=latest\n{install}")))
        pin = (ROOT / file).read_text(encoding="utf-8").strip()
        self.assertRegex(pin, r"^\d+\.\d+\.\d+$")


class TestGuardCalls(unittest.TestCase):
    CALL = f"python3 {GUARD} $SRC"

    def test_every_call_can_fail_its_job_and_resolves(self):
        for name, workflow in workflows().items():
            with self.subTest(workflow=name):
                self.assertEqual(guard_targets(name, workflow)[1], [])

    def test_targets_resolve_with_workflow_job_and_step_env(self):
        workflow = job(
            f"set -e\npython3 {GUARD} $A ${{B}} \\\n  $C d\n",
            step={"env": {"C": "c"}},
            env={"B": "b1 b2"},
        ) | {"env": {"A": "a", "B": "no", "C": "no"}}
        self.assertEqual(
            guard_targets("w.yml", workflow), (["a", "b1", "b2", "c", "d"], [])
        )

    def test_an_unresolved_variable_names_the_workflow_and_target(self):
        self.assertEqual(
            guard_targets("w.yml", job(self.CALL)),
            ([], ["w.yml: unresolved target $SRC"]),
        )

    def test_calls_that_cannot_fail_the_job_do_not_count(self):
        call, env = self.CALL, {"env": {"SRC": "a"}}
        self.assertEqual(guard_targets("w.yml", job(call, **env))[0], ["a"])
        for refused in (
            job(f"{call} || true", **env),
            job(f"{call} || :\necho", **env),
            job(f"{call}; true", **env),
            job(f"{call} | tee log", **env),
            job(f"{call} && true\necho", **env),
            job(f"{call} &", **env),
            job(f"({call}) || true", **env),
            job(f'echo "$({call})"', **env),
            job(f"bash -c '{call}' || true", **env),
            job(f"set +eu\n{call}\necho", **env),
            job(f"if {call}; then :; fi", **env),
            job(f"! {call}", **env),
            job(f"set +e\n{call}\necho", **env),
            job(f"if false; then\n{call}\nfi", **env),
            job(call, step={"if": False}, **env),
            job(call, step={"continue-on-error": True}, **env),
            job(call, step={"shell": "bash {0}"}, **env),
            job(call, **env, **{"if": False}),
            job(call, **env, **{"continue-on-error": True}),
        ):
            with self.subTest(refused=refused):
                self.assertEqual(guard_targets("w.yml", refused)[0], [])
        for text in (f"echo {call}", f"# {call}", f"ruff check {GUARD}"):
            with self.subTest(text=text):
                self.assertEqual(guard_targets("w.yml", job(text, **env))[0], [])


class TestScannedFiles(unittest.TestCase):
    def test_python_files_are_found_by_suffix_or_shebang(self):
        shebang = b"#!/usr/bin/env python3\n"
        accepted = {"a.py": b"", "b.pyw": b"", "c": shebang, "d.sh": shebang}
        refused = {"e.sh": b"#!/bin/sh\n", "f": b"\n" + shebang, "g.txt": b"python\n"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            (root / "dir.py").mkdir(parents=True)
            (Path(tmp) / "out.py").write_bytes(shebang)
            for name, content in (accepted | refused).items():
                (root / name).write_bytes(content)
            (root / "in").symlink_to("c")
            (root / "out.py").symlink_to("../out.py")
            names = [*accepted, *refused, "in", "out.py", "dir.py", "gone.py"]
            found = {name for name in names if is_python(root, name)}
        self.assertEqual(found, {*accepted, "in"})

    def test_a_shebang_alone_does_not_count_as_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("tool", "tool.pyw"):
                path = Path(tmp) / name
                path.write_bytes(b"#!/usr/bin/env python3\n")
                self.assertEqual(bandit_scan.expected_files(str(path)), set())
            self.assertEqual(bandit_scan.expected_files(tmp), set())

    def test_every_tracked_python_file_is_scanned_copied_or_excluded(self):
        rest = tracked_python() - covered()
        self.assertEqual(sorted(rest.difference(*excluded().values())), [])

    def test_each_exclusion_is_test_code_that_no_scan_covers(self):
        self.assertEqual(exclusion_problems(excluded(), covered()), [])

    def test_accepted_and_refused_exclusions(self):
        for pattern in ("p/tests/test_*.py", "p/tests/support.py", "p/evals/case/*.py"):
            self.assertEqual(exclusion_problems({pattern: {"f"}}, {"g"}), [])
        for matches in (
            {"p/scripts/*.py": {"f"}},
            {"p/tests/*.py": {"f"}},
            {"p/tests/test_*.py": set()},
            {"p/tests/test_*.py": {"f", "g"}},
        ):
            with self.subTest(matches=matches):
                self.assertTrue(exclusion_problems(matches, {"g"}))


class TestReadmeTable(unittest.TestCase):
    def test_the_table_names_the_targets_of_the_workflows(self):
        found = {
            name: set(guard_targets(name, workflow)[0])
            for name, workflow in workflows().items()
        }
        self.assertEqual(table_targets(README), {n: t for n, t in found.items() if t})

    def test_a_table_row_is_read(self):
        row = "| `w.yml` | `a`, `b/*.py` (note) |"
        self.assertEqual(table_targets(row), {"w.yml": {"a", "b/*.py"}})


if __name__ == "__main__":
    unittest.main()
