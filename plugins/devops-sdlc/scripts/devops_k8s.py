#!/usr/bin/env python3
"""Entry script of the Kubernetes flow.

Routes: ``generate-profile``, ``tool``, ``exec``, ``preflight`` and ``mcp-check``.

No 0.1.0 command, agent or skill calls this script, and ``devops.py`` imports none
of the modules it uses (ADR-36, ADR-39). This script imports the contained-path,
intention-hash, evidence and process-tree functions of the hash-verified
``devops.py``, the decision function of ``allowlist.py`` and ``redaction.py``.

``generate-profile --repo DIR`` reads the repository through ``discovery.py``
(text only, Make is never run) and prints the version 2 profile on standard output
(FR-8):

* ``--report`` prints the discovery report as JSON instead;
* ``--slug owner/name`` sets ``project.repo`` (default: the GitHub ``origin`` URL of
  ``.git/config``, else ``example/<directory name>``);
* ``--write`` writes ``.claude/devops-sdlc.yml`` atomically, leaves an identical file
  untouched and refuses to replace a different one unless ``--force`` is given. The
  file ``.claude/settings.json`` is never written.

The profile is checked with ``validate_profile`` before anything is printed or
written, and the same repository always gives the same bytes (NFR-20).

``tool [--context C] -- ARGV...`` decides the vector with ``allowlist.decide`` and
starts it only when it is allowed: an argument vector, no shell. The context flag is
injected for ``kubectl``, ``helm`` and ``argocd`` so the process that starts runs
against the context that was decided. A denied vector exits 2 before any process
starts. Every execution writes an intention hash and an immutable evidence file
under ``.artifacts/devops-sdlc/`` and prints the redacted record as JSON (FR-11).

``exec --make-key KEY`` runs ``make <target>`` for the profile ``make`` mapping of
KEY only; a ``null`` mapping reports ``CAPABILITY_ABSENT`` and runs nothing. Make
runs with the isolated kubeconfig ``target/do-sdlc/kubeconfig-local.yaml`` (written
from ``k3d kubeconfig get --all``, only ``k3d-*`` contexts), an empty ``HOME``, an
empty Pulumi home and backend, and without the ``CLOUDFLARE_*``, ``CONTABO_*``,
``PULUMI_*``, ``AWS_*``, ``ARGOCD_*``, ``GH_TOKEN``, ``GITHUB_TOKEN`` and host
``KUBECONFIG`` variables. The Makefile credential lint is
``contract_check.lint_makefile`` with credentials, the one lint of the plugin. It
reads the Makefile (also through a symlink), its ``include`` files and the scripts
its recipes name, and runs first; a violation, a file it cannot scan or a non-local
context exits 2 before make starts.

``preflight [--checkout DIR]...`` proves that the main and rehearsal credentials
are read-only (``kubectl auth can-i --list``) and that each governed repository has
an active default-branch ruleset that requires a pull request and the statuses
``BMAD FR/NFR Review Gate`` and ``devops-sdlc/static-gates`` with no bypass actor
but the app named by ``org_app`` (a ruleset whose bypass list is hidden, or that the
agent identity can bypass, fails; a ruleset that excludes the default branch does not
count); it also runs the Makefile lint over every
checkout. It prints ``PREFLIGHT: ok`` or ``PREFLIGHT: failed`` with one line per
finding (FR-26, NFR-8).

``mcp-check`` is the command of the PreToolUse entry that setup writes (ADR-60). It
reads one hook payload on standard input, decides it with ``mcp_guard.run_hook``
against the ``mcp.servers`` of the profile (``--profile``, else ``$CLAUDE_PROJECT_DIR``
or ``--repo``, then ``.claude/devops-sdlc.yml``; a repository without that file
declares no server), appends the call log line and prints the decision in the hook
format. A tool outside the contract family gets no decision (exit 0, no output, no
log line). Any input or file that cannot be used ends with exit code 2 and a reason
on standard error, never 1, so the entry fails closed.

Network (NFR-13): ``tool`` and ``preflight`` (which runs ``gh api``) refuse with exit
code 2 and no process unless ``--allow-network`` is given, and so does ``exec`` for a
make key of ``NETWORK_MAKE_KEYS`` (cluster life cycle, chart and image work, the three
proofs, ``drill_evidence``, ``ci_list``). ``generate-profile`` and ``mcp-check`` never
reach the network.

Exit codes: 0 done, 1 the profile is invalid, an existing profile would be replaced
without ``--force``, a started process failed or preflight failed, 2 usage error,
unreadable repository, refused vector or refused Makefile.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess  # nosec B404
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import allowlist  # noqa: E402
import contract_check  # noqa: E402
import devops  # noqa: E402
import discovery  # noqa: E402
import mcp_guard  # noqa: E402
import miniyaml  # noqa: E402
import redaction  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["generate_profile", "lint_credentials", "main"]


PUBLIC_MODE = 0o644


def _mode_of(path: Path) -> int:
    """Return the mode of an existing profile, or the public default."""
    return stat.S_IMODE(path.stat().st_mode) if path.is_file() else PUBLIC_MODE


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = _mode_of(path)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".profile-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def generate_profile(repo: str | Path, slug: str | None = None) -> str:
    """Return the YAML profile of ``repo``; raise ``ProfileError`` when invalid."""
    report = discovery.discover(repo)
    name, repository = discovery.project_identity(repo, slug)
    profile = discovery.build_profile(report, name, repository)
    findings = validate_profile.validate(profile, repo)
    if findings:
        raise validate_profile.ProfileError(findings)
    return miniyaml.dumps(profile)


def _store(repo: Path, text: str, force: bool) -> int:
    target = repo / validate_profile.PROFILE_PATH
    for link in (target.parent, target):
        if link.is_symlink():
            print(f"error: {link} is a symlink", file=sys.stderr)
            return 2
    if target.is_file():
        if target.read_text(encoding="utf-8") == text:
            print(f"UNCHANGED: {validate_profile.PROFILE_PATH}")
            return 0
        if not force:
            print(
                f"EXISTS: {validate_profile.PROFILE_PATH} differs; use --force",
                file=sys.stderr,
            )
            return 1
    _write_atomic(target, text)
    print(f"WROTE: {validate_profile.PROFILE_PATH}")
    return 0


def _run(args: argparse.Namespace) -> int:
    repo = Path(args.repo)
    if args.report:
        print(json.dumps(discovery.discover(repo), indent=2, sort_keys=True))
        return 0
    try:
        text = generate_profile(repo, args.slug)
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}", file=sys.stderr)
        return 1
    if args.write:
        return _store(repo, text, args.force)
    sys.stdout.write(text)
    return 0


# --- guarded execution (Story 2.6) -------------------------------------------------

ISOLATED = "target/do-sdlc"
KUBECONFIG_LOCAL = f"{ISOLATED}/kubeconfig-local.yaml"
SCRUBBED_PREFIXES = ("CLOUDFLARE_", "CONTABO_", "PULUMI_", "AWS_", "ARGOCD_")
SCRUBBED_NAMES = ("KUBECONFIG", "GH_TOKEN", "GITHUB_TOKEN")
CONTEXT_FLAG = {"kubectl": "--context", "helm": "--kube-context"}
CONTEXT_FLAG["argocd"] = "--argocd-context"
EMPTY_KUBECONFIG = "apiVersion: v1\nkind: Config\ncontexts: []\n"
MAX_OUTPUT = 200_000
# Largest capture redacted whole; a bigger one is replaced by a note (fail closed).
REDACT_LIMIT = 4_000_000
OVERSIZE_NOTE = "[output over the redaction limit was withheld]\n"
CONTINUATION_BYTES = bytes(range(0x80, 0xC0))
RULESET_PAGE = 100
# Make keys that create clusters, install charts or pull images, or that read GitHub:
# ``exec`` refuses them without ``--allow-network``. The static keys (lint, render,
# schema and policy checks) stay local and need no flag (NFR-13).
NETWORK_MAKE_KEYS = frozenset(
    (
        "k3d_up",
        "k3d_down",
        "deploy_local",
        "rollout_dryrun",
        "shadow_e2e",
        "stack_up",
        "stack_test",
        "stack_logs",
        "stack_down",
        "ci_list",
        "addon_proof",
        "datatier_proof",
        "pipeline_proof",
        "drill_evidence",
    )
)
DEFAULT_TIMEOUT = 600
# Only these verbs are read-only; any other verb (a write verb, an unusual one such as
# approve, sign, connect or use, or the wildcard) fails the preflight.
READ_VERBS = frozenset(("get", "list", "watch"))
SELF_REVIEW = frozenset(
    ("selfsubjectreviews", "selfsubjectaccessreviews", "selfsubjectrulesreviews")
)
REQUIRED_STATUSES = ("BMAD FR/NFR Review Gate", "devops-sdlc/static-gates")
MAKEFILES = ("Makefile", "makefile", "GNUmakefile")

_CAN_I_ROW = re.compile(
    r"(?P<resource>\S*)\s*\[[^\]]*\]\s*\[[^\]]*\]\s*\[(?P<verbs>[^\]]*)\]\s*"
)


class Refused(RuntimeError):
    """The decision function refused the vector; no process was started."""


class Outcome(NamedTuple):
    """What a started (or not started) process left behind."""

    status: str
    exit_code: int | None
    stdout: bytes
    stderr: bytes
    seconds: float


def _names(profile: dict, kind: str) -> list[str]:
    entries = (profile.get("contexts") or {}).get(kind) or []
    return [entry["name"] if isinstance(entry, dict) else entry for entry in entries]


def _text(raw: bytes) -> str:
    """Redact the whole capture, then keep its last MAX_OUTPUT encoded bytes.

    Redaction runs before the cut, so a multi-line secret context (a Secret data block,
    a PEM block) is masked with its header line in view. A capture above REDACT_LIMIT is
    never emitted; a fixed note replaces it whole, so its last JSON line is lost and the
    last-line check of R2, RS and R3 fails closed for make output above 4 MB (4,000,000
    bytes); a target keeps its output well below that. A partial character at the cut
    is dropped.
    """
    if len(raw) > REDACT_LIMIT:
        return OVERSIZE_NOTE
    redacted = redaction.redact(raw.decode("utf-8", "replace")).encode("utf-8")
    cut = redacted[-MAX_OUTPUT:]
    if len(redacted) > len(cut):
        cut = cut.lstrip(CONTINUATION_BYTES)
    return cut.decode("utf-8", "ignore")


@contextmanager
def _forward_stop(process: subprocess.Popen) -> Iterator[None]:
    """On SIGTERM or SIGINT end the child's process tree, then exit with 128+signal.

    The child runs in its own session, so a signal sent to this process alone
    would leave it (``make`` and its recipes) running as an orphan.
    """

    def stop(signum: int, frame: Any) -> None:
        devops.terminate_process_tree(process)
        raise SystemExit(128 + signum)

    names = (signal.SIGTERM, signal.SIGINT)
    try:
        previous = {name: signal.signal(name, stop) for name in names}
    except ValueError:  # not the main thread: no handler can be installed
        yield
        return
    try:
        yield
    finally:
        for name, handler in previous.items():
            signal.signal(name, handler)


def _launch(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> Outcome:
    """Start the vector without a shell and wait; never raises for a failed start."""
    started = time.monotonic()
    try:
        # Decided argv, no shell, no stdin, output captured for redaction.
        process = subprocess.Popen(  # nosec B603
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as error:
        reason = (error.strerror or "cannot start").encode()
        return Outcome("NOT_STARTED", None, b"", reason, 0.0)
    status = "COMPLETED"
    with _forward_stop(process):
        try:
            out, err = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            devops.terminate_process_tree(process)
            out, err = process.communicate()
            status = "TIMEOUT"
    if status == "COMPLETED" and process.returncode:
        status = "FAILED"
    seconds = round(time.monotonic() - started, 3)
    return Outcome(status, process.returncode, out, err, seconds)


def _names_context(argv: list[str]) -> bool:
    return any(token.partition("=")[0] in allowlist.CONTEXT_FLAGS for token in argv)


def _bind_context(argv: list[str], context: str | None) -> list[str]:
    """Inject the context flag so the process runs against the decided context."""
    flag = CONTEXT_FLAG.get(argv[0])
    if flag is None or context is None or _names_context(argv):
        return list(argv)
    return [argv[0], flag, context, *argv[1:]]


def _mcp_credential_names(profile: dict) -> set[str]:
    """The credential variables of the declared MCP servers (ADR-60: proxy only)."""
    mcp = profile.get("mcp")
    servers = (mcp.get("servers") if isinstance(mcp, dict) else None) or []
    return {
        name
        for server in servers
        if isinstance(server, dict)
        for name in server.get("credential_env") or []
    }


def _plain_environment(profile: dict | None = None) -> dict[str, str]:
    hidden = _mcp_credential_names(profile or {})
    kept = {name: v for name, v in os.environ.items() if name not in hidden}
    return {**kept, "CI": "true", "GIT_TERMINAL_PROMPT": "0"}


GIT_REDIRECTS = frozenset(
    (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_EXEC_PATH",
        "GIT_EXTERNAL_DIFF",
        "GIT_SSH",
        "GIT_SSH_COMMAND",
        "GIT_ASKPASS",
        "SSH_ASKPASS",
        "GIT_PAGER",
        "GIT_EDITOR",
        "GIT_PROXY_COMMAND",
        "GIT_SEQUENCE_EDITOR",
    )
)


GIT_READ_VERBS = frozenset(
    "status diff log show rev-parse cat-file blame describe merge-base ls-files".split()
)
GIT_NETWORK_VERBS = frozenset(("fetch", "pull", "push"))
GIT_DIFF_VERBS = frozenset(("diff", "log", "show", "blame"))
GIT_SAFE_KEYS = (
    ("safe.bareRepository", "explicit"),
    ("core.fsmonitor", "false"),
    ("core.pager", "cat"),
    ("diff.external", ""),
)


def _git_position(argv: list[str] | None) -> int | None:
    """The index of the subcommand in a git argv, after an optional ``-C dir`` pair."""
    args = list(argv or [])
    at = 3 if args[1:2] == ["-C"] else 1
    return at if len(args) > at else None


def _git_verb(argv: list[str] | None) -> str | None:
    """The subcommand of a git argv, after an optional leading ``-C dir``."""
    at = _git_position(argv)
    return None if at is None else (argv or [])[at]


GIT_TRUST_SCOPES = ("--system", "--global")


def _git_trusted_directories(env: dict[str, str]) -> list[str]:
    """The ``safe.directory`` values the default system and global config files hold.

    Two fixed reads, ``git config --system --includes --get-all safe.directory`` and
    the same with ``--global``, in git's own order (system first, then global, so an
    empty value in the later file clears the list built so far, as in git). They run in
    a new empty folder made for the read, with ``GIT_CEILING_DIRECTORIES`` set to the
    parent of that folder (git honours only a ceiling that is a proper prefix of the
    working directory), so no repository is found in it or above it, with ``-z`` so a
    value that holds a newline stays one value, and without any ``GIT_CONFIG*`` or
    ``GIT_TRACE*`` variable and without ``GIT_REDIRECTS``, so a caller cannot point
    them at another file; the default files are read. A timeout, a failed start and
    an exit status other than 0 (exit 1 is "no entry") count as no entries. The
    values are returned unchanged, ``*`` and an empty reset included.
    ``GIT_CONFIG_NOSYSTEM`` of the caller is not honoured, as for every other verb.
    """
    base = {
        n: v
        for n, v in env.items()
        if n not in GIT_REDIRECTS and not n.startswith(("GIT_CONFIG", "GIT_TRACE"))
    }
    found: list[str] = []
    with tempfile.TemporaryDirectory(prefix="devops-trust-") as name:
        folder = Path(name)
        base["GIT_CEILING_DIRECTORIES"] = str(folder.parent)
        for scope in GIT_TRUST_SCOPES:
            argv = ["git", "config", "-z", scope, "--includes"]
            argv += ["--get-all", "safe.directory"]
            outcome = _launch(argv, folder, base, 10)
            if outcome.status == "COMPLETED":
                text = bytes(outcome.stdout).decode("utf-8", "replace")
                found.extend(text.split("\0")[:-1])
    return found


def _git_environment(
    env: dict[str, str], argv: list[str] | None = None
) -> dict[str, str]:
    """The environment of a git vector: no redirect, one fixed configuration.

    A bare repository committed inside the service repository would run its own
    ``diff.external`` as soon as git starts inside it, so
    ``safe.bareRepository=explicit`` is forced for every verb. The caller's own
    ``GIT_CONFIG_*`` entries (and the
    ``GIT_CONFIG_GLOBAL``, ``GIT_CONFIG_SYSTEM`` and ``GIT_CONFIG_NOSYSTEM`` overrides)
    are replaced, and the variables that redirect the repository, the work tree or the
    helper programs, that name a transport, askpass, pager or editor program, or that
    switch on ``GIT_TRACE*`` output are dropped. Three classes follow the verb. A
    read-only verb (``GIT_READ_VERBS``) reads no system and no global configuration
    (``GIT_CONFIG_NOSYSTEM=1``, ``GIT_CONFIG_GLOBAL=/dev/null``) and also gets
    ``core.hooksPath=/dev/null``, so no hook or program of the user's files runs.
    Dropping the global file would also drop its ``safe.directory`` entries, and git
    would then refuse a checkout that another user owns. So the entries that the
    user's own global and system configuration already hold (and nothing else) are
    read by ``_git_trusted_directories`` and forwarded unchanged, ``*`` included, in
    the order git itself reads them (system file first, then global, so an empty value
    of the later file still clears the earlier ones), as command-line configuration,
    which git honours for ``safe.directory`` and which no file in the checkout can set.
    A checkout the user never trusted stays refused.
    The global ``core.excludesFile`` is not forwarded, so ``status`` on a read verb
    does not apply the user's global ignore patterns; the repository's own are applied.
    A network verb (fetch, pull, push) keeps the global configuration, because a
    credential helper lives there, but ``core.fsmonitor``, ``core.pager`` and
    ``diff.external`` are forced off for it too. Any other verb keeps the global
    configuration (a commit needs its identity) with the same forced keys and its
    repository hooks. A repository-local external diff or textconv is answered by
    ``--no-ext-diff --no-textconv`` on diff, log, show and blame (see
    ``_git_hardened``); the allowlist refuses the flags that would turn them back on.
    A known limit remains: a filter driver or a signature program that the
    repository's own ``.git/config`` defines still runs on a read of the work tree,
    so that file is trusted as much as the repository's hooks are.
    """
    kept = {
        name: value
        for name, value in env.items()
        if name not in GIT_REDIRECTS
        and not name.startswith(("GIT_CONFIG", "GIT_TRACE"))
    }
    verb = _git_verb(argv)
    pairs = list(GIT_SAFE_KEYS)
    extra: dict[str, str] = {}
    if verb is None or verb in GIT_READ_VERBS:
        pairs.append(("core.hooksPath", "/dev/null"))
        pairs.extend(("safe.directory", v) for v in _git_trusted_directories(env))
        extra = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    config: dict[str, str] = {"GIT_CONFIG_COUNT": str(len(pairs))}
    for index, (key, value) in enumerate(pairs):
        config[f"GIT_CONFIG_KEY_{index}"] = key
        config[f"GIT_CONFIG_VALUE_{index}"] = value
    return {**kept, **extra, **config}


def _git_hardened(argv: list[str]) -> list[str]:
    """Add ``--no-ext-diff --no-textconv`` to diff, log, show and blame."""
    at = _git_position(argv)
    if at is None or argv[at] not in GIT_DIFF_VERBS:
        return argv
    return [*argv[: at + 1], "--no-ext-diff", "--no-textconv", *argv[at + 1 :]]


class Route:
    """The one place where a process starts: decide, run, record the evidence."""

    def __init__(self, root: Path, profile: dict, timeout: int) -> None:
        self.root = root
        self.profile = profile
        self.timeout = devops.integer(timeout, 1, 3600)

    def run(
        self,
        kind: str,
        argv: list[str],
        context: str | None = None,
        env: dict[str, str] | None = None,
        keep_output: bool = True,
    ) -> tuple[Outcome, dict]:
        bound = _bind_context(argv, context)
        decision = allowlist.decide(bound, context, self.profile, root=self.root)
        if not decision.allowed:
            raise Refused(decision.reason)
        argv_run = _git_hardened(bound) if bound[0] == "git" else bound
        intention = {
            "kind": kind,
            "argv": argv_run,
            "context": context,
            "created_at": time.time_ns(),
            "nonce": secrets.token_hex(4),
        }
        digest = devops.canonical_hash(intention)
        child = env or _plain_environment(self.profile)
        if bound[0] == "git":
            child = _git_environment(child, bound)
        outcome = _launch(argv_run, self.root, child, self.timeout)
        record = {
            "intention": intention,
            "intention_sha256": digest,
            "status": outcome.status,
            "executed": outcome.status != "NOT_STARTED",
            "exit_code": outcome.exit_code,
            "duration_seconds": outcome.seconds,
            "stdout": _text(outcome.stdout) if keep_output else "(not recorded)",
            "stderr": _text(outcome.stderr),
        }
        name = f"{devops.ARTIFACT_ROOT}/{kind}-{digest[:16]}.json"
        devops.write_plan(self.root, name, record)
        return outcome, record


def _exit_of(outcome: Outcome) -> int:
    if outcome.status == "COMPLETED":
        return 0
    return 2 if outcome.status == "NOT_STARTED" else 1


def _emit(record: dict) -> None:
    print(json.dumps(record, indent=2, sort_keys=True))


# --- Makefile credential lint ---------------------------------------------------


def lint_credentials(root: Path) -> list[tuple[str, str]]:
    """Return ``(rule, detail)`` for every credential finding of the Makefile.

    This runs ``contract_check.lint_makefile(path, credentials=True)``, the one
    credential lint of the plugin, over every Makefile name make reads, and keeps
    only its credential findings (FR-25, Safety Model items 8 and 9). A Makefile
    that cannot be read, or whose files cannot be scanned, is a finding too.
    """
    found: list[tuple[str, str]] = []
    for name in MAKEFILES:
        path = root / name
        if not path.is_file():
            continue
        try:
            findings = contract_check.lint_makefile(path, credentials=True)
        except (OSError, UnicodeDecodeError) as error:
            found.append(("not scanned", f"{name} cannot be read ({error})"))
            continue
        found.extend(f for f in findings if f[0] not in contract_check.STACK_RULES)
    return found


def _lint_lines(root: Path, label: str = "") -> list[str]:
    return [f"{rule}: {label}{detail}" for rule, detail in lint_credentials(root)]


# --- isolated environment of ``exec`` -------------------------------------------


def _fresh_directory(root: Path, name: str) -> Path:
    path = devops.contained(root, f"{ISOLATED}/{name}", must_exist=False)
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def _isolated_environment(root: Path, profile: dict) -> dict[str, str]:
    hidden = {*SCRUBBED_NAMES, *_mcp_credential_names(profile)}
    kept = {
        name: value
        for name, value in os.environ.items()
        if name not in hidden and not name.startswith(SCRUBBED_PREFIXES)
    }
    home = _fresh_directory(root, "home")
    pulumi_home = _fresh_directory(root, "pulumi-home")
    pulumi_empty = _fresh_directory(root, "pulumi-empty")
    kept.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home),
            "KUBECONFIG": str(root / KUBECONFIG_LOCAL),
            "PULUMI_HOME": str(pulumi_home),
            "PULUMI_BACKEND_URL": f"file://{pulumi_empty}",
            "CI": "true",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return kept


def _local_context(name: Any, profile: dict) -> bool:
    return (
        isinstance(name, str)
        and name.startswith("k3d-")
        and allowlist.classify(name, profile) == "local"
    )


def _kubeconfig_contexts(document: Any) -> list[Any]:
    if not isinstance(document, dict):
        raise devops.Invalid("The k3d kubeconfig is not a mapping.")
    entries = document.get("contexts") or []
    names = [e.get("name") if isinstance(e, dict) else None for e in entries]
    return [
        *names,
        *([document["current-context"]] if "current-context" in document else []),
    ]


def _write_kubeconfig(route: Route, env: dict[str, str]) -> None:
    """Write the isolated kubeconfig from k3d; refuse a non-local context."""
    outcome, _ = route.run(
        "k3d-kubeconfig",
        ["k3d", "kubeconfig", "get", "--all"],
        env=env,
        keep_output=False,
    )
    text = outcome.stdout.decode("utf-8", "replace") if outcome.exit_code == 0 else ""
    text = text if text.strip() else EMPTY_KUBECONFIG
    try:
        document = miniyaml.loads(text)
    except ValueError as error:
        raise devops.Invalid("The k3d kubeconfig cannot be read.") from error
    for name in _kubeconfig_contexts(document):
        if not _local_context(name, route.profile):
            raise devops.Invalid(
                f"The isolated kubeconfig would hold the context {name}."
            )
    path = route.root / KUBECONFIG_LOCAL
    descriptor = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)


# --- the routes -------------------------------------------------------------------


def _run_tool(args: argparse.Namespace) -> int:
    root = devops.repository(args.repo)
    profile = validate_profile.load_profile(args.profile, root)
    route = Route(root, profile, args.timeout)
    try:
        outcome, record = route.run("tool", args.vector, args.context)
    except Refused as error:
        _emit({"status": "REFUSED", "executed": False, "reason": str(error)})
        print(f"refused: {error}", file=sys.stderr)
        return 2
    _emit(record)
    return _exit_of(outcome)


def _run_exec(args: argparse.Namespace) -> int:
    root = devops.repository(args.repo)
    profile = validate_profile.load_profile(args.profile, root)
    known = (*validate_profile.MAKE_KEYS, *validate_profile.EXTRA_MAKE_KEYS)
    if args.make_key not in known:
        raise devops.Invalid(f"Unknown make key {args.make_key}.")
    target = (profile.get("make") or {}).get(args.make_key)
    if target is None:
        _emit(
            {
                "status": "CAPABILITY_ABSENT",
                "executed": False,
                "make_key": args.make_key,
            }
        )
        return 0
    findings = _lint_lines(root)
    if findings:
        for line in findings:
            print(f"LINT: {line}", file=sys.stderr)
        return 2
    route = Route(root, profile, args.timeout)
    env = _isolated_environment(root, profile)
    try:
        _write_kubeconfig(route, env)
        outcome, record = route.run("exec", ["make", target], env=env)
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    _emit(record)
    return _exit_of(outcome)


def _context_findings(route: Route, context: str) -> list[str]:
    try:
        outcome, _ = route.run(
            "preflight", ["kubectl", "auth", "can-i", "--list"], context
        )
    except Refused as error:
        return [f"context {context}: {error}"]
    if outcome.status != "COMPLETED":
        return [
            f"context {context}: kubectl auth can-i --list {outcome.status.lower()}"
        ]
    return [
        f"context {context}: {reason}" for reason in _write_findings(outcome.stdout)
    ]


def _write_findings(raw: bytes) -> list[str]:
    reasons = []
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line.strip() or line.startswith("Resources"):
            continue
        row = _CAN_I_ROW.fullmatch(line)
        if row is None:
            reasons.append("unreadable permission line, treated as a write")
            continue
        if row["resource"].split(".")[0] in SELF_REVIEW:
            continue
        bad = set(row["verbs"].split()) - READ_VERBS
        if bad:
            where = row["resource"] or "non-resource URLs"
            reasons.append(f"can {', '.join(sorted(bad))} on {where}")
    return reasons


def _gh_json(route: Route, path: str) -> Any:
    """GET a GitHub path through the route; ``ValueError`` on any failure."""
    outcome, _ = route.run("preflight", ["gh", "api", path])
    if outcome.status != "COMPLETED":
        raise ValueError(f"gh api {path} {outcome.status.lower()}")
    return json.loads(outcome.stdout.decode("utf-8", "replace"))


def _targets_default(ruleset: dict) -> bool:
    ref_name = ruleset["conditions"]["ref_name"]
    defaults = {f"refs/heads/{name}" for name in allowlist.DEFAULT_BRANCHES}
    named = {"~DEFAULT_BRANCH", *defaults}
    if named.intersection(ref_name.get("exclude") or []):
        return False
    return any(
        ref in ("~DEFAULT_BRANCH", "~ALL") or ref in defaults
        for ref in ref_name["include"]
    )


def _unreadable_bypass(ruleset: dict) -> list[str]:
    """Findings when the bypass list is hidden or the caller could bypass."""
    name = ruleset.get("name", ruleset.get("id"))
    findings = []
    if not isinstance(ruleset.get("bypass_actors"), list):
        findings.append(f"ruleset {name}: bypass actors cannot be read")
    if ruleset.get("current_user_can_bypass", "never") != "never":
        findings.append(f"ruleset {name}: the agent identity can bypass it")
    return findings


def _actor_findings(route: Route, actors: list[dict], app: str | None) -> list[str]:
    app_id = None
    if app and any(a["actor_type"] == "Integration" for a in actors):
        app_id = _gh_json(route, f"apps/{app}")["id"]
    return [
        f"bypass actor {a['actor_type']} {a['actor_id']} is not the org app"
        for a in actors
        if not (a["actor_type"] == "Integration" and a["actor_id"] == app_id)
    ]


def _bypass_findings(route: Route, rulesets: list[dict], app: str | None) -> list[str]:
    hidden = [reason for r in rulesets for reason in _unreadable_bypass(r)]
    actors = [a for r in rulesets for a in r.get("bypass_actors") or []]
    return hidden + _actor_findings(route, actors, app)


def _status_findings(rules: list[dict]) -> list[str]:
    required = {
        check["context"]
        for rule in rules
        if rule["type"] == "required_status_checks"
        for check in rule["parameters"]["required_status_checks"]
    }
    return [
        f"the default-branch ruleset does not require the status {status}"
        for status in REQUIRED_STATUSES
        if status not in required
    ]


def _rule_findings(route: Route, rulesets: list[dict], app: str | None) -> list[str]:
    if not rulesets:
        return ["no active default-branch ruleset"]
    rules = [rule for r in rulesets for rule in r.get("rules") or []]
    findings = []
    if not any(rule["type"] == "pull_request" for rule in rules):
        findings.append("the default-branch ruleset does not require a pull request")
    return findings + _status_findings(rules) + _bypass_findings(route, rulesets, app)


def _repository_findings(route: Route, repo: str, app: str | None) -> list[str]:
    try:
        listed = _gh_json(route, f"repos/{repo}/rulesets?per_page={RULESET_PAGE}")
        if len(listed) >= RULESET_PAGE:
            return [
                f"{repo}: more than {RULESET_PAGE - 1} rulesets, not all can be read"
            ]
        details = [
            _gh_json(route, f"repos/{repo}/rulesets/{entry['id']}")
            for entry in listed
            if entry["enforcement"] == "active" and entry["target"] == "branch"
        ]
        active = [ruleset for ruleset in details if _targets_default(ruleset)]
        return [f"{repo}: {reason}" for reason in _rule_findings(route, active, app)]
    except (Refused, ValueError, KeyError, TypeError, AttributeError) as error:
        return [f"{repo}: the rulesets cannot be read ({type(error).__name__})"]


def _governed(profile: dict) -> list[str]:
    repos = [profile["project"]["repo"]]
    if profile.get("platform_repo") and profile["platform_repo"] not in repos:
        repos.append(profile["platform_repo"])
    return repos


def _run_preflight(args: argparse.Namespace) -> int:
    root = devops.repository(args.repo)
    profile = validate_profile.load_profile(args.profile, root)
    route = Route(root, profile, args.timeout)
    findings: list[str] = []
    for kind in allowlist.SHARED:
        for context in _names(profile, kind):
            findings.extend(_context_findings(route, context))
    for repo in _governed(profile):
        findings.extend(_repository_findings(route, repo, profile.get("org_app")))
    findings.extend(f"makefile {line}" for line in _lint_lines(root))
    for checkout in args.checkout:
        findings.extend(
            f"makefile {line}"
            for line in _lint_lines(devops.repository(checkout), f"{checkout}/")
        )
    print("PREFLIGHT: failed" if findings else "PREFLIGHT: ok")
    for finding in findings:
        print(f"- {finding}")
    return 1 if findings else 0


# --- MCP hook ---------------------------------------------------------------------


def _mcp_profile(args: argparse.Namespace, project: Path) -> mcp_guard.ProfileMcp:
    path = (
        Path(args.profile) if args.profile else project / validate_profile.PROFILE_PATH
    )
    if not path.exists():
        return mcp_guard.ProfileMcp([], {})
    return mcp_guard.load_profile_mcp(path)


def _run_mcp_check(args: argparse.Namespace) -> int:
    """Decide one PreToolUse payload; every failure is exit code 2 (ADR-60)."""
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or args.repo)
    log = args.log or str(project / mcp_guard.LOG_PATH)
    run_id = args.run_id or os.environ.get("DO_SDLC_RUN_ID")
    try:
        text = sys.stdin.read()
        contract = mcp_guard.load_contract(args.contract)
        profile = _mcp_profile(args, project)
        code, out, err = mcp_guard.run_hook(text, contract, profile, log, run_id)
    except (mcp_guard.GuardError, OSError, ValueError) as error:
        print(redaction.redact(f"mcp-guard: {error}"), file=sys.stderr)
        return 2
    sys.stdout.write(out)
    sys.stderr.write(redaction.redact(err))
    return code


# --- command line -----------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Kubernetes flow entry script.")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate-profile", help="propose a v2 profile")
    generate.add_argument("--repo", required=True, help="repository root")
    generate.add_argument("--slug", help="owner/name of the repository")
    generate.add_argument("--report", action="store_true", help="print the discovery")
    generate.add_argument("--write", action="store_true", help="write the profile")
    generate.add_argument("--force", action="store_true", help="replace a profile")
    guarded = argparse.ArgumentParser(add_help=False)
    guarded.add_argument("--repo", default=".", help="repository root")
    guarded.add_argument("--profile", help="profile file (default the repo profile)")
    guarded.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    guarded.add_argument(
        "--allow-network",
        action="store_true",
        help="allow the routes that reach the network (NFR-13)",
    )
    tool = commands.add_parser("tool", parents=[guarded], help="run one vector")
    tool.add_argument("--context", help="context the vector runs against")
    run = commands.add_parser("exec", parents=[guarded], help="run one make key")
    run.add_argument("--make-key", required=True, help="a key of the profile make map")
    check = commands.add_parser("preflight", parents=[guarded], help="prove read-only")
    check.add_argument("--checkout", action="append", default=[], help="extra checkout")
    hook = commands.add_parser("mcp-check", help="decide one PreToolUse payload")
    hook.add_argument("--repo", default=".", help="project root")
    hook.add_argument("--profile", help="profile file (default the project profile)")
    hook.add_argument("--contract", default=str(mcp_guard.CONTRACT_PATH))
    hook.add_argument("--log", help="call log (default target/do-sdlc/mcp-calls.jsonl)")
    hook.add_argument("--run-id")
    return parser


_ROUTES = {
    "tool": _run_tool,
    "exec": _run_exec,
    "preflight": _run_preflight,
    "mcp-check": _run_mcp_check,
}


def _network_refusal(parsed: argparse.Namespace) -> str | None:
    """Name the route that reaches the network without ``--allow-network`` (NFR-13)."""
    if parsed.command not in ("tool", "exec", "preflight") or parsed.allow_network:
        return None
    if parsed.command == "exec" and parsed.make_key not in NETWORK_MAKE_KEYS:
        return None
    return f"{parsed.command} reaches the network and needs --allow-network"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    vector = None
    if "--" in args:
        split = args.index("--")
        args, vector = args[:split], args[split + 1 :]
    parser = _parser()
    parsed = parser.parse_args(args)
    if (parsed.command == "tool") != bool(vector):
        parser.error("tool needs a vector after -- and no other command takes one")
    parsed.vector = vector
    refusal = _network_refusal(parsed)
    if refusal:
        print(f"error: {refusal}", file=sys.stderr)
        return 2
    try:
        if parsed.command == "generate-profile":
            return _run(parsed)
        return _ROUTES[parsed.command](parsed)
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}", file=sys.stderr)
        return 1
    except (discovery.DiscoveryError, devops.Invalid) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"error: {error.strerror}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
