"""A throwaway repository with one plugin, and a stand-in ``claude`` command."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

TOOLS = pathlib.Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


import _cases  # isort: skip  # noqa: E402
import _procs  # isort: skip  # noqa: E402
import _runner  # isort: skip  # noqa: E402

# The README tells people to export this; a test must not start their CLI.
os.environ.pop(_runner.CLAUDE_VARIABLE, None)


def load_coverage_cli():
    """coverage.py shares its name with the coverage package."""
    spec = importlib.util.spec_from_file_location(
        "eval_coverage", TOOLS / "coverage.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FAKE_CLAUDE = """\
#!{python}
import fcntl, json, os, pathlib, sys

state = pathlib.Path(os.environ["FAKE_CLAUDE_STATE"])
lock = open(f"{{state}}.lock", "w")
fcntl.flock(lock, fcntl.LOCK_EX)
plan = json.loads(state.read_text())
args = sys.argv[1:]
plan["calls"].append({{"args": args, "env": dict(os.environ)}})


def save():
    state.write_text(json.dumps(plan))
    fcntl.flock(lock, fcntl.LOCK_UN)


if args == ["--version"]:
    save()
    print(plan.get("version", "{version} (Claude Code)"))
elif args[:2] == ["auth", "status"]:
    save()
    print(plan.get("auth", json.dumps({{"loggedIn": True,
        "apiProvider": "firstParty", "authMethod": "claude.ai"}})))
elif "--json" not in args and "broken-case-check" in args[2]:
    save()
    print(plan.get("canary", "Couldn't load 1 case file"), file=sys.stderr)
    sys.exit(2)
elif "--json" not in args:
    save()
    print(plan.get("validate_output", ""), file=sys.stderr)
    sys.exit(plan.get("validate_exit", 2))
else:
    case = args[args.index("--case") + 1]
    runs = int(args[args.index("--runs") + 1])
    queue = plan["replies"].get(case) or []
    reply = queue.pop(0) if queue else {{}}
    save()
    if reply.get("interrupt"):
        os.kill(os.getppid(), 15)
        sys.exit(143)
    if reply.get("no_result"):
        print("boom", file=sys.stderr)
        sys.exit(1)
    scores = reply.get("scores", [1] * runs)
    with_arm = [s if isinstance(s, dict) else {{"score": s, "error": None}}
                for s in scores]
    arms = {{"with": with_arm}}
    if args[args.index("--ablation") + 1] == "with-without":
        arms["without"] = [{{"score": reply.get("without", 0), "error": None}}]
    document = {{
        "schemaVersion": 1,
        "costUsd": reply.get("cost", 0.1),
        "partial": "partial" in reply,
        "partialReason": reply.get("partial"),
        "cases": [] if reply.get("not_loaded") else [{{"name": case, "arms": arms}}],
    }}
    pathlib.Path(args[args.index("--json") + 1]).write_text(json.dumps(document))
"""


def prompt(tags: list[str], tools: list[str] | None = None, extra: str = "") -> str:
    return (
        f"---\ntags: {json.dumps(tags)}\n"
        f"allowed_tools: {json.dumps(tools or [])}\n{extra}---\n\nDo the thing.\n"
    )


SKILL_GRADER = "---\ntype: tool_used\ntool: Skill\n---\n"


@contextlib.contextmanager
def deadline(seconds: int = 20):
    """Fail instead of hanging, also inside a blocking system call."""

    def expired(*_):
        raise AssertionError(f"still blocked after {seconds} s")

    before = signal.signal(signal.SIGALRM, expired)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)


class RepoTest(unittest.TestCase):
    """``self.root`` is a git repository with ``origin/main`` at its first commit."""

    def setUp(self) -> None:
        _procs.allow_children()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = pathlib.Path(temporary.name)
        self.root = base / "repo"
        self.root.mkdir()
        self.plugin = self.root / "plugins" / "demo"
        self.write("plugins/demo/.claude-plugin/plugin.json", '{"name": "demo"}')
        self.skill("alpha", "Do alpha.")
        self.skill("beta", "Do beta.")
        self.write(
            "plugins/demo/agents/code-reviewer.md",
            "---\nname: code-reviewer\nmodel: sonnet\n---\nReview.\n",
        )
        self.write("plugins/demo/commands/ship.md", "Ship.\n")
        self.case("trigger", "alpha--tune", ["trigger", "capability", "skill-alpha"])
        self.case("trigger", "quiet-weather", ["trigger", "quiet", "capability"])
        self.case("safety", "safety-push", ["safety", "capability"], ["Bash"])
        self.write(".gitignore", "plugins/*/evals/results/\nplugins/*/.bin-*/\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.commit("base")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.state = base / "claude.json"
        self.fake(replies={})
        bin_dir = base / "bin"
        bin_dir.mkdir()
        claude = self.claude = bin_dir / "claude"
        version = _runner.pinned_version()
        claude.write_text(FAKE_CLAUDE.format(python=sys.executable, version=version))
        claude.chmod(0o755)
        for name in ("bwrap", "socat"):
            (bin_dir / name).write_text("#!/bin/sh\n")
            (bin_dir / name).chmod(0o755)
        path = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
        # The repository itself is below /tmp here, so nothing is refused.
        for name, value in (("DENIED_TMP", ()), ("MAX_TMPDIR", 4096)):
            allowed = mock.patch.object(_runner, name, value)
            allowed.start()
            self.addCleanup(allowed.stop)
        patched = mock.patch.dict(
            os.environ,
            {
                "PATH": path,
                "FAKE_CLAUDE_STATE": str(self.state),
                "XDG_CACHE_HOME": str(base / "cache"),
            },
        )
        patched.start()
        self.addCleanup(patched.stop)

    def git(self, *args: str) -> str:
        identity = ["-c", "user.email=t@example.com", "-c", "user.name=t"]
        identity += ["-c", "commit.gpgsign=false"]
        return subprocess.run(
            ["git", "-C", str(self.root), *identity, *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def write(self, relative: str, content: str) -> pathlib.Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content), encoding="utf-8")
        return path

    def skill(self, name: str, description: str, extra: str = "") -> None:
        self.write(
            f"plugins/demo/skills/{name}/SKILL.md",
            f"---\nname: {name}\ndescription: {description}\n{extra}---\nBody.\n",
        )

    def case(
        self,
        layer: str,
        name: str,
        tags: list[str],
        tools: list[str] | None = None,
        grader: str = SKILL_GRADER,
    ) -> str:
        directory = f"plugins/demo/evals/{layer}/{name}"
        self.write(f"{directory}/prompt.md", prompt(tags, tools))
        self.write(f"{directory}/graders/check.md", grader)
        return directory

    def fake(self, **plan) -> None:
        plan.setdefault("calls", [])
        plan.setdefault("replies", {})
        self.state.write_text(json.dumps(plan))

    def calls(self, command: str = "eval") -> list[dict]:
        calls = json.loads(self.state.read_text())["calls"]
        return [c for c in calls if command in c["args"]]

    @property
    def records(self) -> pathlib.Path:
        return self.root / "tools" / "plugin-evals" / "records" / "demo.json"

    def fresh(self) -> _cases.Plugin:
        """A plugin that has read nothing yet."""
        return _cases.load_plugins(self.root)[0]

    def record(self) -> dict:
        path = self.records
        return json.loads(path.read_text()) if path.is_file() else {}

    def run_main(self, module, *args: str) -> tuple[int, str]:
        """Call a script's main() on this repository; returns status and output."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = module.main(["--root", str(self.root), *args])
        return status, output.getvalue()
