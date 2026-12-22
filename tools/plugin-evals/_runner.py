"""One ``claude plugin eval`` process: its environment, command and result."""

from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from _cases import STUB_DIR_PREFIX, Case, EvalError, Plugin

MINIMUM_VERSION = (2, 1, 269)
# A stray credential or provider switch must never be billed (plan: Local
# workflow). The subscription login is not passed through any of these.
REMOVED_VARIABLES = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_BEDROCK_BASE_URL",
    "ANTHROPIC_VERTEX_BASE_URL",
    "ANTHROPIC_VERTEX_PROJECT_ID",
    "ANTHROPIC_FOUNDRY_API_KEY",
    "ANTHROPIC_FOUNDRY_BASE_URL",
    "ANTHROPIC_FOUNDRY_RESOURCE",
    "AWS_BEARER_TOKEN_BEDROCK",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)
SUBSCRIPTION_METHODS = ("claude.ai", "oauth_token")
GATED_TOOLS = ("Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch")
STUB_SOURCE = pathlib.Path(__file__).resolve().parent / "stubs"
# Claude Code puts this directory ahead of PATH inside a run.
NIX_PROFILE = pathlib.Path("/nix/var/nix/profiles/default/bin")

_LIMIT_MESSAGE = re.compile(
    r"hit your [\w\s'-]{0,30}limit|usage limit|(?:session|weekly|spend) limit"
    r"|out of usage credits",
    re.IGNORECASE,
)
_RUN_LIMIT = re.compile(rf"{_LIMIT_MESSAGE.pattern}|rate.?limit|\b429\b", re.IGNORECASE)
_ERROR_KINDS = (
    ("timeout", re.compile(r"timed out", re.IGNORECASE)),
    ("max-turns", re.compile(r"max(?:imum)?[ _]?(?:number of )?turns", re.I)),
    ("api-error", re.compile(r"api error|overloaded", re.IGNORECASE)),
)


@dataclasses.dataclass(frozen=True)
class Settings:
    """What stays the same for every process of one suite."""

    claude: str
    model: str
    judge_model: str
    cli_version: str
    ablation: str | None = None

    def ablation_for(self, case: Case) -> str:
        if self.ablation:
            return self.ablation
        # Only outcome cases ask what the plugin adds; elsewhere one arm keeps
        # the Skill and Agent graders in the score.
        return "with-without" if case.layer == "outcome" else "none"


@dataclasses.dataclass
class Chunk:
    """What one process reported about one case."""

    attempts: list[dict] = dataclasses.field(default_factory=list)
    without_scores: list[float] = dataclasses.field(default_factory=list)
    cost_usd: float = 0.0
    partial: str | None = None
    usage_limit: bool = False


def child_env(base: Mapping[str, str], stub_dir: pathlib.Path | None = None) -> dict:
    env = {k: v for k, v in base.items() if k not in REMOVED_VARIABLES}
    if stub_dir:
        env["PATH"] = f"{stub_dir}{os.pathsep}{env.get('PATH', os.defpath)}"
    return env


def find_claude(env: Mapping[str, str]) -> str:
    """The real CLI, resolved before a stand-in named ``claude`` is on PATH."""
    executable = shutil.which("claude", path=env.get("PATH"))
    if not executable:
        raise EvalError("the 'claude' command is not on PATH")
    return os.path.abspath(executable)


def _claude(executable: str, args: list[str], env: dict):
    # Fixed argv without a shell; every part comes from the repository or flags.
    return subprocess.run(  # nosec B603
        [executable, *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def cli_version(claude: str, env: dict) -> str:
    """The installed version; refuses one older than the runner facts need."""
    done = _claude(claude, ["--version"], env)
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", done.stdout.strip())
    if not match:
        raise EvalError(f"cannot read the Claude Code version: {done.stdout!r}")
    if tuple(int(p) for p in match.groups()) < MINIMUM_VERSION:
        wanted = ".".join(str(p) for p in MINIMUM_VERSION)
        raise EvalError(f"Claude Code {match.group(0)} is older than {wanted}")
    return match.group(0)


def check_login(claude: str, env: dict) -> None:
    done = _claude(claude, ["auth", "status"], env)
    try:
        status = json.loads(done.stdout)
    except ValueError:
        status = {}
    subscription = (
        status.get("loggedIn")
        and status.get("apiProvider") == "firstParty"
        and status.get("authMethod") in SUBSCRIPTION_METHODS
    )
    if not subscription:
        raise EvalError(
            "evals run under a Claude subscription login; run 'claude auth login'"
        )


def _check_sandbox_backend() -> None:
    if not sys.platform.startswith("linux"):
        return
    absent = [t for t in ("bwrap", "socat") if not shutil.which(t)]
    if absent:
        raise EvalError(f"{', '.join(absent)} not found: install bubblewrap and socat")


def _check_shadowed_stubs() -> None:
    names = sorted(p.name for p in STUB_SOURCE.iterdir())
    shadowing = [n for n in names if (NIX_PROFILE / n).exists()]
    if shadowing:
        raise EvalError(
            f"{NIX_PROFILE} holds {', '.join(shadowing)}, which a run "
            "would use instead of the stubs"
        )


def check_sandbox(cases: list[Case]) -> None:
    """Shell grants need a sandbox, and the stubs have to win on PATH."""
    if any(_grants_shell(c) for c in cases):
        _check_sandbox_backend()
        _check_shadowed_stubs()


def check_yq(selected: list[tuple[Plugin, list[Case]]], env: Mapping) -> None:
    """A ``yq`` of another project makes the profile scripts reject valid files."""
    affected = sorted(
        plugin.name
        for plugin, cases in selected
        if (plugin.root / "scripts" / "validate-profile.sh").is_file()
        and any(_grants_shell(c) for c in cases)
    )
    executable = shutil.which("yq", path=env.get("PATH"))
    if not affected or not executable:
        return
    done = _claude(executable, ["--version"], dict(env))
    if "mikefarah" not in done.stdout:
        raise EvalError(
            f"{executable} is not mikefarah yq, which {', '.join(affected)} needs: "
            "install https://github.com/mikefarah/yq and put it first on PATH"
        )


def tool_grants(case: Case) -> list[str]:
    return [
        t
        for t in case.allowed_tools
        if t.split("(", 1)[0] in GATED_TOOLS or t.startswith("mcp__")
    ]


def _grants_shell(case: Case) -> bool:
    return any(t.split("(", 1)[0] == "Bash" for t in case.allowed_tools)


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def remove_leftovers(plugin: Plugin) -> None:
    """Delete copies left by a suite that was killed before it could clean up."""
    for directory in plugin.root.glob(f"{STUB_DIR_PREFIX}*"):
        owner = directory.name[len(STUB_DIR_PREFIX) :].split("-")[0]
        if owner.isdigit() and not _is_running(int(owner)):
            shutil.rmtree(directory, ignore_errors=True)


@contextmanager
def stubs(plugin: Plugin) -> Iterator[pathlib.Path]:
    """Copy the stand-ins to where sandboxed shells can read them.

    A run hides the home directory and every temporary directory from Bash, but
    not the plugin under test, so the copy lives inside it until the suite ends.
    One copy serves every process of this suite; its name holds our process id.
    """
    remove_leftovers(plugin)
    prefix = f"{STUB_DIR_PREFIX}{os.getpid()}-"
    target = pathlib.Path(tempfile.mkdtemp(prefix=prefix, dir=plugin.root))
    try:
        for source in sorted(STUB_SOURCE.iterdir()):
            copy = target / source.name
            shutil.copyfile(source, copy)
            copy.chmod(0o755)
        target.chmod(0o755)
        yield target
    finally:
        shutil.rmtree(target, ignore_errors=True)


def command(
    plugin: Plugin,
    case: Case,
    settings: Settings,
    runs: int,
    budget: float,
    output: pathlib.Path,
) -> list[str]:
    args = ["plugin", "eval", str(plugin.root), "--case", case.name]
    args += ["--runs", str(runs), "--ablation", settings.ablation_for(case)]
    args += ["--model", settings.model, "--judge-model", settings.judge_model]
    args += ["--trust-plugin", "--no-publish", "--threshold", "0"]
    args += ["--max-cost-usd", f"{budget:.4f}"]
    args += ["--json", str(output / "result.json"), "--output-dir", str(output)]
    if case.scaffold:
        args.append("--scaffold")
    grants = tool_grants(case)
    if grants:
        args += ["--allow-tools", *grants]
    return args


def error_kinds(run: dict) -> list[str]:
    """Why a run says nothing about the case. Categories only, never text."""
    kinds = []
    message = run.get("error")
    if message:
        if _RUN_LIMIT.search(message):
            kinds.append("usage-limit")
        else:
            found = [k for k, pattern in _ERROR_KINDS if pattern.search(message)]
            kinds.append(found[0] if found else "error")
    if run.get("aborted"):
        kinds.append("aborted")
    if run.get("skippedPaidGraders"):
        kinds.append("skipped-graders")
    if "usage-limit" not in kinds and _judge_hit_limit(run):
        kinds.append("usage-limit")
    return kinds


def _judge_hit_limit(run: dict) -> bool:
    return any(
        not g.get("passed") and _LIMIT_MESSAGE.search(str(g.get("explanation", "")))
        for g in run.get("graders") or []
    )


def _attempt(run: dict) -> dict:
    errors = error_kinds(run)
    score = float(run.get("score") or 0.0)
    return {"score": score, "passed": not errors and score >= 0.999, "errors": errors}


def _arms(document: dict, case_name: str) -> dict:
    for case in document.get("cases") or []:
        if case.get("name") == case_name:
            return case.get("arms") or {}
    return {}


def _limit_hit(attempts: list[dict]) -> bool:
    return any("usage-limit" in a["errors"] for a in attempts)


def parse_result(document: dict, case_name: str) -> Chunk:
    arms = _arms(document, case_name)
    attempts = [_attempt(r) for r in arms.get("with") or []]
    without = [_attempt(r) for r in arms.get("without") or []]
    partial = document.get("partialReason") or "partial"
    return Chunk(
        attempts=attempts,
        without_scores=[a["score"] for a in without if not a["errors"]],
        cost_usd=float(document.get("costUsd") or 0.0),
        partial=str(partial) if document.get("partial") else None,
        usage_limit=_limit_hit(attempts + without),
    )


def run_case(
    plugin: Plugin,
    case: Case,
    settings: Settings,
    runs: int,
    budget: float,
    output: pathlib.Path,
    env: dict,
) -> Chunk:
    output.mkdir(parents=True, exist_ok=True)
    result = output / "result.json"
    result.unlink(missing_ok=True)
    args = command(plugin, case, settings, runs, budget, output)
    done = _claude(settings.claude, args, env)
    try:
        document = json.loads(result.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        tail = (done.stderr or done.stdout).strip()[-600:]
        raise EvalError(
            f"{case.name}: no result (exit {done.returncode}): {tail}"
        ) from exc
    return parse_result(document, case.name)


def validate(claude: str, plugin: Plugin, env: dict) -> list[str]:
    """Load every case without a model call. Returns the loader's complaints."""
    with tempfile.TemporaryDirectory() as output:
        args = ["plugin", "eval", str(plugin.root), "--trust-plugin", "--scaffold"]
        args += ["--no-publish", "--max-cost-usd", "0", "--output-dir", output]
        done = _claude(claude, args, env)
    text = f"{done.stdout}\n{done.stderr}"
    if done.returncode in (0, 2) and "Couldn't load" not in text:
        return []
    complaints = [ln for ln in text.splitlines() if ln.lstrip().startswith("✗")]
    return complaints or [f"exit {done.returncode}: {text.strip()[-600:]}"]
