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
import sys
import tempfile
from collections.abc import Iterator, Mapping

import _procs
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
)
# Credentials of other services: nothing under test needs them.
REMOVED_PREFIXES = ("AWS_", "CLOUDSDK_", "GOOGLE_", "AZURE_", "PULUMI_", "ARGOCD_")
# Other common secret names, plural or numbered too.
SECRET_NAME = re.compile(
    r"(?:TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|CREDENTIALS?|APIKEY|ACCESSKEY"
    r"|SECRETKEY|PRIVATEKEY|_KEY|_PAT|_PASS|_PWD|_AUTH|_DSN|WEBHOOK(?:_URL)?"
    r"|(?:^|_)JWT|(?:DATABASE|DB|REDIS|MONGO\w*|POSTGRES\w*|MYSQL|AMQP)_UR[LI]"
    r"|AUTH_CONFIG|CUSTOM_HEADERS)S?(?:_?\d+)?$",
    re.IGNORECASE,
)
# The subscription login may be one of these.
LOGIN_PREFIX = "CLAUDE_CODE_OAUTH_"
# A key is a setting's name, not a secret; _git_config drops the pairs that carry one.
KEPT_PREFIXES = (LOGIN_PREFIX, "GIT_CONFIG_KEY_")
# Public key fingerprints for the CLI's TLS, not a secret.
KEPT_NAMES = frozenset({"BUN_TLS_EXTRA_DISTRUSTED_KEYS"})
# Common git settings that hold a login, and an address with a user in it.
LOGIN_SETTING = re.compile(
    r"^credential\.|\.extraheader$|(?:pass|password|token|secret)$", re.IGNORECASE
)
USER_IN_URL = re.compile(r"://[^/]*@")
# A proxy may be written as user:password@host, without a scheme.
USER_IN_PROXY = re.compile(r":.*@")
# The settings git takes from the environment: the pairs, their count, and the
# one string that holds several.
GIT_PAIRS = re.compile(r"GIT_CONFIG_(KEY_|VALUE_|COUNT$|PARAMETERS$)")
# No environment holds more pairs than a number of this length counts.
COUNT_DIGITS = 6
# Limits of the CLI that end like a secret.
LIMIT_NAME = re.compile(r"MAX_\w*TOKENS$")
# A variable that names a file or directory stays: the CLI hides what it points
# to from the sandboxed shell, and can only do so while it is set.
PATH_VARIABLES = ("GOOGLE_APPLICATION_CREDENTIALS", "CLOUDSDK_CONFIG")
PATH_SUFFIXES = ("_FILE", "_DIR", "_HOME")
SUBSCRIPTION_METHODS = ("claude.ai", "oauth_token")
GATED_TOOLS = ("Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch")
TMPDIR_VARIABLE = "PLUGIN_EVAL_TMPDIR"
# The CLI puts each run's workspace under TMPDIR and lets the sandbox write it,
# but also denies writes to these, and the deny wins. Seen with CLI 2.1.356:
# on a version bump, check whether this workaround can go.
DENIED_TMP = ("/tmp", "/var/tmp", "/dev/shm")  # nosec B108
# The sandbox's Unix sockets sit below TMPDIR, as
# /claude-eval-XXXXXX/tmp/claude-socks-<16 hex>.sock, and Linux allows a socket
# path of 107 bytes. A longer TMPDIR and the sandbox does not start.
MAX_TMPDIR = 49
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
    # Where the workspaces go; None keeps the system's TMPDIR.
    tmpdir: str | None = None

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


def _removed(name: str) -> bool:
    if name in PATH_VARIABLES or name.endswith(PATH_SUFFIXES):
        return False
    if name in REMOVED_VARIABLES or name.startswith(REMOVED_PREFIXES):
        return True
    if name.startswith(KEPT_PREFIXES) or name in KEPT_NAMES or LIMIT_NAME.search(name):
        return False
    return bool(SECRET_NAME.search(name))


def _is_denied(path: str) -> bool:
    real = os.path.realpath(path)
    return any(
        pathlib.Path(real).is_relative_to(os.path.realpath(d)) for d in DENIED_TMP
    )


def workspace_tmpdir(env: Mapping[str, str]) -> str | None:
    """A TMPDIR in whose workspaces sandboxed Bash can write, or None when the
    system's own already is one (macOS)."""
    named = env.get(TMPDIR_VARIABLE)
    system = env.get("TMPDIR") or tempfile.gettempdir()
    if not named and sys.platform == "darwin" and not _is_denied(system):
        return None
    cache = env.get("XDG_CACHE_HOME", "")
    if not os.path.isabs(cache):
        cache = "~/.cache"
    path = os.path.expanduser(named or f"{cache}/plugin-evals")
    _check_tmpdir(path)
    _make_own(path)
    return os.path.realpath(path)


def _make_own(path: str) -> None:
    """Create the directory, and refuse one that others write or you cannot use."""
    try:
        pathlib.Path(path).mkdir(mode=0o700, parents=True, exist_ok=True)
        status = os.stat(path)
    except OSError as exc:
        raise _unusable(path, f"cannot be created: {exc.strerror}") from exc
    if status.st_uid != os.getuid() or status.st_mode & 0o022:
        raise _unusable(path, "is not yours alone to write")
    if not os.access(path, os.W_OK | os.X_OK):
        raise _unusable(path, "cannot be written or entered")


def _unusable(path: str, problem: str) -> EvalError:
    return EvalError(
        f"{path} {problem}; set {TMPDIR_VARIABLE} to a short directory of your own"
    )


def _check_tmpdir(path: str) -> None:
    real = os.path.realpath(path)
    if real in ("/", os.path.realpath(os.path.expanduser("~"))):
        raise _unusable(path, "is the root or your home directory")
    if _is_denied(path):
        below = ", ".join(DENIED_TMP)
        raise _unusable(path, f"is below {below}, where sandboxed Bash cannot write")
    if sys.platform != "darwin" and len(os.fsencode(real)) > MAX_TMPDIR:
        problem = f"is longer than {MAX_TMPDIR} bytes"
        raise _unusable(path, f"{problem}, so the sandbox could not create its sockets")


def _carries_login(key: str, value: str) -> bool:
    if USER_IN_URL.search(key):
        return True
    # An empty value holds nothing and switches off a login set in a file.
    if not value:
        return False
    if LOGIN_SETTING.search(key) or USER_IN_URL.search(value):
        return True
    return key.lower().endswith("proxy") and bool(USER_IN_PROXY.search(value))


def _git_config(env: dict) -> dict:
    """``env`` without the common git settings that carry a login. Git stops on
    a gap, so the pairs that stay are numbered again."""
    rest = {k: v for k, v in env.items() if not GIT_PAIRS.match(k)}
    count = env.get("GIT_CONFIG_COUNT", "")
    if len(count) > COUNT_DIGITS or not count.isdecimal():
        return rest
    kept = []
    # Bounded by the environment, whatever the count claims.
    for index in range(min(int(count), len(env))):
        key = env.get(f"GIT_CONFIG_KEY_{index}")
        value = env.get(f"GIT_CONFIG_VALUE_{index}")
        if key is None or value is None or _carries_login(key, value):
            continue
        kept.append((key, value))
    for index, (key, value) in enumerate(kept):
        rest |= {f"GIT_CONFIG_KEY_{index}": key, f"GIT_CONFIG_VALUE_{index}": value}
    return rest | {"GIT_CONFIG_COUNT": str(len(kept))}


def child_env(
    base: Mapping[str, str],
    stub_dir: pathlib.Path | None = None,
    tmpdir: str | None = None,
) -> dict:
    env = _git_config({k: v for k, v in base.items() if not _removed(k)})
    if tmpdir:
        env["TMPDIR"] = tmpdir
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


def _claude(executable: str, args: list[str], env: dict):
    return _procs.run([executable, *args], env)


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
    """Shell grants need a sandbox, and the stubs have to win on PATH. Every
    run needs ``ps``, to end what it started."""
    if any(_grants_shell(c) for c in cases):
        _check_sandbox_backend()
        _check_shadowed_stubs()
    _procs.ps_path()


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
                f"another run_suite.py, or a process it left, is working on "
                f"{plugin.name}; wait for it"
            ) from exc
        _procs.INHERITED.add(handle.fileno())
        try:
            yield
        finally:
            _procs.INHERITED.discard(handle.fileno())


def remove_leftovers(plugin: Plugin) -> None:
    """Delete copies left by a killed suite. Call only while holding the lock."""
    for directory in plugin.root.glob(f"{STUB_DIR_PREFIX}*"):
        shutil.rmtree(directory, ignore_errors=True)


def _remove_unless_used(directory: pathlib.Path) -> None:
    """The stand-ins stay while a process that would look for them is alive."""
    alive = sorted(_procs.survivors())
    if alive:
        print(
            f"kept {directory}: these processes are still alive: "
            f"{', '.join(str(p) for p in alive)}. End them, then delete it."
        )
        return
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
        _remove_unless_used(target)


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
