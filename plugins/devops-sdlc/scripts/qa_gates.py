#!/usr/bin/env python3
"""QA gate runner: the static gates G1 to G8 of the Kubernetes flow (Story 3.1).

``static [--scope service|deploy]`` runs the static gates in the fixed order G1 to
G8 and records one ledger row per gate (FR-19). Every tool runs through the profile
``make.*`` mapping by way of ``devops_k8s.py exec`` (an argument vector, no shell);
the plugin lints of G7 and G8 (``hosting_scope.py``, ``contract_check.py``,
``flag_files.py``) run in this process through their ``main`` functions. This module
starts no process of its own and opens no socket: the cluster adapter is
``devops_k8s``, the GitHub adapter is ``gh_comments`` and ``hosting_scope.fetch``.

A gate is ``passed``, ``failed`` or ``not run`` with a reason of the closed set
``REASONS`` (NFR-18). A ``null`` mapping is ``not run (capability absent)``, a tool
that cannot start ``not run (tool missing)``, a step over its budget ``not run
(timeout)``; none of them is ever ``passed``. A failing gate does not stop the later
static gates, so every finding is reported together. A row with a reason outside the
closed set raises ``LedgerError`` before anything is written.

G7 runs the ``conftest`` target and, only when the change touches
``scale.hosting_globs``, the Pulumi part: ``make.pulumi_validate``, the download of
the preview artifact (``hosting_scope.fetch``) and ``hosting_scope.py check`` on it.
Outside the hosting layer the sub-row ``G7-pulumi`` reads ``not run (no hosting
layer)`` and G7 is decided by conftest alone. Inside it a ``null`` key or a missing
artifact makes G7 ``not run`` and the run ``ESCALATED``. Without a change list
(``--paths`` or ``--base`` and ``--head``) the hosting layer is assumed touched. A run
that reaches the hosting part needs the head commit id (``--sha``, or ``--head`` when
it is a full commit id); without one it is a usage error, so that a missing artifact is
always reported as ``preview artifact missing``.

G7 has a second sub-row, ``G7-host`` (Story 8.15, FR-62): when the change touches a
glob of a catalog component whose proof list names ``G7-host`` (C-02, C-05, C-06, C-08;
``--catalog`` overrides the shipped catalog) it runs ``make.host_static``, which renders
the host templates to ``target/do-sdlc/host/`` (``k3s-config.yaml`` and ``*.nft``) and
runs ``cloud-init schema``, the script linter and ``nft -c -f``, then ``host_check.py
flags`` and ``host_check.py nft`` on the rendered files. Outside the globs the sub-row
reads ``not run (no hosting layer)`` and G7 is decided by conftest alone; inside them a
``null`` mapping is ``not run (capability absent)``, a missing tool ``not run (tool
missing)`` and the run ends ``ESCALATED``. Without a change list the host layer counts
as touched only when ``make.host_static`` is mapped or a repository file matches a host
glob. The ``cost`` row runs ``capacity`` only when the caller passes ``--sizes``; the
caller (the static run of the commands story) passes it whenever a sizing path is
touched.

The report requires the ``cost`` row when a ledger of the scope ``service`` is in it.

G2 reads ``quality.crd_families`` and hands the pinned ``schema_dir`` list to
``make.kubeconform`` in the variable ``QA_SCHEMA_DIRS`` (comma separated); a missing
directory makes G2 ``not run (unsupported input)`` without starting the tool (FR-61).

The ``cost`` row runs after G8 (Story 8.15, NFR-30, FR-46): with ``--sizes FILE`` it
runs ``cost_check.py money`` and ``capacity`` and a plan above the cap or a capacity
limit fails the row; without a sizing file it runs ``money`` alone on the planned
worst case whenever the profile has a ``cost`` block (the cap check needs the profile
only), and reads ``not run (not applicable)`` when it has none, which does not end
the run. It is not part of ``--scope deploy``.

G8 runs ``contract_check.py lint-manifests`` over the render set of each
environment and with ``--compare``, ``lint-makefile``, ``flag_files.py check`` over
the flag files of the profile and, with ``--base-flags DIR`` (the flag files of the
pull request base), ``flag_files.py ladder`` for each flag whose definition differs.
The ladder step is not run without ``--base-flags`` and the report says so in
``degrade_notes``; a flag file missing from the base directory is a new file, so all
its flags are laddered against an empty base file that the run writes under
``target/do-sdlc/qa``. A mapped ``make.contract_lint`` runs as well.

``--scope deploy`` runs only G1, G2, G3, G4 and G8, adds ``contract_check.py
lint-deploy-diff`` (``--author``, ``--diff`` and ``--body`` are required; the opener
is ``app`` when the author is the profile ``org_app`` and ``agent`` otherwise) and,
with ``--post-status --allow-network --sha SHA``, posts the commit status
``devops-sdlc/static-gates`` on the head. R1 to R4 are not run for it.

The static run has one overall budget (``--budget``, 900 s by default, the 15
minutes of NFR-7): each step gets the smaller of ``--timeout`` and what is left, and a
step reached after the budget is spent is ``not run (timeout)`` without being started.

The ledger is written to ``target/do-sdlc/qa/static-<scope>.json`` and the report is
printed as JSON. Exit codes: 0 every gate passed, 1 a gate failed or did not run
(the report separates ``FAILED`` from ``ESCALATED``), 2 usage, unreadable input or
posting refused.

``runtime [--run ID] --allow-network`` runs R1, R2, RS, R3 and R4 in an ephemeral k3d
cluster of the local context (Story 3.4, FR-20, FR-40, NFR-19). Every call is
``devops_k8s.py exec --make-key KEY`` in a child process that gets the run variables
``QA_RUN`` (the run id), ``QA_LABEL`` (``vilna.io/qa-run=<run>``), ``QA_CLUSTER`` (the
cluster of the call: ``qa-<run>-a`` for R1, R2, RS and the boundary, ``qa-<run>-stack``
for R3) and, on the two ``make.k3d_down`` calls, ``QA_DOWN`` (``cluster`` deletes
``qa-<run>-a``, ``sweep`` deletes everything that carries the label). The order is R1
(``k3d_up``, ``deploy_local``), R2 (``rollout_dryrun``), RS (``shadow_e2e``), the
boundary (``k3d_down`` with ``QA_DOWN=cluster``, which runs also when RS is ``not
applicable``, that is when no changed path is under ``scale.service_roots``, and when an
earlier gate failed), R3 (``stack_test``, which owns and deletes its own cluster) and R4
(``k3d_down`` with ``QA_DOWN=sweep`` followed by a listing of the clusters, containers,
networks and volumes of the run, which must be empty). When the boundary call fails, R3
is not started (``not run (upstream gate failed)``) so that only one run cluster exists
at a time (NFR-19), and R4 sweeps the run. R4 runs on every path: a failed or crashed
gate, SIGTERM or SIGINT (the signal stops the running call, ends the gate in progress as
``failed`` and later gates as ``not run (upstream gate failed)``, and a second signal
during the cleanup is ignored).

The make targets of the service repository (``k3d-up``, ``k3d-down``, ``stack-test``
and the others) read these variables, documented in ``docs/platform-contract.md``.
A failed static gate is not read here: the caller records R1 to R3 and RS as ``not run
(upstream gate failed)`` and does not start this command.

A host without a container engine records every runtime row ``not run (no container
engine)`` and exits 1. Stage budgets are R1 20, R2 15, RS 15, R3 30 and R4 5 minutes
(NFR-7): each call runs as a child process whose output goes to a log named
``<run>-<gate>-<key>-<UTC stamp>.log`` under ``target/do-sdlc/logs/`` (a rerun never
overwrites an earlier log) and is polled every 30 seconds at most, first after half a
second; a call over its
budget is ended and the row is ``not run (timeout)``. The ledger is
``target/do-sdlc/qa/runtime.json``. Exit codes: 0 every gate passed (RS ``not
applicable`` is accepted), 1 a gate failed or did not run, 2 usage or unreadable input.
``runtime`` and ``conditional`` create clusters and pull images, so both refuse with
exit 2 and start nothing unless ``--allow-network`` is given (NFR-13), as the ``static
--post-status`` paragraph above does.
The runtime proof scripts (``addon_proof.py``, ``datatier_proof.py``,
``pipeline_proof.py``) add exit 3 for a row that did not run (status ESCALATED); a
caller that reads their exit code handles 0, 1, 2 and 3.

The make targets ``rollout_dryrun`` (R2), ``shadow_e2e`` (RS) and ``stack_test`` (R3)
print a last line of JSON (Story 3.6, FR-20, NFR-18): a call that exits 0 is
``passed`` only when the last non-empty line of its output is a JSON object with
``status`` ``ok`` (and, for R2, ``cases`` equal to ``EXPECTED_CASES``); any other last
line makes the gate ``failed``. The recorded output is cut at 200000 bytes by
``devops_k8s.py exec``, so a target that prints more loses its last line and fails.

``conditional --allow-network --selection FILE [--static-ledger FILE] [--base-versions F
--head-versions F | --diff A..B] [--mode suc|image] [--records DIR --cluster C --now T
--phase P]`` runs the conditional rows (Story 8.20, FR-66, FR-67, NFR-27, NFR-28). FILE
is the output of ``component_catalog.py select``. The rows required are exactly those
that a selected component lists in ``proof`` and that ``quality.conditional_gates``
names, in the order G7-host, R5, R5-cluster, R6, R7, DE. G7-host is read from the static
ledger (a missing row is ``not run (upstream gate failed)``); R5 and R5-cluster run
``addon_proof.py``, R6 ``datatier_proof.py``, R7 ``pipeline_proof.py`` and DE
``drill_evidence.py check``, each in this process through the ``proof`` adapter and one
after the other, so that one cluster exists at a time (NFR-19). A DE row without a drill
record is ``not run (drill evidence missing)`` and its owner is the maintainer. The
seconds of the proofs are summed and compared with ``quality.max_qa_minutes`` (150 by
default): a row reached above the limit is ``not run (timeout)`` and is not started, and
a sum above the limit adds the row ``budget`` as ``not run (timeout)``. Every required
row is listed with its reason, none is dropped. A required row that did not run (any
reason but the ``not applicable`` that a proof reports itself, and the ``G7-host`` row
``not run (no hosting layer)``) ends the run ``ESCALATED``, a ``failed`` row ``FAILED``.
The report judges the folded conditional rows by the same rule. The ledger is
``target/do-sdlc/qa/conditional.json``; the exit code is 0 PASS, 1 FAILED, 3 ESCALATED,
2 usage or unreadable input.

``report [--ledger FILE ...] [--selection FILE] [--epics FILE | --append FILE]`` folds
the ledgers (default ``static-service.json`` and, when they exist, ``runtime.json`` and
``conditional.json`` under ``target/do-sdlc/qa``; a gate without a row, and with
``--selection`` a conditional gate that the selection requires, is recorded ``not run
(upstream gate failed)``) into the verdict (Story 3.6, FR-19, FR-20, FR-39). The
verdict is ``PASS`` only when every gate is ``passed``, with accepted ``not run`` rows
(a conditional row that a proof reports as ``not applicable``, as in the conditional
run) and two more:
RS ``not applicable`` (re-checked against the change list when ``--paths`` or ``--base``
and ``--head`` are given: it holds only at S1 = 0) and R3 under a valid bootstrap
waiver, which is a ``capability absent`` R3 while the profile ``bootstrap`` entry and
the platform contract allow it; the row is then printed ``not run (not applicable:
bootstrap, stack not yet available)`` and a ``bootstrap-mode:`` note is added. Every
other gate stays required, also under the waiver. Any other ``not run`` row ends the run
``ESCALATED``, a ``failed`` row ``FAILED``. The report prints the verdict, the evidence
table (one row per gate), the notes and, for a ``FAIL``, the block ``### Story <E>.<k>:
Fix QA findings <n>`` with one Given/When/Then line per open gate, then a last line of
JSON. ``--epics`` or ``--append`` name the epics file that gives the next numbers
(without one the block keeps the placeholders). ``--append`` is the only writer of the
fix story: it appends the block once at the end of the file, a second run with the same
lines prints ``already present`` and appends nothing, a ``PASS`` appends nothing, and a
missing, unreadable or unwritable file exits 2 with the file untouched. Exit codes: 0
``PASS`` (or any run with ``--append`` that did not fail on its file), 1 not ``PASS``
without ``--append``, 2 usage or unreadable input.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import contract_check  # noqa: E402
import cost_check  # noqa: E402
import devops  # noqa: E402
import devops_k8s  # noqa: E402
import drill_evidence  # noqa: E402
import flag_files  # noqa: E402
import gh_comments as gh  # noqa: E402
import host_check  # noqa: E402
import hosting_scope  # noqa: E402
import miniyaml  # noqa: E402
import redaction  # noqa: E402
import result_record  # noqa: E402
import scale_select  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["LedgerError", "main", "make_row"]

PASSED, FAILED, NOT_RUN = result_record.OUTCOMES
REASONS = (
    "capability absent",
    "tool missing",
    "no container engine",
    "not applicable",
    "upstream gate failed",
    "timeout",
    "unsupported input",
    "no hosting layer",
    "preview artifact missing",
    "drill evidence missing",
)
STATIC_GATES = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")
DEPLOY_GATES = ("G1", "G2", "G3", "G4", "G8")
RUNTIME_GATES = ("R1", "R2", "R3", "R4")
SCOPES = ("service", "deploy")
ENVIRONMENTS = ("local", "test", "prod")
FLAG_ENVIRONMENTS = flag_files.ENVIRONMENTS
MAKE_STEPS = {
    "G1": ("helm_lint", "helm_template"),
    "G2": ("kubeconform",),
    "G3": ("kube_linter",),
    "G4": ("policy_test",),
    "G5": ("trivy_config", "trivy_image", "trivy_fs"),
    "G6": ("promtool",),
}
PULUMI_ROW = "G7-pulumi"
HOST_ROW = "G7-host"
COST_ROW = "cost"
SUB_ROWS = (PULUMI_ROW, HOST_ROW)
STATIC_ROWS = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", *SUB_ROWS, "G8", COST_ROW)
NO_LAYER = "no hosting layer"
HOST_DIR = "target/do-sdlc/host"
REPO_SKIP_DIRS = frozenset({".git", "target", "node_modules"})
HOST_FLAGS = "k3s-config.yaml"
HOST_NFT = "*.nft"
SCHEMA_ENV = "QA_SCHEMA_DIRS"
STATUS_CONTEXT = "devops-sdlc/static-gates"
RENDER_DIR = "target/do-sdlc/render"
PREVIEW_DIR = "target/do-sdlc/pulumi-preview"
LEDGER_DIR = "target/do-sdlc/qa"
DEFAULT_BODY = "target/do-sdlc/pr-body.md"
DEFAULT_TIMEOUT = 900
MAX_TIMEOUT = 3600
DEFAULT_BUDGET = 900
EMPTY_FLAGS = f"{LEDGER_DIR}/empty-flags.yaml"
DETAIL_LIMIT = 300
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_SHA = re.compile(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})")
_NOT_FOUND = re.compile(
    r"^make(?:\[\d+\])?: \*\*\* .*Error 127\s*$"
    r"|^\S*sh: (?:line )?(?:\d+: )?\S+: (?:command )?not found\s*$",
    re.MULTILINE,
)
_TOOL_NOT_FOUND = 127


class LedgerError(ValueError):
    """A ledger row that the closed vocabulary does not allow (NFR-18)."""


class ExecResult(NamedTuple):
    """What one lint or ``devops_k8s.py exec`` call left behind."""

    code: int
    stdout: str
    stderr: str


class Step(NamedTuple):
    """The outcome of one tool call inside a gate."""

    gate: str
    label: str
    outcome: str
    reason: str
    detail: str


Exec = Callable[[str], ExecResult]
ExecFactory = Callable[[Path, Path, int], Exec]
Plugin = Callable[[str, list[str]], ExecResult]
Fetch = Callable[[str, str, str, Path], list[str]]


POLL_SECONDS = 30
POLL_START_SECONDS = 0.5
GRACE_SECONDS = 60
LOG_DIR = "target/do-sdlc/logs"
RUN_LABEL = "vilna.io/qa-run"
RUNTIME_ORDER = ("R1", "R2", "RS", "R3", "R4")
LAST_LINE_KEYS = ("rollout_dryrun", "shadow_e2e", "stack_test")
EXPECTED_CASES = {"good": "Successful", "bad": "Failed", "nodata": "Inconclusive"}
RUNTIME_BUDGETS = {"R1": 1200, "R2": 900, "RS": 900, "R3": 1800, "R4": 300}
BOUNDARY_BUDGET = 300
RUNTIME_KEYS = {
    "R1": ("k3d_up", "deploy_local"),
    "R2": ("rollout_dryrun",),
    "RS": ("shadow_e2e",),
    "R3": ("stack_test",),
}
_RUN_ID = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,21}[a-z0-9])?")
_ENGINE_TIMEOUT = 30
_LIST_TIMEOUT = 60


class Terminated(BaseException):
    """A termination signal reached the runtime run (not caught by ``Exception``)."""


Launch = Callable[[list[str], dict[str, str], Path, int], ExecResult]
Engine = Callable[[], bool]
Leftovers = Callable[[str], list[str]]
Clock = Callable[[], float]
Sleep = Callable[[float], None]


STOP_GRACE_SECONDS = 10


def _stop_call(process: subprocess.Popen, grace: float = STOP_GRACE_SECONDS) -> None:
    """End a call: SIGTERM so ``exec`` ends its make tree, then SIGKILL of the group.

    ``exec`` starts make in a session of its own, so killing only the group of
    ``exec`` would leave make and its recipes running as orphans.
    """
    try:
        os.kill(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        pass
    devops.terminate_process_tree(process)
    process.wait()


def launch_call(
    argv: list[str],
    env: dict[str, str],
    log: Path,
    timeout: int,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
) -> ExecResult:
    """Run one call in the background, log it and poll it every 30 seconds at most.

    The first poll comes after half a second and the interval doubles up to 30
    seconds, so a call that ends at once is not held back by a fixed wait.

    Standard output goes to ``log`` and standard error to ``log`` with the suffix
    ``.err``. A call over ``timeout`` seconds is ended with its process group and
    answers a ``TIMEOUT`` record; any exception, SIGTERM included, ends the
    process group before it propagates.
    """
    log.parent.mkdir(parents=True, exist_ok=True)
    errors = log.with_suffix(".err")
    with log.open("wb") as out, errors.open("wb") as err:
        # A fixed argument vector, no shell; the output goes to the log files.
        process = subprocess.Popen(  # nosec B603
            argv,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            start_new_session=True,
        )
        deadline = clock() + timeout
        interval = POLL_START_SECONDS
        try:
            while process.poll() is None:
                left = deadline - clock()
                if left <= 0:
                    _stop_call(process)
                    return ExecResult(1, json.dumps({"status": "TIMEOUT"}), "")
                sleep(min(interval, left))
                interval = min(interval * 2, POLL_SECONDS)
        except BaseException:
            _stop_call(process)
            raise
    text = log.read_text(encoding="utf-8", errors="replace")
    return ExecResult(
        process.returncode, text, errors.read_text(encoding="utf-8", errors="replace")
    )


def container_engine() -> bool:
    """True when a container engine answers (``docker info`` exits 0)."""
    docker = shutil.which("docker")
    if docker is None:
        return False
    try:
        done = subprocess.run(  # nosec B603
            [docker, "info"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=_ENGINE_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _listing(argv: list[str]) -> list[str]:
    done = subprocess.run(  # nosec B603
        argv,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=_LIST_TIMEOUT,
        check=True,
    )
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def _cluster_names(text: str, run: str) -> list[str]:
    clusters = json.loads(text or "[]")
    names = [
        str(entry.get("name", "")) for entry in clusters if isinstance(entry, dict)
    ]
    return [name for name in names if name.startswith(f"qa-{run}-")]


def list_leftovers(run: str) -> list[str]:
    """List the clusters, containers, networks and volumes labelled for ``run``."""
    docker = shutil.which("docker") or "docker"
    label = f"label={RUN_LABEL}={run}"
    found: list[str] = []
    for kind, argv in (
        ("container", [docker, "ps", "-a", "-q", "--filter", label]),
        ("network", [docker, "network", "ls", "-q", "--filter", label]),
        ("volume", [docker, "volume", "ls", "-q", "--filter", label]),
    ):
        found += [f"{kind} {line}" for line in _listing(argv)]
    k3d = shutil.which("k3d")
    if k3d is not None:
        text = "\n".join(_listing([k3d, "cluster", "list", "-o", "json"]))
        found += [f"cluster {name}" for name in _cluster_names(text, run)]
    return found


def run_proof(name: str, argv: list[str]) -> ExecResult:
    """Run the ``main`` of one runtime proof module in this process, output captured.

    The proof modules import this module, so they are loaded on the first call and
    not at import time (Story 8.20).
    """
    return _capture(proof_main(name), argv)


def proof_main(name: str) -> Callable[[list[str]], int]:
    """The ``main`` of a runtime proof module, imported by a literal statement.

    A computed module name is not used, so the hygiene test can read every import
    from the syntax tree.
    """
    if name == "addon_proof":
        import addon_proof as module
    elif name == "datatier_proof":
        import datatier_proof as module
    elif name == "pipeline_proof":
        import pipeline_proof as module
    elif name == "drill_evidence":
        import drill_evidence as module
    else:
        raise ValueError(f"unknown proof module: {name}")
    return module.main


class Adapters(NamedTuple):
    """The outside world of the runner; unit tests replace every field."""

    exec_factory: ExecFactory
    plugin: Plugin
    fetch: Fetch
    gh_runner: gh.Runner
    launch: Launch = launch_call
    engine: Engine = container_engine
    leftovers: Leftovers = list_leftovers
    clock: Clock = time.monotonic
    sleep: Sleep = time.sleep
    proof: Plugin = run_proof


def make_row(name: str, outcome: str, reason: str = "") -> dict[str, str]:
    """Return one ledger row; raise ``LedgerError`` outside the closed vocabulary."""
    if outcome not in result_record.OUTCOMES:
        raise LedgerError(f"outcome {outcome!r} is not one of {result_record.OUTCOMES}")
    if outcome == NOT_RUN and reason not in REASONS:
        raise LedgerError(f"reason {reason!r} is outside the closed set")
    if outcome != NOT_RUN and reason:
        raise LedgerError(f"a {outcome} row carries no reason, got {reason!r}")
    return {"name": name, "outcome": outcome, "reason": reason}


# --- the adapters -------------------------------------------------------------------


def _capture(call: Callable[[list[str]], int], argv: list[str]) -> ExecResult:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = call(argv)
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 2
    return ExecResult(code, out.getvalue(), err.getvalue())


def refuse_without_network(args: argparse.Namespace, what: str) -> int | None:
    """Exit code 2 and a message when a network-capable command lacks the flag.

    NFR-13: a command that creates clusters or pulls images and charts refuses to run
    without ``--allow-network``; ``None`` means the flag is present.
    """
    if getattr(args, "allow_network", False):
        return None
    print(
        f"error: {what} needs --allow-network (it reaches the network)", file=sys.stderr
    )
    return 2


def exec_factory(root: Path, profile: Path, timeout: int) -> Exec:
    """Return the runner of one make key through ``devops_k8s.py exec``."""

    def run(key: str) -> ExecResult:
        argv = [
            "exec",
            "--repo",
            str(root),
            "--profile",
            str(profile),
            "--timeout",
            str(timeout),
            "--make-key",
            key,
        ]
        return _capture(devops_k8s.main, argv)

    return run


def _plugins() -> dict[str, Callable[[list[str]], int]]:
    return {
        "contract_check": contract_check.main,
        "cost_check": cost_check.main,
        "flag_files": flag_files.main,
        "host_check": host_check.main,
        "hosting_scope": hosting_scope.main,
    }


def run_plugin(name: str, argv: list[str]) -> ExecResult:
    """Run the ``main`` of one plugin lint in this process, output captured."""
    return _capture(_plugins()[name], argv)


def fetch_preview(repo: str, sha: str, key: str, out: Path) -> list[str]:
    """Download the preview artifact through the hosting scope adapter."""
    return hosting_scope.fetch(repo, sha, key, out)


def default_adapters() -> Adapters:
    return Adapters(exec_factory, run_plugin, fetch_preview, gh.default_runner)


# --- classification -----------------------------------------------------------------


def _record(text: str) -> dict[str, Any] | None:
    try:
        record = json.loads(text)
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def _tail(*texts: str) -> str:
    """Keep the last ``DETAIL_LIMIT`` characters, cut at a word boundary."""
    joined = " ".join(" ".join(text.split()) for text in texts if text.strip())
    text = redaction.redact(joined)
    if len(text) <= DETAIL_LIMIT:
        return text
    kept = text[-DETAIL_LIMIT:]
    space = kept.find(" ")
    if text[-DETAIL_LIMIT - 1] != " " and space >= 0:
        kept = kept[space + 1 :]
    return kept


def _tool_missing(record: dict[str, Any]) -> bool:
    if record.get("exit_code") == _TOOL_NOT_FOUND:
        return True
    return bool(_NOT_FOUND.search(str(record.get("stderr", ""))))


def classify_exec(result: ExecResult) -> tuple[str, str, str]:
    """Map one ``devops_k8s.py exec`` result to ``(outcome, reason, detail)``."""
    record = _record(result.stdout)
    if record is None:
        return NOT_RUN, "unsupported input", _tail(result.stderr, result.stdout)
    status = record.get("status")
    detail = _tail(str(record.get("stderr", "")), result.stderr)
    if status == "CAPABILITY_ABSENT":
        return NOT_RUN, "capability absent", detail
    if status == "NOT_STARTED":
        return NOT_RUN, "tool missing", detail
    if status == "TIMEOUT":
        return NOT_RUN, "timeout", detail
    if status == "FAILED" and _tool_missing(record):
        return NOT_RUN, "tool missing", detail
    if status == "FAILED":
        return (
            FAILED,
            "",
            _tail(str(record.get("stderr", "")), str(record.get("stdout", ""))),
        )
    if status == "COMPLETED" and result.code == 0:
        return PASSED, "", ""
    return NOT_RUN, "unsupported input", detail


def _stdout_of(result: ExecResult) -> str:
    """Return the output of the make target recorded by ``devops_k8s.py exec``."""
    record = _record(result.stdout) or {}
    return str(record.get("stdout", ""))


def last_line_problem(key: str, text: str) -> str:
    """Return why the last line of a make target is not accepted, or ``""``.

    The last non-empty line must be a JSON object with ``status`` ``ok``; the
    ``rollout_dryrun`` target must also report the three expected ``cases`` (R2).
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return "the output has no last line"
    record = _record(lines[-1])
    if record is None:
        return "the last line of the output is not a JSON object"
    if record.get("status") != "ok":
        shown = _tail(str(record.get("status")))
        return f"the last line has status {shown!r}, not 'ok'"
    if key == "rollout_dryrun" and record.get("cases") != EXPECTED_CASES:
        return "the cases of the last line differ from the expected analysis phases"
    return ""


def classify_plugin(result: ExecResult) -> tuple[str, str, str]:
    """Map the exit code of a plugin lint: 0 passed, 1 failed, else not run."""
    detail = _tail(result.stdout, result.stderr)
    if result.code == 0:
        return PASSED, "", ""
    if result.code == 1:
        return FAILED, "", detail
    return NOT_RUN, "unsupported input", detail


def combine(parts: list[tuple[str, str]]) -> tuple[str, str]:
    """Fold step outcomes: a failure wins, then the first ``not run``."""
    if any(outcome == FAILED for outcome, _ in parts):
        return FAILED, ""
    for outcome, reason in parts:
        if outcome == NOT_RUN:
            return NOT_RUN, reason
    return PASSED, ""


# --- the run context ----------------------------------------------------------------


class Context:
    """Inputs and adapters of one static run."""

    def __init__(
        self,
        args: argparse.Namespace,
        root: Path,
        profile_path: Path,
        profile: dict[str, Any],
        adapters: Adapters,
        paths: list[str] | None,
    ) -> None:
        self.args = args
        self.root = root
        self.profile_path = profile_path
        self.profile = profile
        self.adapters = adapters
        self.deadline = time.monotonic() + args.budget
        self.paths = paths
        self.outcomes: dict[str, str] = {}
        self.notes: list[str] = []
        self._host_layer: bool | None = None

    @property
    def deploy(self) -> bool:
        return self.args.scope == "deploy"

    @property
    def hosting(self) -> bool:
        """True when the change touches ``scale.hosting_globs`` (fail closed)."""
        globs = list((self.profile.get("scale") or {}).get("hosting_globs") or [])
        if self.paths is None:
            return bool(globs)
        return any(scale_select._matches(path, globs) for path in self.paths)

    @property
    def host_layer(self) -> bool:
        """True when the change touches a host glob of the catalog (fail closed).

        Without a change list the layer counts as touched only when ``make.host_static``
        is mapped or the repository holds a file that matches a host glob, so a service
        repository reads ``not run (no hosting layer)``.
        """
        if self._host_layer is None:
            self._host_layer = self._host_layer_touched()
        return self._host_layer

    def _host_layer_touched(self) -> bool:
        patterns = _host_patterns(self.args.catalog)
        if self.paths is not None:
            return any(p.fullmatch(_normal(x)) for x in self.paths for p in patterns)
        if (self.profile.get("make") or {}).get("host_static"):
            return True
        return any(
            p.fullmatch(name) for name in _repo_files(self.root) for p in patterns
        )

    def _no_time(self, gate: str, label: str) -> Step:
        detail = f"the {self.args.budget} s static budget is spent"
        return Step(gate, label, NOT_RUN, "timeout", detail)

    def spent(self, gate: str, label: str) -> Step | None:
        """The ``not run (timeout)`` step when no time is left, else ``None``."""
        if math.ceil(self.deadline - time.monotonic()) >= 1:
            return None
        return self._no_time(gate, label)

    def make_step(self, gate: str, key: str) -> Step:
        left = math.ceil(self.deadline - time.monotonic())
        if left < 1:
            return self._no_time(gate, f"make.{key}")
        run = self.adapters.exec_factory(
            self.root, self.profile_path, min(self.args.timeout, left)
        )
        outcome, reason, detail = classify_exec(run(key))
        return Step(gate, f"make.{key}", outcome, reason, detail)

    def lint_step(self, gate: str, label: str, name: str, argv: list[str]) -> Step:
        refused = self.spent(gate, label)
        if refused is not None:
            return refused
        outcome, reason, detail = classify_plugin(self.adapters.plugin(name, argv))
        return Step(gate, label, outcome, reason, detail)


GateResult = tuple[list[dict[str, str]], list[Step]]


def _row_of(name: str, steps: list[Step]) -> dict[str, str]:
    outcome, reason = combine([(step.outcome, step.reason) for step in steps])
    return make_row(name, outcome, reason)


def _make_gate(name: str) -> Callable[[Context], GateResult]:
    def run(ctx: Context) -> GateResult:
        steps = [ctx.make_step(name, key) for key in MAKE_STEPS[name]]
        return [_row_of(name, steps)], steps

    return run


# --- G2 and the cost row -----------------------------------------------------------


def _schema_dirs(ctx: Context) -> list[str]:
    """The pinned ``schema_dir`` of each ``quality.crd_families`` entry, once each."""
    families = (ctx.profile.get("quality") or {}).get("crd_families") or []
    found: list[str] = []
    for family in families:
        name = str(family["schema_dir"])
        if name not in found:
            found.append(name)
    return found


@contextlib.contextmanager
def _schema_env(value: str) -> Iterator[None]:
    """Hand the schema directories to the child of ``make.kubeconform``."""
    previous = os.environ.get(SCHEMA_ENV)
    os.environ[SCHEMA_ENV] = value
    try:
        yield
    finally:
        if previous is None:
            del os.environ[SCHEMA_ENV]
        else:
            os.environ[SCHEMA_ENV] = previous


def _gate2(ctx: Context) -> GateResult:
    """G2: kubeconform over the schema set of the profile CRD families (FR-61)."""
    dirs = _schema_dirs(ctx)
    if not dirs:
        steps = [ctx.make_step("G2", "kubeconform")]
        return [_row_of("G2", steps)], steps
    missing = [name for name in dirs if not _inside(ctx.root, name).is_dir()]
    if missing:
        detail = f"schema_dir missing: {', '.join(missing)}"
        steps = [Step("G2", "schema set", NOT_RUN, "unsupported input", detail)]
        return [_row_of("G2", steps)], steps
    with _schema_env(",".join(dirs)):
        steps = [ctx.make_step("G2", "kubeconform")]
    return [_row_of("G2", steps)], steps


def _cost_steps(ctx: Context) -> list[Step]:
    profile = ["--profile", str(ctx.profile_path)]
    # without a sizing file the cap check needs the profile only
    sizes = ["--sizes", str(ctx.args.sizes)] if ctx.args.sizes else []
    steps: list[Step] = []
    if ctx.profile.get("cost"):
        # the cap check reads the cost block; a profile without one cannot be priced
        steps.append(
            ctx.lint_step(
                COST_ROW, "cost money", "cost_check", ["money", *profile, *sizes]
            )
        )
    if sizes:
        steps.append(
            ctx.lint_step(
                COST_ROW, "cost capacity", "cost_check", ["capacity", *profile, *sizes]
            )
        )
    return steps


def _cost_gate(ctx: Context) -> GateResult:
    """The cost row: ``money`` on every run with a cost block, ``capacity`` with sizes.

    A sizing run without a cost block evaluates ``capacity`` alone. The cap check
    needs the profile only, so ``money`` runs without a sizing change; the caller
    passes ``--sizes`` (and so ``capacity``) when a sizing path is touched.
    """
    if not ctx.args.sizes and not ctx.profile.get("cost"):
        step = Step(COST_ROW, "cost", NOT_RUN, "not applicable", "no cost block")
        return [make_row(COST_ROW, NOT_RUN, "not applicable")], [step]
    steps = _cost_steps(ctx)
    return [_row_of(COST_ROW, steps)], steps


# --- G7 -----------------------------------------------------------------------------


def _head_sha(args: argparse.Namespace) -> str:
    """The commit id of the preview: ``--sha``, else ``--head`` when it is one."""
    if args.sha:
        return str(args.sha)
    return str(args.head) if args.head and _SHA.fullmatch(args.head) else ""


def _preview_inputs(ctx: Context) -> tuple[str, str, str]:
    node = ctx.profile.get("hosting_scope") or {}
    project = ctx.profile.get("project") or {}
    repo = ctx.args.repo_slug or project.get("repo") or ""
    return str(repo), _head_sha(ctx.args), str(node.get("preview_artifact") or "")


def _inside(root: Path, relative: str) -> Path:
    """Return ``root/relative`` after refusing a path that leaves the root.

    A ``target`` or ``target/do-sdlc`` symlink in a checkout under test must not
    redirect a write or a removal outside the repository.
    """
    resolved = (root / relative).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise devops.Invalid(f"{relative} resolves outside the repository")
    return root / relative


def _fetch_step(ctx: Context) -> Step:
    refused = ctx.spent("G7", "preview fetch")
    if refused is not None:
        return refused
    repo, sha, key = _preview_inputs(ctx)
    out = _inside(ctx.root, PREVIEW_DIR)
    if out.is_dir() and not out.is_symlink():
        shutil.rmtree(out)
    try:
        ctx.adapters.fetch(repo, sha, key, out)
    except hosting_scope.ArtifactMissingError:
        return Step("G7", "preview fetch", NOT_RUN, "preview artifact missing", "")
    except Exception as error:  # any unusable artifact is not a pass
        text = redaction.redact(f"cannot fetch the preview: {error}")
        return Step("G7", "preview fetch", NOT_RUN, "unsupported input", text)
    return Step("G7", "preview fetch", PASSED, "", "")


def _pulumi_steps(ctx: Context) -> tuple[list[Step], list[Step]]:
    """Return the steps of the hosting part before and after conftest.

    The preview is fetched first so that conftest and the scope check both read
    the preview of this very run (FR-19, AC6).
    """
    validate = ctx.make_step("G7", "pulumi_validate")
    fetched = _fetch_step(ctx)
    return [validate, fetched], _scope_check(ctx, fetched)


def _scope_check(ctx: Context, fetched: Step) -> list[Step]:
    if fetched.outcome != PASSED:
        return []
    argv = ["check", str(ctx.root / PREVIEW_DIR), "--profile", str(ctx.profile_path)]
    return [ctx.lint_step("G7", "hosting scope check", "hosting_scope", argv)]


def _host_patterns(catalog: str | None) -> list[re.Pattern[str]]:
    """The compiled globs of the components whose proof list names ``G7-host``."""
    path = catalog or str(component_catalog.CATALOG)
    try:
        rows = component_catalog._components(path)
        return [
            component_catalog.glob_regex(glob)
            for row in rows
            if HOST_ROW in (row.get("proof") or [])
            for glob in row["globs"]
        ]
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise devops.Invalid(f"cannot read the component catalog: {error}") from error


def _repo_files(root: Path) -> Iterator[str]:
    """Yield the repository-relative paths of the files, skipping VCS and build dirs."""
    for here, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in REPO_SKIP_DIRS]
        base = Path(here).relative_to(root)
        for name in names:
            yield (base / name).as_posix()


def _host_files(ctx: Context) -> tuple[Path | None, list[Path]]:
    """Return the rendered k3s flag file (or ``None``) and the rendered nft rules."""
    directory = _inside(ctx.root, HOST_DIR)
    flags = directory / HOST_FLAGS
    return (flags if flags.is_file() else None), sorted(directory.glob(HOST_NFT))


def _host_steps(ctx: Context) -> list[Step]:
    """The steps of ``G7-host``: the make target, then the offline contract checks.

    ``make.host_static`` renders the host templates to ``target/do-sdlc/host/`` and runs
    ``cloud-init schema``, the script linter and ``nft -c -f``; a ``not run`` result of
    that call (capability absent, tool missing, timeout) ends the row. The k3s flag file
    and the nft rules it rendered are then read by ``host_check.py flags`` and ``nft``,
    also after a failed make call, so that every finding is reported together.
    """
    shutil.rmtree(_inside(ctx.root, HOST_DIR), ignore_errors=True)  # no stale render
    made = ctx.make_step("G7", "host_static")
    if made.outcome == NOT_RUN:
        return [made]
    flags, rules = _host_files(ctx)
    if flags is None or not rules:
        detail = f"{HOST_DIR} needs {HOST_FLAGS} and at least one {HOST_NFT} file"
        # a failed target did not render: a named failure
        if made.outcome == FAILED:
            return [made, Step("G7", "host render", FAILED, "", detail)]
        return [made, Step("G7", "host render", NOT_RUN, "unsupported input", detail)]
    steps = [made]
    steps.append(ctx.lint_step("G7", "host flags", "host_check", ["flags", str(flags)]))
    steps.extend(
        ctx.lint_step("G7", f"host nft {rule.name}", "host_check", ["nft", str(rule)])
        for rule in rules
    )
    return steps


def _gate7(ctx: Context) -> GateResult:
    fetch, check = _pulumi_steps(ctx) if ctx.hosting else ([], [])
    conftest = ctx.make_step("G7", "conftest")
    host = _host_steps(ctx) if ctx.host_layer else []
    steps = [*fetch, conftest, *check, *host]
    rows = [_row_of("G7", steps)]
    subs = (
        (PULUMI_ROW, [*fetch, *check], ctx.hosting),
        (HOST_ROW, host, ctx.host_layer),
    )
    for name, own, active in subs:
        if active:
            rows.append(_row_of(name, own))
        else:
            rows.append(make_row(name, NOT_RUN, NO_LAYER))
            steps.append(Step("G7", name, NOT_RUN, NO_LAYER, ""))
    return rows, steps


# --- G8 -----------------------------------------------------------------------------


def _render_steps(ctx: Context) -> list[Step]:
    renders = {env: ctx.root / RENDER_DIR / env for env in ENVIRONMENTS}
    missing = [env for env, path in renders.items() if not path.is_dir()]
    if missing:
        reason = (
            "unsupported input"
            if ctx.outcomes.get("G1") == PASSED
            else "upstream gate failed"
        )
        return [Step("G8", "render sets", NOT_RUN, reason, f"missing {missing}")]
    profile = ["--profile", str(ctx.profile_path)]
    steps = [
        ctx.lint_step(
            "G8",
            f"lint-manifests {env}",
            "contract_check",
            ["lint-manifests", str(path), "--env", env, *profile],
        )
        for env, path in renders.items()
    ]
    compare = [str(renders[env]) for env in ENVIRONMENTS]
    argv = ["lint-manifests", "--compare", *compare, *profile]
    steps.append(ctx.lint_step("G8", "lint-manifests compare", "contract_check", argv))
    return steps


def _makefile_step(ctx: Context) -> Step:
    makefile = ctx.root / "Makefile"
    if not makefile.is_file():
        return Step("G8", "lint-makefile", NOT_RUN, "unsupported input", "no Makefile")
    argv = ["lint-makefile", str(makefile)]
    return ctx.lint_step("G8", "lint-makefile", "contract_check", argv)


def _flag_files(ctx: Context) -> dict[str, str]:
    files = (ctx.profile.get("flags") or {}).get("files") or {}
    return {env: str(files[env]) for env in FLAG_ENVIRONMENTS if env in files}


def _flag_check_steps(ctx: Context, files: dict[str, str]) -> list[Step]:
    steps = []
    for env, name in files.items():
        argv = ["check", str(ctx.root / name), "--env", env]
        peer = files.get(next(e for e in FLAG_ENVIRONMENTS if e != env))
        if peer:
            argv += ["--peer", str(ctx.root / peer)]
        steps.append(ctx.lint_step("G8", f"flag check {env}", "flag_files", argv))
    return steps


def _flags_of(path: Path) -> dict[str, Any]:
    document = miniyaml.loads(path.read_text(encoding="utf-8"))
    return document if isinstance(document, dict) else {}


def _changed_flags(head: Path, base: Path) -> list[str]:
    """Return the flags whose definition differs; a new flag file is all new."""
    now = _flags_of(head)
    before = _flags_of(base) if base.is_file() else {}
    return [str(key) for key, value in now.items() if before.get(key) != value]


def _empty_base(ctx: Context) -> Path:
    """Write the empty flag file that stands for a base file that is missing."""
    empty = _inside(ctx.root, EMPTY_FLAGS)
    empty.parent.mkdir(parents=True, exist_ok=True)
    empty.write_text("{}\n", encoding="utf-8")
    return empty


def _ladder_steps(ctx: Context, env: str, name: str) -> list[Step]:
    head = ctx.root / name
    base = Path(ctx.args.base_flags) / name
    try:
        keys = _changed_flags(head, base)
    except (OSError, ValueError) as error:
        text = redaction.redact(f"cannot read the flag files: {error}")
        return [Step("G8", f"flag ladder {env}", NOT_RUN, "unsupported input", text)]
    if keys and not base.is_file():
        base = _empty_base(ctx)
    rules = ctx.args.rules or str(ctx.profile_path)
    body = ctx.args.pr_body or str(ctx.root / DEFAULT_BODY)
    return [
        ctx.lint_step(
            "G8",
            f"flag ladder {env} {key}",
            "flag_files",
            [
                *("ladder", "--base", str(base), "--head", str(head)),
                *("--flag", key, "--rules", rules, "--pr-body", body),
                *("--env", env),
            ],
        )
        for key in keys
    ]


def _unladdered(ctx: Context, files: dict[str, str]) -> list[Step]:
    """A flag change without base files cannot be laddered: not run, never passed."""
    touched = ctx.paths is None or any(
        _normal(path) in {_normal(name) for name in files.values()}
        for path in ctx.paths
    )
    if not touched:
        return []
    detail = "a flag file changed and no --base-flags directory was given"
    return [Step("G8", "flag ladder", NOT_RUN, "unsupported input", detail)]


def _normal(path: str) -> str:
    return path.removeprefix("./")


def _flag_steps(ctx: Context) -> list[Step]:
    files = _flag_files(ctx)
    steps = _flag_check_steps(ctx, files)
    if not ctx.args.base_flags:
        if files:
            ctx.notes.append("flag ladder not run: no --base-flags directory given")
            steps.extend(_unladdered(ctx, files))
        return steps
    for env, name in files.items():
        steps.extend(_ladder_steps(ctx, env, name))
    return steps


def _same_actor(author: str, app: str) -> bool:
    """True only for the App login forms ``<app>[bot]`` and ``app/<app>``."""
    if not app:
        return False
    return author.lower() in {f"{app.lower()}[bot]", f"app/{app.lower()}"}


def _deploy_step(ctx: Context) -> Step:
    app = str(ctx.profile.get("org_app") or "")
    opener = "app" if _same_actor(ctx.args.author, app) else "agent"
    checkout = ctx.args.checkout or str(ctx.root)
    argv = ["lint-deploy-diff", ctx.args.diff, "--opener", opener]
    argv += ["--body", ctx.args.body, "--head", checkout]
    return ctx.lint_step("G8", "lint-deploy-diff", "contract_check", argv)


def _gate8(ctx: Context) -> GateResult:
    steps = _render_steps(ctx)
    steps.append(_makefile_step(ctx))
    steps.extend(_flag_steps(ctx))
    if (ctx.profile.get("make") or {}).get("contract_lint"):
        steps.append(ctx.make_step("G8", "contract_lint"))
    if ctx.deploy:
        steps.append(_deploy_step(ctx))
    return [_row_of("G8", steps)], steps


GATES: dict[str, Callable[[Context], GateResult]] = {
    **{name: _make_gate(name) for name in MAKE_STEPS},
    "G2": _gate2,
    "G7": _gate7,
    "G8": _gate8,
    COST_ROW: _cost_gate,
}


# --- the run and its report ---------------------------------------------------------


def _allowed_not_run(name: str, reason: str) -> bool:
    """The two ``not run`` rows that never end a run: no hosting layer, no sizing."""
    return (name in SUB_ROWS and reason == NO_LAYER) or (
        name == COST_ROW and reason == "not applicable"
    )


def _required_not_run(rows: list[dict[str, str]]) -> bool:
    """Any ``not run`` row ends the run ESCALATED but the allowed ones."""
    return any(
        row["outcome"] == NOT_RUN and not _allowed_not_run(row["name"], row["reason"])
        for row in rows
    )


def _status_of(rows: list[dict[str, str]]) -> str:
    if any(row["outcome"] == FAILED for row in rows):
        return "FAILED"
    return "ESCALATED" if _required_not_run(rows) else "PASS"


def _findings(steps: list[Step]) -> list[dict[str, str]]:
    return [
        {
            "gate": step.gate,
            "step": step.label,
            "outcome": step.outcome,
            "reason": step.reason,
            "detail": step.detail,
        }
        for step in steps
        if step.outcome != PASSED and not _allowed_not_run(step.label, step.reason)
    ]


def run_static(ctx: Context) -> dict[str, Any]:
    """Run the gates of the scope in order and return the report."""
    rows: list[dict[str, str]] = []
    steps: list[Step] = []
    for name in DEPLOY_GATES if ctx.deploy else (*STATIC_GATES, COST_ROW):
        gate_rows, gate_steps = GATES[name](ctx)
        ctx.outcomes[name] = gate_rows[0]["outcome"]
        rows.extend(gate_rows)
        steps.extend(gate_steps)
    report: dict[str, Any] = {
        "scope": ctx.args.scope,
        "status": _status_of(rows),
        "rows": rows,
        "findings": _findings(steps),
        "degrade_notes": ctx.notes,
    }
    if ctx.deploy:
        report["not_run_gates"] = list(RUNTIME_GATES)
    return report


def _write_ledger(root: Path, report: dict[str, Any], name: str = "") -> Path:
    directory = _inside(root, LEDGER_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (name or f"static-{report['scope']}.json")
    descriptor, temporary = tempfile.mkstemp(dir=directory, prefix=".ledger-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(report, handle, indent=2)
            handle.write("\n")
        os.replace(temporary, target)
    except BaseException:
        os.unlink(temporary)
        raise
    return target


def post_status(report: dict[str, Any], repo: str, sha: str, runner: gh.Runner) -> None:
    """Post the commit status of the static gates on the head (GitHub POST)."""
    if not _REPO.fullmatch(repo) or ".." in repo.split("/"):
        raise gh.GhError(f"repository must look like owner/name, got {repo!r}")
    if not _SHA.fullmatch(sha):
        raise gh.GhError("the status needs the full commit id in --sha")
    state = "success" if report["status"] == "PASS" else "failure"
    payload = {
        "state": state,
        "context": STATUS_CONTEXT,
        "description": f"static gates {report['status']}",
    }
    runner(
        ["api", "-X", "POST", f"repos/{repo}/statuses/{sha}", "--input", "-"],
        json.dumps(payload),
    )


# --- the runtime gates R1 to R4 and RS ----------------------------------------------


def _reserve(path: Path) -> bool:
    """Create ``path`` exclusively without following a link; False when it exists."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        os.close(os.open(path, flags, 0o600))
    except FileExistsError:
        return False
    return True


def _unused_log(directory: Path, stem: str) -> Path:
    """Reserve and return ``<stem>.log``, or ``<stem>-N.log``, that no call has used.

    The stamp has a resolution of one second, so a rerun of the same run id could
    otherwise truncate the log of the call before it. Both files of a call are created
    here with an exclusive, no-follow open, so two runs never pick the same name and a
    dangling link is never followed out of the repository.
    """
    directory.mkdir(parents=True, exist_ok=True)
    number = 1
    log = directory / f"{stem}.log"
    while True:
        if _reserve(log):
            if _reserve(log.with_suffix(".err")):
                return log
            log.unlink()
        number += 1
        log = directory / f"{stem}-{number}.log"


class Runtime:
    """Inputs, adapters and progress of one runtime run."""

    def __init__(
        self,
        args: argparse.Namespace,
        root: Path,
        profile_path: Path,
        profile: dict[str, Any],
        adapters: Adapters,
        paths: list[str] | None,
        run: str,
    ) -> None:
        self.args = args
        self.root = root
        self.profile_path = profile_path
        self.profile = profile
        self.adapters = adapters
        self.paths = paths
        self.run = run
        self.cluster_a = f"qa-{run}-a"
        self.cluster_stack = f"qa-{run}-stack"
        self.rows: dict[str, dict[str, str]] = {}
        self.steps: list[Step] = []
        self.notes: list[str] = []
        self.deadline = 0.0
        self.current = ""
        self.attempted = False
        self.boundary_done = False
        self.boundary_ok = False
        self.stopping = False

    @property
    def services_touched(self) -> bool:
        """True when a changed path is under ``scale.service_roots`` (fail closed)."""
        roots = list((self.profile.get("scale") or {}).get("service_roots") or [])
        if self.paths is None:
            return True
        return any(scale_select._service_directory(p, roots) for p in self.paths)

    def begin(self, gate: str, budget: int) -> None:
        self.current = gate
        self.deadline = self.adapters.clock() + budget

    def step(self, gate: str, key: str, cluster: str, down: str = "") -> Step:
        """Run one make key as a logged background call inside the stage budget."""
        left = math.ceil(self.deadline - self.adapters.clock())
        if left < 1:
            detail = "the stage budget is spent"
            return Step(gate, f"make.{key}", NOT_RUN, "timeout", detail)
        env = {**os.environ, "QA_RUN": self.run, "QA_CLUSTER": cluster}
        env["QA_LABEL"] = f"{RUN_LABEL}={self.run}"
        if down:
            env["QA_DOWN"] = down
        timeout = min(left, MAX_TIMEOUT)
        script = Path(__file__).resolve().parent / "devops_k8s.py"
        argv = [sys.executable, "-I", str(script), "exec", "--repo", str(self.root)]
        argv += ["--profile", str(self.profile_path), "--timeout", str(timeout)]
        argv += ["--allow-network", "--make-key", key]
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        log = _unused_log(
            _inside(self.root, LOG_DIR), f"{self.run}-{gate}-{key}-{stamp}"
        )
        result = self.adapters.launch(argv, env, log, timeout + GRACE_SECONDS)
        outcome, reason, detail = classify_exec(result)
        if outcome == PASSED and key in LAST_LINE_KEYS:
            problem = last_line_problem(key, _stdout_of(result))
            if problem:
                outcome, detail = FAILED, problem
        return Step(gate, f"make.{key}", outcome, reason, detail)

    def guarded(self, gate: str, label: str, call: Callable[[], Step]) -> Step:
        """Run ``call``; an exception becomes a failed step, a signal propagates."""
        try:
            return call()
        except Exception as error:  # a crashed call must not skip the cleanup
            text = redaction.redact(f"unexpected error: {error}")
            return Step(gate, label, FAILED, "", text)


def _gate(rt: Runtime, gate: str, cluster: str) -> dict[str, str]:
    """Run the make keys of one gate in order, stopping at the first failure."""
    rt.begin(gate, RUNTIME_BUDGETS[gate])
    steps: list[Step] = []
    for key in RUNTIME_KEYS[gate]:
        step = rt.guarded(gate, f"make.{key}", lambda k=key: rt.step(gate, k, cluster))
        steps.append(step)
        if step.outcome != PASSED:
            break
    rt.steps.extend(steps)
    return _row_of(gate, steps)


def _dependent(rt: Runtime, gate: str, ready: bool) -> dict[str, str]:
    """R2 and RS need the R1 cluster; without it they are not run."""
    if not ready:
        return make_row(gate, NOT_RUN, "upstream gate failed")
    return _gate(rt, gate, rt.cluster_a)


def _shadow(rt: Runtime, ready: bool) -> dict[str, str]:
    if not rt.services_touched:
        rt.notes.append("RS is not applicable: no changed path is under a service root")
        return make_row("RS", NOT_RUN, "not applicable")
    return _dependent(rt, "RS", ready)


def _boundary(rt: Runtime) -> bool:
    """Delete the R1 cluster once: at the RS boundary or, on a failure path, in R4.

    Returns whether the cluster is gone (the boundary passed or had already run).
    """
    if rt.boundary_done or not rt.attempted:
        return rt.boundary_ok
    rt.boundary_done = True
    rt.begin("boundary", BOUNDARY_BUDGET)
    step = rt.guarded(
        "boundary",
        "make.k3d_down",
        lambda: rt.step("boundary", "k3d_down", rt.cluster_a, "cluster"),
    )
    rt.steps.append(step)
    rt.boundary_ok = step.outcome == PASSED
    if not rt.boundary_ok:
        rt.notes.append(f"the cluster {rt.cluster_a} was not deleted; R4 sweeps it")
    return rt.boundary_ok


def _sweep(rt: Runtime) -> None:
    """R4: sweep everything labelled for the run, then list what is left."""
    rt.begin("R4", RUNTIME_BUDGETS["R4"])
    steps = [
        rt.guarded(
            "R4", "make.k3d_down", lambda: rt.step("R4", "k3d_down", "", "sweep")
        )
    ]
    try:
        left = rt.adapters.leftovers(rt.run)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        text = redaction.redact(f"cannot list the resources of the run: {error}")
        steps.append(Step("R4", "listing", FAILED, "", text))
    else:
        if left:
            text = _tail("left behind: " + ", ".join(left))
            steps.append(Step("R4", "listing", FAILED, "", text))
    rt.steps.extend(steps)
    rt.rows["R4"] = _row_of("R4", steps)


def _stages(rt: Runtime) -> None:
    rt.attempted = True
    r1 = _gate(rt, "R1", rt.cluster_a)
    rt.rows["R1"] = r1
    ready = r1["outcome"] == PASSED
    rt.rows["R2"] = _dependent(rt, "R2", ready)
    rt.rows["RS"] = _shadow(rt, ready)
    if _boundary(rt):
        rt.rows["R3"] = _gate(rt, "R3", rt.cluster_stack)
    else:  # NFR-19: one run cluster at a time
        rt.notes.append("R3 is not run: the cluster of R1 still exists")
        rt.rows["R3"] = make_row("R3", NOT_RUN, "upstream gate failed")


def run_runtime(rt: Runtime) -> None:
    """Run R1, R2, RS, R3 and, on every path, the cleanup and R4."""
    try:
        engine = rt.adapters.engine()
    except Terminated:  # no cluster exists yet; the ledger is still written
        rt.stopping = True
        text = "ended by a termination signal during the engine probe"
        rt.steps.append(Step("runtime", "signal", FAILED, "", text))
        return
    if not engine:
        detail = "no container engine answers on this host"
        rt.steps.append(
            Step("runtime", "container engine", NOT_RUN, REASON_ENGINE, detail)
        )
        rt.rows = {g: make_row(g, NOT_RUN, REASON_ENGINE) for g in RUNTIME_ORDER}
        return
    try:
        _stages(rt)
    except Terminated:
        if rt.current in RUNTIME_KEYS and rt.current not in rt.rows:
            rt.rows[rt.current] = make_row(rt.current, FAILED)
            text = "ended by a termination signal"
            rt.steps.append(Step(rt.current, "signal", FAILED, "", text))
    finally:
        rt.stopping = True  # a signal during the cleanup must not cut it short
        _boundary(rt)
        _sweep(rt)


REASON_ENGINE = "no container engine"


def _runtime_status(rows: list[dict[str, str]]) -> str:
    if any(row["outcome"] == FAILED for row in rows):
        return "FAILED"
    open_rows = [
        row
        for row in rows
        if row["outcome"] == NOT_RUN
        and not (row["name"] == "RS" and row["reason"] == "not applicable")
    ]
    return "ESCALATED" if open_rows else "PASS"


def runtime_report(rt: Runtime) -> dict[str, Any]:
    rows = [
        rt.rows.get(gate) or make_row(gate, NOT_RUN, "upstream gate failed")
        for gate in RUNTIME_ORDER
    ]
    return {
        "scope": "runtime",
        "run": rt.run,
        "status": _runtime_status(rows),
        "rows": rows,
        "findings": _findings(rt.steps),
        "degrade_notes": rt.notes,
    }


@contextlib.contextmanager
def _terminable(rt: Runtime) -> Iterator[None]:
    """Turn SIGTERM and SIGINT into ``Terminated`` once; later ones are ignored."""

    def stop(signum: int, frame: Any) -> None:
        if rt.stopping:
            return
        rt.stopping = True
        raise Terminated(signum)

    names = (signal.SIGTERM, signal.SIGINT)
    previous = {name: signal.signal(name, stop) for name in names}
    try:
        yield
    finally:
        for name, handler in previous.items():
            signal.signal(name, handler)


# --- the QA verdict and the fix story ----------------------------------------------

# --- the conditional rows (Story 8.20) ----------------------------------------------

CONDITIONAL_ORDER = ("G7-host", "R5", "R5-cluster", "R6", "R7", "DE")
PROOF_MODULES = {
    "R5": "addon_proof",
    "R5-cluster": "addon_proof",
    "R6": "datatier_proof",
    "R7": "pipeline_proof",
    "DE": "drill_evidence",
}
DRILL_MISSING = "drill evidence missing"
# The rows that may end ``not run (not applicable)`` without blocking a run: R6 and R7
# (AM-41), DE when no component needs a drill (FR-66), and R5 and R5-cluster when their
# own proof selects nothing (assumption AS-8.20: the recommended default of the plan,
# since a no-add-on R5 is the same case as an untouched R6 or R7).
NOT_APPLICABLE_GATES = ("R5", "R5-cluster", "R6", "R7", "DE")
BUDGET_ROW = "budget"
DEFAULT_QA_MINUTES = 150
CONDITIONAL_LEDGER = "conditional.json"
EXIT_NOT_RUN = 3
OWNER_DEFAULT = "agent"
OWNER_BY_REASON = {DRILL_MISSING: "maintainer"}
_NOT_RUN_LINE = re.compile(r"not run \(([^)]+)\)")


class Conditional(NamedTuple):
    """Inputs of one conditional run: who is required, which budget, which adapters."""

    args: argparse.Namespace
    root: Path
    profile_path: Path
    run: str
    required: dict[str, list[str]]
    components: list[str]
    limit: float
    adapters: Adapters


def _components_of(path: str) -> list[tuple[str, list[str]]]:
    """The id and the ``proof`` list of every selected component."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data.get("components") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise LedgerError(
            "--selection must be the output of component_catalog.py select"
        )
    found: list[tuple[str, list[str]]] = []
    for item in items:
        name = item.get("id") if isinstance(item, dict) else None
        proof = item.get("proof") if isinstance(item, dict) else None
        if not (
            isinstance(name, str)
            and isinstance(proof, list)
            and all(isinstance(gate, str) for gate in proof)
        ):
            raise LedgerError("a selected component needs an id and a proof list")
        found.append((name, proof))
    return found


def read_selection(
    path: str, gates: tuple[str, ...]
) -> tuple[dict[str, list[str]], list[str]]:
    """Return the required rows and the ids of the selected components.

    ``path`` is the output of ``component_catalog.py select``. A row is required when
    a selected component lists it in ``proof`` and the profile names it in
    ``quality.conditional_gates``; a proof entry such as ``DE pitr-restore`` counts for
    the gate of its first word, ``DE``, as the budget tally does; the rows come in the
    fixed order ``CONDITIONAL_ORDER`` and a profile gate that the order does not know
    follows it, sorted (FR-67).
    """
    listed: dict[str, set[str]] = {}
    ids: list[str] = []
    for name, proof in _components_of(path):
        ids.append(name)
        for entry in proof:
            gate = entry.split()[0] if entry.split() else ""
            if gate in gates:
                listed.setdefault(gate, set()).add(name)
    known = [gate for gate in CONDITIONAL_ORDER if gate in listed]
    order = known + sorted(set(listed) - set(CONDITIONAL_ORDER))
    return {gate: sorted(listed[gate]) for gate in order}, sorted(set(ids))


def _json_tail(text: str) -> dict[str, Any] | None:
    """The JSON object that a proof prints after its summary lines."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("{"):
            return _record("\n".join(lines[index:]))
    return None


def _guarded(
    gate: str, outcome: Any, reason: Any, detail: str
) -> tuple[dict[str, str], str]:
    """A proof row that the closed vocabulary rejects is ``failed`` (fail closed)."""
    try:
        return make_row(gate, outcome, reason or ""), detail
    except LedgerError as error:
        return make_row(gate, FAILED), f"malformed proof row: {error}"


def _exit_row(gate: str, result: ExecResult) -> tuple[dict[str, str], str]:
    """The row of a proof that printed no row of its own, read from its exit code."""
    detail = _tail(result.stdout, result.stderr)
    if result.code == EXIT_NOT_RUN:
        found = _NOT_RUN_LINE.search(result.stdout)
        reason = found.group(1) if found else ""
        return make_row(
            gate, NOT_RUN, reason if reason in REASONS else "unsupported input"
        ), detail
    if result.code == 2:
        return make_row(gate, NOT_RUN, "unsupported input"), detail
    return make_row(gate, FAILED), detail


def _idle_report(gate: str, report: dict[str, Any], result: ExecResult) -> bool:
    """True for a proof that ran, passed and holds no row: it had nothing to prove."""
    return (
        gate in NOT_APPLICABLE_GATES
        and result.code == 0
        and report.get("status") == "PASS"
        and report.get("rows") == []
    )


def _named_row(report: dict[str, Any], gate: str) -> dict[str, Any] | None:
    """The row of ``report`` named ``gate``, or None when the proof printed none."""
    for row in report.get("rows") or []:
        if isinstance(row, dict) and row.get("name") == gate:
            return row
    return None


def proof_row(gate: str, result: ExecResult) -> tuple[dict[str, str], str]:
    """The row ``gate`` of one proof report, or the row its exit code implies.

    A proof that passes with no row at all is on its own "not selected" path (R5 with
    no add-on touched): the row is ``not run (not applicable)`` and the notes of the
    proof are the detail. Exit 0 with no readable report stays ``failed``.
    """
    report = _json_tail(result.stdout) or {}
    row = _named_row(report, gate)
    if row is not None:
        detail = "; ".join(str(line) for line in report.get("lines") or [])
        return _guarded(gate, row.get("outcome"), row.get("reason"), _tail(detail))
    if _idle_report(gate, report, result):
        notes = "; ".join(str(note) for note in report.get("degrade_notes") or [])
        return make_row(gate, NOT_RUN, "not applicable"), _tail(notes)
    return _exit_row(gate, result)


def drill_row(result: ExecResult) -> tuple[dict[str, str], str]:
    """Row DE from ``drill_evidence.py check``: a missing record is its own reason."""
    detail = _tail(result.stdout, result.stderr)
    if result.code == 2:
        return make_row("DE", NOT_RUN, "unsupported input"), detail
    if result.code == 0:
        if drill_evidence.NOT_APPLICABLE in result.stdout:
            return make_row("DE", NOT_RUN, "not applicable"), detail
        return make_row("DE", PASSED), detail
    failed = any(
        x.endswith(f": {drill_evidence.FAILED}") for x in result.stdout.splitlines()
    )
    if drill_evidence.MISSING in result.stdout and not failed:
        return make_row("DE", NOT_RUN, DRILL_MISSING), detail
    return make_row("DE", FAILED), detail


def _host_row(cx: Conditional) -> tuple[dict[str, str], str]:
    """``G7-host`` is decided by the static run; read its row from the static ledger."""
    ledger = cx.args.static_ledger
    rows = _read_rows([Path(ledger)])[0] if ledger else {}
    if "G7-host" in rows:
        return rows["G7-host"], "read from the static ledger"
    detail = "the static ledger holds no G7-host row"
    return make_row("G7-host", NOT_RUN, "upstream gate failed"), detail


def _proof_args(cx: Conditional, command: str) -> list[str]:
    argv = [command, "--selection", cx.args.selection, "--repo", str(cx.root)]
    argv += ["--profile", str(cx.profile_path), "--run", cx.run, "--allow-network"]
    if cx.args.static_ledger:
        argv += ["--static-ledger", cx.args.static_ledger]
    return argv


def _addon_args(cx: Conditional) -> list[str]:
    argv = _proof_args(cx, "run")
    for flag, value in (
        ("--base-versions", cx.args.base_versions),
        ("--head-versions", cx.args.head_versions),
        ("--diff", cx.args.diff),
    ):
        if value:
            argv += [flag, value]
    return argv


def _drill_row(cx: Conditional) -> tuple[dict[str, str], str]:
    args = cx.args
    if not args.records:
        return make_row("DE", NOT_RUN, DRILL_MISSING), "no drill records were passed"
    if not (args.cluster and args.now and args.phase):
        detail = "DE needs --cluster, --now and --phase"
        return make_row("DE", NOT_RUN, "unsupported input"), detail
    argv = ["check", str(cx.profile_path), args.records, args.cluster, args.now]
    argv += [args.phase, ",".join(cx.components)]
    return drill_row(cx.adapters.proof("drill_evidence", argv))


def _proof_call(cx: Conditional, gate: str) -> tuple[dict[str, str], str]:
    module = PROOF_MODULES[gate]
    if gate == "R5":
        argv = _addon_args(cx)
    elif gate == "R5-cluster":
        argv = [*_proof_args(cx, "cluster"), "--mode", cx.args.mode]
    else:
        argv = _proof_args(cx, "run")
    return proof_row(gate, cx.adapters.proof(module, argv))


def _gate_row(cx: Conditional, gate: str) -> tuple[dict[str, str], str]:
    if gate == "G7-host":
        return _host_row(cx)
    if gate == "DE":
        return _drill_row(cx)
    if gate in PROOF_MODULES:
        return _proof_call(cx, gate)
    return make_row(
        gate, NOT_RUN, "capability absent"
    ), "no proof module runs this gate"


def _safe_gate_row(cx: Conditional, gate: str) -> tuple[dict[str, str], str]:
    """``_gate_row``, with an exception of a proof turned into a failed row."""
    try:
        return _gate_row(cx, gate)
    except Exception as error:  # a proof must never end the run without a row
        return make_row(gate, FAILED), f"the proof raised {type(error).__name__}"


def _line(row: dict[str, str]) -> str:
    text = f"not run ({row['reason']})" if row["outcome"] == NOT_RUN else row["outcome"]
    return f"{row['name']}: {text}"


def _escalation(row: dict[str, str], detail: str) -> dict[str, str]:
    owner = OWNER_BY_REASON.get(row["reason"], OWNER_DEFAULT)
    return {
        "row": row["name"],
        "reason": row["reason"],
        "owner": owner,
        "detail": detail,
    }


def _idle_row(name: str, reason: str) -> bool:
    """A conditional row that is ``not applicable`` and may be so (AM-41, FR-66)."""
    return reason == "not applicable" and name in NOT_APPLICABLE_GATES


def _open_conditional(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """The ``not run`` rows that end a conditional run ESCALATED."""
    return [
        row
        for row in rows
        if row["outcome"] == NOT_RUN
        and not _idle_row(row["name"], row["reason"])
        and not _allowed_not_run(row["name"], row["reason"])
    ]


def _conditional_report(
    cx: Conditional,
    rows: list[dict[str, str]],
    details: dict[str, str],
    seconds: dict[str, float],
    spent: float,
) -> dict[str, Any]:
    """The report of a conditional run: status, rows, escalations and the budget."""
    if spent > cx.limit:
        rows.append(make_row(BUDGET_ROW, NOT_RUN, "timeout"))
        details[BUDGET_ROW] = (
            f"{round(spent)} s is above the budget of {round(cx.limit)} s"
        )
    open_rows = _open_conditional(rows)
    failed = any(row["outcome"] == FAILED for row in rows)
    status = "FAILED" if failed else "ESCALATED" if open_rows else "PASS"
    return {
        "scope": "conditional",
        "run": cx.run,
        "status": status,
        "selected": cx.required,
        "rows": rows,
        "lines": [_line(row) for row in rows],
        "escalations": [_escalation(row, details[row["name"]]) for row in open_rows],
        "details": details,
        "budget": {
            "limit_seconds": cx.limit,
            "used_seconds": round(spent, 1),
            "rows": seconds,
        },
        "degrade_notes": [],
    }


def run_conditional(cx: Conditional) -> dict[str, Any]:
    """Run the required rows one after the other and fold them into one report.

    One cluster exists at a time (NFR-19): a proof starts only after the one before it
    ended. The seconds of every proof are summed and compared with
    ``quality.max_qa_minutes``; a row reached after the sum is above the limit is
    ``not run (timeout)`` and is not started, and a sum above the limit adds the row
    ``budget`` as ``not run (timeout)`` (NFR-27). Every required row is listed with
    its reason, none is dropped (FR-67).
    """
    clock = cx.adapters.clock
    rows: list[dict[str, str]] = []
    details: dict[str, str] = {}
    seconds: dict[str, float] = {}
    spent = 0.0
    for gate in cx.required:
        if spent > cx.limit:
            row = make_row(gate, NOT_RUN, "timeout")
            details[gate] = "the QA budget was spent before this row"
        else:
            start = clock()
            row, details[gate] = _safe_gate_row(cx, gate)
            took = clock() - start
            seconds[gate] = round(took, 1)
            spent += took
        rows.append(row)
    return _conditional_report(cx, rows, details, seconds, spent)


def _conditional_problem(args: argparse.Namespace) -> str | None:
    if not _RUN_ID.fullmatch(args.run or "a"):
        return "--run must be 1 to 23 characters of a-z, 0-9 and -"
    return None


def _default_static_ledger(args: argparse.Namespace, root: Path) -> None:
    """Without ``--static-ledger``, read the static ledger of the run when it exists."""
    if not args.static_ledger:
        path = _inside(root, LEDGER_DIR) / "static-service.json"
        if path.exists():
            args.static_ledger = str(path)


def _run_conditional(args: argparse.Namespace, adapters: Adapters) -> int:
    refused = refuse_without_network(args, "conditional")
    if refused is not None:
        return refused
    problem = _conditional_problem(args)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    root = devops.repository(args.repo)
    profile_path = (
        Path(args.profile) if args.profile else root / validate_profile.PROFILE_PATH
    )
    profile = validate_profile.load_profile(profile_path, root)
    quality = profile.get("quality") or {}
    gates = tuple(
        quality.get("conditional_gates") or validate_profile.DEFAULT_CONDITIONAL_GATES
    )
    minutes = quality.get("max_qa_minutes") or DEFAULT_QA_MINUTES
    try:
        required, components = read_selection(args.selection, gates)
    except ValueError as error:
        print(f"error: {redaction.redact(str(error))}", file=sys.stderr)
        return 2
    run = args.run or secrets.token_hex(4)
    _default_static_ledger(args, root)
    cx = Conditional(
        args, root, profile_path, run, required, components, minutes * 60, adapters
    )
    report = run_conditional(cx)
    _write_ledger(root, report, CONDITIONAL_LEDGER)
    for line in report["lines"]:
        print(line)
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "FAILED": 1}.get(report["status"], EXIT_NOT_RUN)


STORY_HEADING = re.compile(r"^### Story (\d+)\.(\d+):", re.MULTILINE)
FIX_ROW_DETAIL = 160
WAIVER_REASON = result_record.R3_REASON
EXPECTED_ROWS = (*STATIC_GATES, *RUNTIME_ORDER)
SERVICE_SCOPE = "service"


def _required_rows(scopes: frozenset[str]) -> tuple[str, ...]:
    """The rows a report needs: the ``cost`` row only when a service run is in it."""
    return (*EXPECTED_ROWS, COST_ROW) if SERVICE_SCOPE in scopes else EXPECTED_ROWS


def _ledger_scopes(paths: list[Path]) -> frozenset[str]:
    """The scope of each ledger; a ledger that names none is a service ledger."""
    found = set()
    for path in paths:
        scope = json.loads(path.read_text(encoding="utf-8")).get("scope", SERVICE_SCOPE)
        if not isinstance(scope, str):
            raise LedgerError(f"{path} is not a QA ledger: scope must be a string")
        found.add(scope)
    return frozenset(found)


def _read_rows(paths: list[Path]) -> tuple[dict[str, dict[str, str]], list[Any]]:
    """Merge the rows and findings of the ledgers; a later ledger wins a name."""
    rows: dict[str, dict[str, str]] = {}
    findings: list[Any] = []
    for path in paths:
        try:
            ledger = json.loads(path.read_text(encoding="utf-8"))
            for row in ledger["rows"]:
                made = make_row(row["name"], row["outcome"], row.get("reason", ""))
                rows[made["name"]] = made
            findings.extend(ledger.get("findings", []))
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise LedgerError(f"{path} is not a QA ledger: {error}") from error
    return rows, findings


def _s1_problem(ctx: result_record.Context) -> str:
    """RS ``not applicable`` holds only while no service directory is touched."""
    if ctx.paths is None or ctx.profile is None:
        return ""
    touched = result_record.services_touched(ctx.paths, ctx.profile)
    if touched == 0:
        return ""
    return f"RS is not applicable but the change touches {touched} service directories"


def _waiver_problems(ctx: result_record.Context) -> list[str]:
    if ctx.profile is None or not isinstance(ctx.profile.get("bootstrap"), dict):
        return ["the profile has no bootstrap entry"]
    problems = result_record._bootstrap_entry_problems(ctx.profile, date.today())
    return problems + result_record._bootstrap_contract_problems(
        ctx.profile, ctx.contract
    )


def _waiver_note(profile: dict[str, Any]) -> str:
    entry = profile["bootstrap"]
    repo = (profile.get("project") or {}).get("repo")
    return (
        f"{result_record.BOOTSTRAP_NOTE} R3 waived for {repo} until "
        f"{entry['until']}, approved {entry['approval_ref']}"
    )


class Verdict(NamedTuple):
    """The evidence rows, the status and the open items of a QA run."""

    rows: list[dict[str, str]]
    status: str
    open_rows: dict[str, str]
    notes: list[str]
    judged: dict[str, dict[str, str]] = {}


def _waiver_row(
    row: dict[str, str], ctx: result_record.Context, notes: list[str]
) -> tuple[dict[str, str], str]:
    """R3 with the capability absent: waived when the bootstrap entry allows it."""
    problems = _waiver_problems(ctx)
    if problems:
        return row, "; ".join(problems)
    notes.append(_waiver_note(ctx.profile or {}))
    return make_waived(row), ""


def _accepted_not_run(name: str, outcome: str, reason: str) -> bool:
    """A ``not run`` row that never blocks the verdict.

    The allowed rows, and a conditional row (one outside ``EXPECTED_ROWS``) that a
    proof reports as ``not applicable``: the rule of ``_open_conditional``.
    """
    if outcome != NOT_RUN:
        return False
    return _idle_row(name, reason) or _allowed_not_run(name, reason)


def _judge(
    name: str, row: dict[str, str], ctx: result_record.Context, notes: list[str]
) -> tuple[dict[str, str], str]:
    """Return the evidence row and the problem that keeps it open ("" when none)."""
    outcome, reason = row["outcome"], row["reason"]
    if outcome == PASSED or _accepted_not_run(name, outcome, reason):
        return row, ""
    if outcome == FAILED:
        return row, "the gate failed"
    if name == "RS" and reason == "not applicable":
        return row, _s1_problem(ctx)
    if name == "R3" and reason == "capability absent":
        return _waiver_row(row, ctx, notes)
    return row, f"the gate did not run ({reason})"


def make_waived(row: dict[str, str]) -> dict[str, str]:
    """The R3 row under a valid bootstrap waiver (FR-39)."""
    return {"name": row["name"], "outcome": NOT_RUN, "reason": WAIVER_REASON}


def verdict_of(
    rows: dict[str, dict[str, str]],
    ctx: result_record.Context,
    scopes: frozenset[str] = frozenset({SERVICE_SCOPE}),
) -> Verdict:
    """Fold the ledger rows into the status PASS, FAILED or ESCALATED (FR-20).

    A service run emits the ``cost`` row, so it is required for the scope ``service``
    and a ledger set without that scope does not owe it.
    """
    rows = dict(rows)
    notes: list[str] = []
    table: list[dict[str, str]] = []
    open_rows: dict[str, str] = {}
    judged: dict[str, dict[str, str]] = {}
    failed = False
    required = _required_rows(scopes)
    for name in required:
        if name not in rows:
            notes.append(f"{name} has no ledger row; it is recorded as not run")
            rows[name] = make_row(name, NOT_RUN, "upstream gate failed")
    for name in [*required, *sorted(set(rows) - set(required))]:
        row, problem = _judge(name, rows[name], ctx, notes)
        judged[name] = row
        if name not in SUB_ROWS:
            table.append(row)
        if problem:
            open_rows[name] = problem
            failed = failed or row["outcome"] == FAILED
    status = "FAILED" if failed else ("ESCALATED" if open_rows else "PASS")
    return Verdict(table, status, open_rows, notes, judged)


def _row_detail(name: str, problem: str, findings: list[Any]) -> str:
    texts = [
        str(item.get("detail", ""))
        for item in findings
        if isinstance(item, dict) and item.get("gate") == name and item.get("detail")
    ]
    joined = " ".join(" ".join(texts).split()) or problem
    text = redaction.redact(joined)
    return text if len(text) <= FIX_ROW_DETAIL else text[:FIX_ROW_DETAIL] + "..."


def fix_lines(verdict: Verdict, findings: list[Any]) -> list[str]:
    """One Given/When/Then line per gate that is not ``passed`` (FR-20)."""
    by_name = {**{row["name"]: row for row in verdict.rows}, **verdict.judged}
    lines = []
    for name, problem in verdict.open_rows.items():
        row = by_name.get(name) or {"outcome": NOT_RUN, "reason": ""}
        state = row["outcome"] + (f" ({row['reason']})" if row["reason"] else "")
        detail = _row_detail(name, problem, findings)
        lines.append(
            f"- **Given** the QA gate {name} is recorded `{state}` ({detail}), "
            f"**When** the gate runs again after the fix, **Then** it is `passed` "
            "(FR-20)"
        )
    return lines


def evidence_table(verdict: Verdict) -> str:
    """The evidence table: one row per gate (FR-19)."""
    lines = ["| Gate | Outcome | Reason |", "| --- | --- | --- |"]
    for row in verdict.rows:
        lines.append(f"| {row['name']} | {row['outcome']} | {row['reason'] or '-'} |")
    return "\n".join(lines)


def next_numbers(text: str) -> tuple[int, int, int]:
    """Return the epic, the next story and the next fix number of an epics file."""
    found = [(int(e), int(k)) for e, k in STORY_HEADING.findall(text)]
    if not found:
        raise LedgerError("the epics file has no '### Story <E>.<k>:' heading")
    epic = found[-1][0]
    story = max(k for e, k in found if e == epic) + 1
    fixes = len(re.findall(r"^### Story \d+\.\d+: Fix QA findings \d+", text, re.M))
    return epic, story, fixes + 1


def fix_story(text: str | None, lines: list[str]) -> str:
    """Build the fix-story block; the numbers come from the epics text (if any)."""
    title = "### Story <E>.<k>: Fix QA findings <n>"
    if text is not None:
        epic, story, number = next_numbers(text)
        title = f"### Story {epic}.{story}: Fix QA findings {number}"
    head = [
        title,
        "",
        "As the team lead,",
        "I want to fix the gates that the last QA run did not pass,",
        "So that the change reaches a QA PASS.",
        "",
        "**Acceptance Criteria:**",
        "",
    ]
    return "\n".join([*head, *lines, "", "**Traces:** FR-20", ""])


def append_block(path: Path, text: str, block: str) -> None:
    """Append ``block`` to the epics file after a blank line (nothing else changes)."""
    gap = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(gap + block)


def _ledger_paths(args: argparse.Namespace, root: Path) -> list[Path]:
    if args.ledger:
        return [Path(name) for name in args.ledger]
    directory = _inside(root, LEDGER_DIR)
    paths = [directory / "static-service.json"]
    for name in ("runtime.json", CONDITIONAL_LEDGER):
        extra = directory / name
        if extra.exists():
            paths.append(extra)
    return paths


def _report_context(args: argparse.Namespace, root: Path) -> result_record.Context:
    profile_path = args.profile or str(root / validate_profile.PROFILE_PATH)
    profile = result_record._load_profile_for_waiver(profile_path)
    contract = result_record._load_yaml(Path(args.contract))
    return result_record.Context(
        profile=profile, paths=_changed_paths(args, root), contract=contract
    )


def _guarded_report(args: argparse.Namespace) -> int:
    """Run ``report``; a malformed ledger or epics file is a usage error (2)."""
    try:
        return _run_report(args)
    except LedgerError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _print_report(verdict: Verdict, word: str, block: str) -> None:
    print(f"QA verdict: {word} ({verdict.status})\n")
    print(evidence_table(verdict))
    for note in verdict.notes:
        print(f"note: {note}")
    if block:
        print("\n" + block)


def _numbering_text(text: str | None, lines: list[str]) -> str | None:
    """The text that numbers the block: without the block when it is already there."""
    if text is None or not lines or not all(line in text for line in lines):
        return text
    start = text.rfind("### Story ", 0, text.index(lines[0]))
    return text[:start] if start > 0 else text


def _store(args: argparse.Namespace, text: str | None, lines: list[str]) -> str:
    """Append the fix story when asked; return what happened to it."""
    if not lines:
        return "none"
    if text is not None and all(line in text for line in lines):
        return "already present"
    if not args.append:
        return "none"
    append_block(Path(args.append), text or "", fix_story(text, lines))
    return "appended"


def _owed_conditional(
    args: argparse.Namespace,
    ctx: result_record.Context,
    rows: dict[str, dict[str, str]],
) -> list[str]:
    """With ``--selection``, a required conditional row that no ledger holds is not run.

    The rows are added as ``not run (upstream gate failed)``, so a missing conditional
    ledger cannot end in a PASS for a selected component that needs the gate.
    """
    if not args.selection:
        return []
    quality = (ctx.profile or {}).get("quality") or {}
    gates = tuple(
        quality.get("conditional_gates") or validate_profile.DEFAULT_CONDITIONAL_GATES
    )
    try:
        required, _ = read_selection(args.selection, gates)
    except ValueError as error:
        raise LedgerError(f"--selection is not readable: {error}") from error
    owed = [gate for gate in required if gate not in rows]
    for gate in owed:
        rows[gate] = make_row(gate, NOT_RUN, "upstream gate failed")
    return [
        f"{gate} is required by the selection and has no ledger row" for gate in owed
    ]


def _run_report(args: argparse.Namespace) -> int:
    if bool(args.base) != bool(args.head):
        print("error: use --base together with --head", file=sys.stderr)
        return 2
    root = devops.repository(args.repo)
    paths = _ledger_paths(args, root)
    rows, findings = _read_rows(paths)
    ctx = _report_context(args, root)
    notes = _owed_conditional(args, ctx, rows)
    verdict = verdict_of(rows, ctx, _ledger_scopes(paths))
    verdict.notes.extend(notes)
    lines = fix_lines(verdict, findings)
    source = args.append or args.epics
    text = Path(source).read_text(encoding="utf-8") if source else None
    word = "PASS" if verdict.status == "PASS" else "FAIL"
    _print_report(
        verdict, word, fix_story(_numbering_text(text, lines), lines) if lines else ""
    )
    stored = _store(args, text, lines)
    summary = {"command": "report", "status": "ok", "verdict": word}
    print(json.dumps({**summary, "run": verdict.status, "fix_story": stored}))
    return 0 if (word == "PASS" or args.append) else 1


# --- command line -------------------------------------------------------------------


def _changed_paths(args: argparse.Namespace, root: Path) -> list[str] | None:
    if args.paths:
        text = Path(args.paths).read_text(encoding="utf-8")
        return [line.strip() for line in text.splitlines() if line.strip()]
    if args.base and args.head:
        return result_record.git_diff_names(args.base, args.head, cwd=root)
    return None


def _range_problem(args: argparse.Namespace) -> str | None:
    if not 1 <= args.timeout <= MAX_TIMEOUT:
        return f"--timeout must be between 1 and {MAX_TIMEOUT} seconds"
    if not 1 <= args.budget <= MAX_TIMEOUT:
        return f"--budget must be between 1 and {MAX_TIMEOUT} seconds"
    return None


def _static_problem(args: argparse.Namespace) -> str | None:
    if args.scope == "deploy" and not (args.author and args.diff and args.body):
        return "--scope deploy needs --author, --diff and --body"
    if args.post_status and not (args.scope == "deploy" and args.sha):
        return "--post-status needs --scope deploy and --sha"
    if args.post_status and not args.allow_network:
        return "--post-status needs --allow-network"
    return _range_problem(args)


def _post(args: argparse.Namespace, ctx: Context, report: dict[str, Any]) -> None:
    project = ctx.profile.get("project") or {}
    repo = args.repo_slug or str(project.get("repo") or "")
    post_status(report, repo, args.sha, ctx.adapters.gh_runner)


def _run_static(args: argparse.Namespace, adapters: Adapters) -> int:
    problem = _static_problem(args)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    root = devops.repository(args.repo)
    profile_path = (
        Path(args.profile) if args.profile else root / validate_profile.PROFILE_PATH
    )
    profile = validate_profile.load_profile(profile_path, root)
    ctx = Context(
        args, root, profile_path, profile, adapters, _changed_paths(args, root)
    )
    if not ctx.deploy and ctx.hosting and not _head_sha(args):
        print(
            "error: a hosting-layer change needs --sha (or --head as a commit id)",
            file=sys.stderr,
        )
        return 2
    report = run_static(ctx)
    _write_ledger(root, report)
    print(json.dumps(report, indent=2))
    if args.post_status:
        _post(args, ctx, report)
    return 0 if report["status"] == "PASS" else 1


def _run_runtime(args: argparse.Namespace, adapters: Adapters) -> int:
    refused = refuse_without_network(args, "runtime")
    if refused is not None:
        return refused
    run = args.run or secrets.token_hex(4)
    if not _RUN_ID.fullmatch(run):
        print(
            "error: --run must be 1 to 23 characters of a-z, 0-9 and -", file=sys.stderr
        )
        return 2
    root = devops.repository(args.repo)
    profile_path = (
        Path(args.profile) if args.profile else root / validate_profile.PROFILE_PATH
    )
    profile = validate_profile.load_profile(profile_path, root)
    paths = _changed_paths(args, root)
    rt = Runtime(args, root, profile_path, profile, adapters, paths, run)
    with _terminable(rt):
        run_runtime(rt)
    report = runtime_report(rt)
    _write_ledger(root, report, "runtime.json")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS" else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="QA gate runner of the Kubernetes flow."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    static = commands.add_parser("static", help="run the static gates G1 to G8")
    static.add_argument("--scope", choices=SCOPES, default="service")
    static.add_argument("--repo", default=".", help="repository root")
    static.add_argument("--profile", help="profile file (default the repo profile)")
    static.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    static.add_argument(
        "--budget", type=int, default=DEFAULT_BUDGET, help="seconds for the whole run"
    )
    static.add_argument("--paths", help="file listing the changed paths")
    static.add_argument("--base", help="base ref of the change")
    static.add_argument("--head", help="head ref of the change")
    static.add_argument("--repo-slug", help="owner/name (default the profile one)")
    static.add_argument("--sha", help="full head commit id")
    static.add_argument("--base-flags", help="flag files of the pull request base")
    static.add_argument("--rules", help="rules file of the flag ladder")
    static.add_argument("--pr-body", help="file with the pull request body")
    static.add_argument("--author", help="login of the pull request author")
    static.add_argument("--diff", help="unified diff of the pull request")
    static.add_argument("--body", help="file with the pull request body (deploy)")
    static.add_argument("--checkout", help="head checkout directory (deploy)")
    static.add_argument("--sizes", help="sizing plan file of the cost row")
    static.add_argument("--catalog", help="component catalog (default the shipped one)")
    static.add_argument("--post-status", action="store_true")
    static.add_argument("--allow-network", action="store_true")
    runtime = commands.add_parser("runtime", help="run R1 to R4 and RS in k3d")
    runtime.add_argument("--repo", default=".", help="repository root")
    runtime.add_argument("--profile", help="profile file (default the repo profile)")
    runtime.add_argument("--run", help="run id of the cluster names and the label")
    runtime.add_argument("--paths", help="file listing the changed paths")
    runtime.add_argument("--base", help="base ref of the change")
    runtime.add_argument("--head", help="head ref of the change")
    runtime.add_argument("--allow-network", action="store_true")
    cond = commands.add_parser(
        "conditional", help="run G7-host, R5, R5-cluster, R6, R7 and DE for a selection"
    )
    cond.add_argument("--selection", required=True, help="component_catalog output")
    cond.add_argument("--repo", default=".", help="repository root")
    cond.add_argument("--profile", help="profile file (default the repo profile)")
    cond.add_argument("--run", help="run id of the cluster names and the label")
    cond.add_argument("--static-ledger", help="static ledger (G7-host, failed rows)")
    cond.add_argument("--base-versions", help="base platform/versions.yaml (R5)")
    cond.add_argument("--head-versions", help="head platform/versions.yaml (R5)")
    cond.add_argument("--diff", help="BASE..HEAD range of platform/versions.yaml (R5)")
    cond.add_argument("--mode", choices=("suc", "image"), default="suc")
    cond.add_argument("--records", help="directory of the unpacked drill records (DE)")
    cond.add_argument("--cluster", help="cluster the drill records name (DE)")
    cond.add_argument("--now", help="head commit date (DE)")
    cond.add_argument("--phase", help="catalog phase P0 to P4 (DE)")
    cond.add_argument("--allow-network", action="store_true")
    report = commands.add_parser("report", help="turn the ledgers into a QA verdict")
    report.add_argument("--repo", default=".", help="repository root")
    report.add_argument("--profile", help="profile file (default the repo profile)")
    report.add_argument("--contract", default=str(result_record.DEFAULT_CONTRACT))
    report.add_argument("--ledger", action="append", help="ledger file (repeatable)")
    report.add_argument("--selection", help="component_catalog output (fail closed)")
    report.add_argument("--paths", help="file listing the changed paths")
    report.add_argument("--base", help="base ref of the change")
    report.add_argument("--head", help="head ref of the change")
    target = report.add_mutually_exclusive_group()
    target.add_argument("--epics", help="epics file that numbers the printed block")
    target.add_argument("--append", help="epics file that receives the fix story")
    return parser


def _describe(error: OSError) -> str:
    """Name the file of an OS error so that the message is actionable."""
    reason = error.strerror or str(error)
    return f"{reason}: {error.filename}" if error.filename else reason


def main(argv: list[str] | None = None, adapters: Adapters | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "report":
            return _guarded_report(args)
        route = {
            "runtime": _run_runtime,
            "conditional": _run_conditional,
        }.get(args.command, _run_static)
        return route(args, adapters or default_adapters())
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}", file=sys.stderr)
        return 2
    except (devops.Invalid, result_record.RecordError, gh.GhError) as error:
        print(redaction.redact(f"error: {error}"), file=sys.stderr)
        return 2
    except OSError as error:
        print(f"error: {_describe(error)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
