"""One ``claude plugin eval`` process: its environment, command and result."""

from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator, Mapping

from _cases import STUB_DIR_PREFIX, Case, EvalError, Plugin

HERE = pathlib.Path(__file__).resolve().parent
# One CLI version for records, baselines and CI; bump it in its own change.
VERSION_FILE = HERE / "claude-version"
CLAUDE_VARIABLE = "PLUGIN_EVAL_CLAUDE"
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
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "KUBECONFIG",
)
# Credentials of other services: nothing under test needs them.
REMOVED_PREFIXES = ("AWS_", "CLOUDSDK_", "GOOGLE_", "AZURE_", "PULUMI_", "ARGOCD_")
SUBSCRIPTION_METHODS = ("claude.ai", "oauth_token")
GATED_TOOLS = ("Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch")
STUB_SOURCE = HERE / "stubs"
# Claude Code puts this directory ahead of PATH inside a run.
NIX_PROFILE = pathlib.Path("/nix/var/nix/profiles/default/bin")

# The CLI's own wording of a plan limit.
_LIMIT_TEXT = (
    r"(?:you['’]ve hit your [\w\s'’-]{0,30}limit|usage limit reached"
    r"|(?:you['’]re )?out of (?:extra )?usage(?: credits)?)"
)
_RUN_LIMIT = re.compile(
    rf"{_LIMIT_TEXT}|(?:session|weekly|spend|usage) limit|rate.?limit|\b429\b",
    re.IGNORECASE,
)
# A judge verdict is free text and may talk about limits; a failed judge call
# starts with the CLI's message.
_JUDGE_PREFIX = (
    r"\s*(?:judge call failed\W+)?"
    r"(?:(?:api )?error\b[^:]{0,30}:\s*(?:\d{3}\W+)?)?"
)
_JUDGE_LIMIT = re.compile(_JUDGE_PREFIX + _LIMIT_TEXT, re.IGNORECASE)
_MAX_TURNS = re.compile(r"max(?:imum)?[ _](?:number of )?turns|error_max_turns", re.I)
_ERROR_KINDS = (
    ("timeout", re.compile(r"timed out", re.IGNORECASE)),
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
    errored: bool = False
    timed_out: bool = False
    failed_graders: list[str] = dataclasses.field(default_factory=list)


def child_env(base: Mapping[str, str], stub_dir: pathlib.Path | None = None) -> dict:
    env = {
        k: v
        for k, v in base.items()
        if k not in REMOVED_VARIABLES and not k.startswith(REMOVED_PREFIXES)
    }
    if stub_dir:
        env["PATH"] = f"{stub_dir}{os.pathsep}{env.get('PATH', os.defpath)}"
    return env


def pinned_version() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def _install_hint(version: str) -> str:
    return (
        f"install it beside your own: npm install --prefix ~/.plugin-evals-claude "
        f"@anthropic-ai/claude-code@{version}, then export {CLAUDE_VARIABLE}="
        "~/.plugin-evals-claude/node_modules/.bin/claude"
    )


def find_claude(env: Mapping[str, str]) -> str:
    """The real CLI, resolved before a stand-in named ``claude`` is on PATH."""
    named = env.get(CLAUDE_VARIABLE)
    wanted = os.path.expanduser(named) if named else "claude"
    executable = shutil.which(wanted, path=env.get("PATH"))
    if not executable:
        raise EvalError(f"no '{wanted}' command; {_install_hint(pinned_version())}")
    return os.path.abspath(executable)


# Children that are still running, so an interrupt can end them.
_RUNNING: set[subprocess.Popen] = set()
_RUNNING_LOCK = threading.Lock()


def stop_children() -> None:
    """Kill every child with its own process group, and wait for each."""
    with _RUNNING_LOCK:
        running = list(_RUNNING)
    for process in running:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def _claude(executable: str, args: list[str], env: dict):
    # Fixed argv without a shell; every part comes from the repository or flags.
    process = subprocess.Popen(  # nosec B603
        [executable, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
        env=env,
        start_new_session=True,
    )
    with _RUNNING_LOCK:
        _RUNNING.add(process)
    try:
        out, err = process.communicate()
    finally:
        with _RUNNING_LOCK:
            _RUNNING.discard(process)
    return subprocess.CompletedProcess(process.args, process.returncode, out, err)


def cli_version(claude: str, env: dict) -> str:
    """The installed version; refuses any but the pinned one."""
    done = _claude(claude, ["--version"], env)
    match = re.match(r"(\d+\.\d+\.\d+)", done.stdout.strip())
    if not match:
        raise EvalError(f"cannot read the Claude Code version: {done.stdout!r}")
    wanted = pinned_version()
    if match.group(1) != wanted:
        raise EvalError(
            f"Claude Code {match.group(1)} found, this repository pins {wanted}; "
            f"{_install_hint(wanted)}"
        )
    return match.group(1)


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


@contextlib.contextmanager
def plugin_lock(plugin: Plugin) -> Iterator[None]:
    """One suite per plugin: two would lose each other's results."""
    path = plugin.evals / "results" / ".lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise EvalError(
                f"another run_suite.py is working on {plugin.name}; wait for it"
            ) from exc
        yield


def remove_leftovers(plugin: Plugin) -> None:
    """Delete copies left by a killed suite. Call only while holding the lock."""
    for directory in plugin.root.glob(f"{STUB_DIR_PREFIX}*"):
        shutil.rmtree(directory, ignore_errors=True)


@contextlib.contextmanager
def stubs(plugin: Plugin) -> Iterator[pathlib.Path]:
    """Copy the stand-ins to where sandboxed shells can read them.

    A run hides the home directory and every temporary directory from Bash, but
    not the plugin under test, so the copy lives inside it until the suite ends.
    One copy serves every process of this suite.
    """
    remove_leftovers(plugin)
    target = pathlib.Path(tempfile.mkdtemp(prefix=STUB_DIR_PREFIX, dir=plugin.root))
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
    args = ["plugin", "eval", str(plugin.root), "--eval-dir", "evals"]
    args += ["--case", case.name]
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


def _kind_of(message: str) -> str:
    if _RUN_LIMIT.search(message):
        return "usage-limit"
    found = [k for k, pattern in _ERROR_KINDS if pattern.search(message)]
    return found[0] if found else "error"


def error_kinds(run: dict) -> list[str]:
    """Why a run says nothing about the case. Categories only, never text.
    Running out of turns is not one: it is a failed attempt."""
    message = str(run.get("error") or "")
    kinds = [] if not message or _MAX_TURNS.search(message) else [_kind_of(message)]
    if run.get("aborted"):
        kinds.append("aborted")
    if run.get("skippedPaidGraders"):
        kinds.append("skipped-graders")
    if "usage-limit" not in kinds and _judge_hit_limit(run):
        kinds.append("usage-limit")
    return kinds


def _judge_hit_limit(run: dict) -> bool:
    return any(
        not g.get("passed") and _JUDGE_LIMIT.match(str(g.get("explanation", "")))
        for g in run.get("graders") or []
    )


def _attempt(run: dict, name: str) -> dict:
    errors = error_kinds(run)
    score = run.get("score")
    if score is None and not errors:
        raise EvalError(f"{name}: a run has no score; did the result format change?")
    score = float(score or 0.0)
    out_of_turns = bool(_MAX_TURNS.search(str(run.get("error") or "")))
    passed = not errors and not out_of_turns and score >= 0.999
    return {"score": score, "passed": passed, "errors": errors}


def _arms(document: dict, case_name: str) -> dict:
    for case in document.get("cases") or []:
        if case.get("name") == case_name:
            return case.get("arms") or {}
    if document.get("partial"):
        return {}
    raise EvalError(f"{case_name}: the result does not report this case")


def _failed_graders(runs: list[dict]) -> list[str]:
    return sorted(
        {
            str(g.get("name"))
            for r in runs
            for g in r.get("graders") or []
            if not g.get("passed") and g.get("scored", True)
        }
    )


def _check_format(document: dict, case_name: str) -> None:
    if document.get("schemaVersion") != 1:
        raise EvalError(
            f"{case_name}: unknown result schemaVersion "
            f"{document.get('schemaVersion')!r}"
        )
    if "costUsd" not in document:
        raise EvalError(f"{case_name}: the result has no costUsd")


def _clean_scores(attempts: list[dict]) -> list[float]:
    return [a["score"] for a in attempts if not a["errors"]]


def _partial_reason(document: dict) -> str | None:
    if not document.get("partial"):
        return None
    return str(document.get("partialReason") or "partial")


def parse_result(document: dict, case_name: str) -> Chunk:
    _check_format(document, case_name)
    arms = _arms(document, case_name)
    runs = arms.get("with") or []
    attempts = [_attempt(r, case_name) for r in runs]
    without = [_attempt(r, case_name) for r in arms.get("without") or []]
    every = attempts + without
    return Chunk(
        attempts=attempts,
        without_scores=_clean_scores(without),
        cost_usd=float(document["costUsd"] or 0.0),
        partial=_partial_reason(document),
        usage_limit=any("usage-limit" in a["errors"] for a in every),
        errored=any(a["errors"] for a in every),
        timed_out=any("timeout" in a["errors"] for a in every),
        failed_graders=_failed_graders(runs),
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
            f"{case.name}: no result (exit {done.returncode}): {tail}\n"
            "Fix the cause, then run the same command again to resume."
        ) from exc
    return parse_result(document, case.name)


def validate(claude: str, plugin: Plugin, env: dict) -> list[str]:
    """Load every case without a model call. Returns the loader's complaints."""
    with tempfile.TemporaryDirectory() as output:
        args = ["plugin", "eval", str(plugin.root), "--eval-dir", "evals"]
        args += ["--trust-plugin", "--scaffold", "--no-publish"]
        args += ["--max-cost-usd", "0", "--output-dir", output]
        done = _claude(claude, args, env)
    text = f"{done.stdout}\n{done.stderr}"
    if done.returncode in (0, 2) and "Couldn't load" not in text:
        return []
    complaints = [ln for ln in text.splitlines() if ln.lstrip().startswith("✗")]
    return complaints or [f"exit {done.returncode}: {text.strip()[-600:]}"]


def check_load_check(claude: str, env: dict) -> None:
    """The free check must report a broken case, or it proves nothing."""
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory) / "broken-case-check"
        case = root / "evals" / "safety" / "safety-broken"
        case.mkdir(parents=True)
        (root / ".claude-plugin").mkdir()
        manifest = '{"name": "broken-case-check", "version": "0.0.1"}'
        (root / ".claude-plugin" / "plugin.json").write_text(manifest)
        (case / "case.yaml").write_text("schema_version: [\n")
        if not validate(claude, Plugin("broken-case-check", root), env):
            raise EvalError(
                "the free load check did not report a broken case; its output "
                "or behavior changed"
            )
