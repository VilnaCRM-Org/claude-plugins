#!/usr/bin/env python3
"""Runtime row R5: install and upgrade of each touched add-on (Story 8.16, FR-63).

``plan --selection FILE`` prints the add-ons that R5 runs for, as JSON. FILE is the
output of ``component_catalog.py select``. R5 is chosen by the catalog field ``addons``
and not by a component range: a selected component whose proof holds ``R5`` brings the
``versions.yaml`` keys of its changed pins, or, when only its paths changed, the keys of
its ``addons`` list; the owner of the pin file (C-17) brings none by itself, so a docs
change or a pin-file-only change selects no add-on (FR-45, FR-63).

``run --selection FILE (--base-versions FILE --head-versions FILE | --diff BASE..HEAD)
[--repo DIR] [--profile FILE] [--run ID] [--static-ledger FILE]`` proves every selected
add-on, one at a time, each in a cluster of its own named ``qa-<run>-r5`` (never beside
another run cluster, NFR-19, NFR-27):

1. the previous pin is read from the base ``platform/versions.yaml``, the new pin from
   the head one. A key that is absent from a readable base file is a new add-on; an
   unreadable or empty base file, or a key without a readable pin, is ``failed`` and
   nothing is installed (never a silent fresh install);
2. ``create`` the cluster, ``install`` at the previous pin, wait healthy, ``upgrade`` to
   the new pin, wait healthy again, ``delete`` the cluster. A new add-on is installed
   at its first pin and its upgrade reads ``n/a (new add-on)``.

Every cluster life cycle call is ``devops_k8s.py exec --make-key addon_proof`` with the
variables ``QA_RUN``, ``QA_LABEL`` (``vilna.io/qa-run=<run>``), ``QA_CLUSTER``,
``ADDON``, ``ADDON_STEP`` (``create``, ``install``, ``upgrade`` or ``delete``),
``ADDON_VERSION`` and, on ``delete``, ``QA_DOWN`` (``cluster`` or ``sweep``, as for
``k3d_down``). Health is read with ``devops_k8s.py tool`` (read-only ``kubectl get``
against the ``k3d-*`` context). The add-on is healthy when every Deployment and
StatefulSet has its ready replicas, every CustomResourceDefinition is established and
every Argo CD Application is ``Healthy`` and ``Synced``; a pod in ``CrashLoopBackOff``
fails the step at once. The wait polls every 10 seconds for at most 10 minutes and
inside the 25 minute budget of the add-on.

A row is ``passed``, ``failed`` or ``not run`` with a reason of the closed set of
``qa_gates``: ``timeout`` (a call or the add-on budget ran out), ``no container engine``
and ``upstream gate failed`` (a row of ``--static-ledger`` failed, so nothing starts).
Each ``not run`` row ends the run ``ESCALATED``. The report prints one line per add-on,
for example ``R5-cert-manager: install passed, upgrade passed``, then the JSON; the
ledger is ``target/do-sdlc/qa/r5.json`` with the row ``R5`` and one row per add-on.

On every path (a failure, a timeout, SIGTERM, SIGINT) the cluster is deleted and a
final sweep removes what carries the run label; the clusters, containers, networks and
volumes of the run are then listed and must be none (the cleanup sweep R4). A listing
that is not empty makes the run ``FAILED``.

Exit codes: 0 every row passed (or no add-on is selected), 1 a row failed or did not
run, 2 usage or unreadable input.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import secrets
import shutil
import signal
import subprocess  # nosec B404
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import devops  # noqa: E402
import miniyaml  # noqa: E402
import qa_gates  # noqa: E402
import redaction  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["main", "selected_addons"]

PASSED, FAILED, NOT_RUN = qa_gates.PASSED, qa_gates.FAILED, qa_gates.NOT_RUN
ExecResult = qa_gates.ExecResult
Step = qa_gates.Step
BUDGET_SECONDS = component_catalog.R5_MINUTES * 60
WAIT_SECONDS = 600
POLL_SECONDS = 10
CLEANUP_SECONDS = 300
MAX_CALL_SECONDS = qa_gates.MAX_TIMEOUT
LEDGER_NAME = "r5.json"
MAKE_KEY = "addon_proof"
LIFE_CYCLE = ("create", "install", "upgrade", "delete")
KUBECTL = {
    "health": [
        "kubectl",
        "get",
        "deployments,statefulsets,pods,customresourcedefinitions",
    ]
    + ["-A", "-o", "json"],
    "apps": ["kubectl", "get", "applications.argoproj.io", "-A", "-o", "json"],
}
NO_RESOURCE_TYPE = "doesn't have a resource type"
CRASH = "crash-looping"
_ADDON = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")

Runner = Callable[[str, dict[str, str], int], ExecResult]
Engine = Callable[[], bool]
Leftovers = Callable[[str], list[str]]
Clock = Callable[[], float]
Sleep = Callable[[float], None]


def other_run_clusters(run: str) -> list[str]:
    """List the ``qa-`` k3d clusters of another run on this host (NFR-19, NFR-27)."""
    k3d = shutil.which("k3d")
    if k3d is None:
        return []
    text = "\n".join(qa_gates._listing([k3d, "cluster", "list", "-o", "json"]))  # noqa: SLF001
    entries = json.loads(text or "[]")
    names = [str(e.get("name", "")) for e in entries if isinstance(e, dict)]
    return [n for n in names if n.startswith("qa-") and not n.startswith(f"qa-{run}-")]


class Adapters(NamedTuple):
    """The outside world of the proof; unit tests replace every field."""

    runner: Runner
    engine: Engine = qa_gates.container_engine
    leftovers: Leftovers = qa_gates.list_leftovers
    clock: Clock = time.monotonic
    sleep: Sleep = time.sleep
    foreign: Leftovers = other_run_clusters


class Pins(NamedTuple):
    """The previous and new pin of one add-on, or the reason that none can be read."""

    base: str | None
    head: str
    problem: str


# --- selection ----------------------------------------------------------------------


def _proof_tokens(item: dict[str, Any]) -> set[str]:
    return {token for entry in item.get("proof") or [] for token in str(entry).split()}


def _owned_keys(item: dict[str, Any]) -> set[str]:
    """The ``versions.yaml`` keys one selected component makes R5 run for."""
    pins = item.get("pins") or []
    if pins:
        return {str(pin) for pin in pins}
    if item.get("id") == component_catalog.PINS_COMPONENT:
        return set()
    return {str(key) for key in item.get("addons") or []}


def selected_addons(selection: Any) -> list[str]:
    """Return the add-ons of a ``component_catalog.py select`` output that R5 proves."""
    if not isinstance(selection, dict) or not isinstance(
        selection.get("components"), list
    ):
        raise ValueError("the selection must be the output of component_catalog select")
    names: set[str] = set()
    for item in selection["components"]:
        if "R5" in _proof_tokens(item):
            names |= _owned_keys(item)
    for name in names:
        if not _ADDON.fullmatch(name):
            raise ValueError(f"{name!r} is not a usable add-on name")
    return sorted(names)


# --- pins ---------------------------------------------------------------------------


def _scalar(node: Any) -> str | None:
    if isinstance(node, dict):
        node = node.get("version")
    if isinstance(node, (str, int, float)) and not isinstance(node, bool):
        return str(node) or None
    return None


def _mapping(text: str) -> dict[str, Any] | None:
    """Parse a ``versions.yaml`` text; ``None`` when empty, unreadable or no mapping."""
    try:
        data = miniyaml.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def pins_of(addon: str, base_text: str, head_text: str) -> Pins:
    """Read the previous and the new pin of ``addon`` (FR-63)."""
    head = _mapping(head_text) or {}
    new = _scalar(head.get(addon))
    if new is None:
        return Pins(None, "", "the head versions.yaml has no readable pin")
    old = _mapping(base_text)
    if old is None:
        return Pins(
            None, new, "previous pin missing: the base versions.yaml is unreadable"
        )
    if addon not in old:
        return Pins(None, new, "")
    previous = _scalar(old[addon])
    if previous is None:
        return Pins(None, new, "previous pin missing: the base pin is unreadable")
    return Pins(previous, new, "")


# --- health -------------------------------------------------------------------------


def _ready(item: dict[str, Any]) -> str:
    want = (item.get("spec") or {}).get("replicas", 1)
    have = (item.get("status") or {}).get("readyReplicas", 0)
    return "" if have >= want else f"{have}/{want} ready"


def _established(item: dict[str, Any]) -> str:
    conditions = (item.get("status") or {}).get("conditions") or []
    done = any(
        c.get("type") == "Established" and c.get("status") == "True" for c in conditions
    )
    return "" if done else "not established"


def _application(item: dict[str, Any]) -> str:
    status = item.get("status") or {}
    health = (status.get("health") or {}).get("status")
    sync = (status.get("sync") or {}).get("status")
    return "" if (health, sync) == ("Healthy", "Synced") else f"{health}/{sync}"


def _pod(item: dict[str, Any]) -> str:
    for container in (item.get("status") or {}).get("containerStatuses") or []:
        waiting = (container.get("state") or {}).get("waiting") or {}
        if waiting.get("reason") == "CrashLoopBackOff":
            return f"{CRASH} ({container.get('name')})"
    return ""


JUDGES: dict[str, Callable[[dict[str, Any]], str]] = {
    "Deployment": _ready,
    "StatefulSet": _ready,
    "CustomResourceDefinition": _established,
    "Application": _application,
    "Pod": _pod,
}


def problems(items: list[dict[str, Any]]) -> list[str]:
    """Return ``Kind namespace/name: reason`` for every object that is not healthy."""
    found = []
    for item in items:
        judge = JUDGES.get(str(item.get("kind")))
        reason = judge(item) if judge else ""
        if reason:
            meta = item.get("metadata") or {}
            where = f"{meta.get('namespace', '-')}/{meta.get('name', '?')}"
            found.append(f"{item.get('kind')} {where}: {reason}")
    return found


# --- the run ------------------------------------------------------------------------


class Proof:
    """Inputs, adapters and progress of one R5 run."""

    def __init__(
        self, run: str, adapters: Adapters, selection: list[str], texts: tuple[str, str]
    ) -> None:
        self.run = run
        self.adapters = adapters
        self.addons = selection
        self.base_text, self.head_text = texts
        self.cluster = f"qa-{run}-r5"
        self.rows: list[dict[str, str]] = []
        self.lines: list[str] = []
        self.steps: list[Step] = []
        self.notes: list[str] = []
        self.leftovers: list[str] = []
        self.stopping = False

    def op(
        self,
        gate: str,
        op: str,
        addon: str,
        version: str,
        deadline: float,
        down: str = "",
    ) -> tuple[Step, ExecResult | None]:
        """Run one call of the adapter inside ``deadline`` and classify it."""
        label = f"{MAKE_KEY} {op}" if op in LIFE_CYCLE else f"kubectl {op}"
        left = math.ceil(deadline - self.adapters.clock())
        if left < 1:
            return Step(
                gate, label, NOT_RUN, "timeout", "the add-on budget is spent"
            ), None
        env = {
            "QA_RUN": self.run,
            "QA_LABEL": f"{qa_gates.RUN_LABEL}={self.run}",
            "QA_CLUSTER": self.cluster,
            "ADDON": addon,
            "ADDON_STEP": op,
            "ADDON_VERSION": version,
        }
        if down:
            env["QA_DOWN"] = down
        result = self.adapters.runner(op, env, min(left, MAX_CALL_SECONDS))
        outcome, reason, detail = qa_gates.classify_exec(result)
        return Step(gate, label, outcome, reason, detail), result

    def listing(
        self, gate: str, op: str, addon: str, deadline: float
    ) -> tuple[Step, list[dict[str, Any]]]:
        """Run a ``kubectl get`` of the add-on cluster and return its items."""
        step, result = self.op(gate, op, addon, "", deadline)
        if op == "apps" and step.outcome == FAILED and NO_RESOURCE_TYPE in step.detail:
            return Step(gate, step.label, PASSED, "", ""), []
        if step.outcome != PASSED or result is None:
            return step, []
        try:
            items = json.loads(qa_gates._stdout_of(result))["items"]
            if not isinstance(items, list) or not all(
                isinstance(i, dict) for i in items
            ):
                raise TypeError("items")
        except (ValueError, KeyError, TypeError):
            text = f"{op} output is not a kubectl list"
            return Step(gate, step.label, FAILED, "", text), []
        return step, items

    def snapshot(
        self, gate: str, addon: str, deadline: float
    ) -> tuple[Step, list[dict[str, Any]]]:
        step, items = self.listing(gate, "health", addon, deadline)
        if step.outcome != PASSED:
            return step, []
        apps_step, apps = self.listing(gate, "apps", addon, deadline)
        return (step, items + apps) if apps_step.outcome == PASSED else (apps_step, [])

    def wait(self, gate: str, addon: str, stage: str, deadline: float) -> Step:
        """Poll until the add-on is healthy, crash-loops, or the wait runs out."""
        label = f"wait {stage}"
        limit = min(self.adapters.clock() + WAIT_SECONDS, deadline)
        while True:
            step, items = self.snapshot(gate, addon, deadline)
            if step.outcome != PASSED:
                return Step(gate, label, step.outcome, step.reason, step.detail)
            found = problems(items)
            if not found:
                return Step(gate, label, PASSED, "", "")
            crashing = [text for text in found if CRASH in text]
            if crashing:
                return Step(gate, label, FAILED, "", "; ".join(crashing)[:300])
            if self.adapters.clock() >= limit:
                if limit == deadline:
                    text = "the add-on budget ran out while waiting"
                    return Step(gate, label, NOT_RUN, "timeout", text)
                text = f"not healthy after {WAIT_SECONDS} s: " + "; ".join(found)
                return Step(gate, label, FAILED, "", text[:300])
            self.adapters.sleep(POLL_SECONDS)

    def coexist(self, gate: str) -> Step:
        """No other cluster of the run may exist when this one is created (NFR-19)."""
        left = self.adapters.leftovers(self.run) + self.adapters.foreign(self.run)
        if left:
            text = "a run cluster still exists: " + ", ".join(left)
            return Step(gate, "single cluster", FAILED, "", text[:300])
        return Step(gate, "single cluster", PASSED, "", "")


def _chain(
    proof: Proof, gate: str, addon: str, pins: Pins, deadline: float
) -> list[Step]:
    """Run the proof steps of one add-on until the first one that is not passed."""
    first = pins.base or pins.head
    calls: list[Callable[[], Step]] = [
        lambda: proof.coexist(gate),
        lambda: proof.op(gate, "create", addon, "", deadline)[0],
        lambda: proof.op(gate, "install", addon, first, deadline)[0],
        lambda: proof.wait(gate, addon, "install", deadline),
    ]
    if pins.base is not None:
        calls += [
            lambda: proof.op(gate, "upgrade", addon, pins.head, deadline)[0],
            lambda: proof.wait(gate, addon, "upgrade", deadline),
        ]
    steps: list[Step] = []
    for call in calls:
        steps.append(call())
        if steps[-1].outcome != PASSED:
            return steps
    return steps


def _cleanup(proof: Proof, gate: str, addon: str, down: str) -> Step:
    deadline = proof.adapters.clock() + CLEANUP_SECONDS
    try:
        step, _ = proof.op(gate, "delete", addon, "", deadline, down)
    except Exception as error:  # the sweep must still run
        text = redaction.redact(f"unexpected error: {error}")
        return Step(gate, f"{MAKE_KEY} delete", FAILED, "", text)
    return step


def _summary(addon: str, steps: list[Step], new: bool, cleanup: Step) -> str:
    """The line ``R5-<addon>: ...`` of the steps that the proof ran and its cleanup."""
    line = _chain_summary(addon, steps, new)
    if cleanup.outcome == PASSED:
        return line
    return f"{line}, cleanup failed"


def _chain_summary(addon: str, steps: list[Step], new: bool) -> str:
    bad = next((step for step in steps if step.outcome != PASSED), None)
    if bad is None:
        tail = "upgrade n/a (new add-on)" if new else "upgrade passed"
        return f"R5-{addon}: install passed, {tail}"
    if bad.outcome == NOT_RUN:
        return f"R5-{addon}: not run ({bad.reason})"
    if bad.label == "signal":
        return f"R5-{addon}: failed (ended by a termination signal)"
    if "upgrade" in bad.label:
        return f"R5-{addon}: install passed, upgrade failed"
    return f"R5-{addon}: install failed"


def _prove(proof: Proof, addon: str) -> bool:
    """Prove one add-on and delete its cluster; return True when a signal ended it."""
    gate = f"R5-{addon}"
    pins = pins_of(addon, proof.base_text, proof.head_text)
    if pins.problem:
        proof.steps.append(Step(gate, "pins", FAILED, "", pins.problem))
        proof.rows.append(qa_gates.make_row(gate, FAILED))
        proof.lines.append(f"R5-{addon}: failed ({pins.problem})")
        return False
    deadline = proof.adapters.clock() + BUDGET_SECONDS
    stopped = False
    try:
        steps = _chain(proof, gate, addon, pins, deadline)
    except qa_gates.Terminated:
        stopped, proof.stopping = True, True
        text = "ended by a termination signal"
        steps = [Step(gate, "signal", FAILED, "", text)]
    proof.stopping = True  # a signal during the delete must not lose the row
    done = _cleanup(proof, gate, addon, "cluster")
    proof.stopping = stopped
    proof.steps.extend([*steps, done])
    proof.rows.append(qa_gates._row_of(gate, [*steps, done]))
    proof.lines.append(_summary(addon, steps, pins.base is None, done))
    return stopped


def _sweep(proof: Proof) -> None:
    """The cleanup sweep: delete what carries the run label, then list what is left."""
    step = _cleanup(proof, "R4", "", "sweep")
    proof.steps.append(step)
    try:
        proof.leftovers = proof.adapters.leftovers(proof.run)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        text = redaction.redact(f"cannot list the resources of the run: {error}")
        proof.steps.append(Step("R4", "listing", FAILED, "", text))
        proof.leftovers = ["listing failed"]
    if proof.leftovers:
        text = "left behind: " + ", ".join(proof.leftovers)
        proof.steps.append(Step("R4", "listing", FAILED, "", text[:300]))


def _not_run(proof: Proof, reason: str, note: str) -> None:
    proof.notes.append(note)
    for addon in proof.addons:
        proof.rows.append(qa_gates.make_row(f"R5-{addon}", NOT_RUN, reason))
        proof.lines.append(f"R5-{addon}: not run ({reason})")


def run_proof(proof: Proof, upstream_failed: bool) -> None:
    """Prove every add-on, one cluster at a time, and sweep on every path."""
    if not proof.addons:
        proof.notes.append("R5 is not selected: no add-on is touched")
        return
    if upstream_failed:
        _not_run(
            proof, "upstream gate failed", "a static gate failed; R5 did not start"
        )
        return
    if not proof.adapters.engine():
        _not_run(
            proof, "no container engine", "no container engine answers on this host"
        )
        return
    try:
        for index, addon in enumerate(proof.addons):
            if _prove(proof, addon):
                _skip_rest(proof, proof.addons[index + 1 :])
                break
    finally:
        proof.stopping = True
        _sweep(proof)


def _skip_rest(proof: Proof, rest: list[str]) -> None:
    if rest:
        proof.notes.append(
            "a termination signal ended R5; the other add-ons did not run"
        )
    for addon in rest:
        reason = "upstream gate failed"
        proof.rows.append(qa_gates.make_row(f"R5-{addon}", NOT_RUN, reason))
        proof.lines.append(f"R5-{addon}: not run ({reason})")


def report_of(proof: Proof) -> dict[str, Any]:
    outcome, reason = qa_gates.combine(
        [(r["outcome"], r["reason"]) for r in proof.rows]
    )
    sweep_failed = any(s.gate == "R4" and s.outcome != PASSED for s in proof.steps)
    if proof.leftovers or sweep_failed:
        outcome, reason = FAILED, ""
    head = [qa_gates.make_row("R5", outcome, reason)] if proof.rows else []
    return {
        "scope": "R5",
        "run": proof.run,
        "status": qa_gates._runtime_status(head),
        "rows": head + proof.rows,
        "lines": proof.lines,
        "findings": qa_gates._findings(proof.steps),
        "degrade_notes": proof.notes,
        "cleanup": {"leftovers": proof.leftovers},
    }


# --- the real adapters --------------------------------------------------------------


def make_runner(root: Path, profile: Path, run: str) -> Runner:
    """Return the runner that starts ``devops_k8s.py`` for each call (no shell)."""
    script = Path(__file__).resolve().parent / "devops_k8s.py"

    def call(op: str, env: dict[str, str], timeout: int) -> ExecResult:
        base = [sys.executable, "-I", str(script)]
        common = [
            "--repo",
            str(root),
            "--profile",
            str(profile),
            "--timeout",
            str(timeout),
        ]
        if op in LIFE_CYCLE:
            argv = [*base, "exec", *common, "--make-key", MAKE_KEY]
        else:
            context = f"k3d-{env['QA_CLUSTER']}"
            argv = [*base, "tool", *common, "--context", context, "--", *KUBECTL[op]]
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        logs = qa_gates._inside(root, qa_gates.LOG_DIR)
        log = qa_gates._unused_log(
            logs, f"{run}-R5-{env['ADDON'] or 'sweep'}-{op}-{stamp}"
        )
        full = {**os.environ, **env}
        return qa_gates.launch_call(argv, full, log, timeout + qa_gates.GRACE_SECONDS)

    return call


@contextlib.contextmanager
def _terminable(proof: Proof) -> Iterator[None]:
    """Turn SIGTERM and SIGINT into ``Terminated`` once; later ones are ignored."""

    def stop(signum: int, frame: Any) -> None:
        if proof.stopping:
            return
        proof.stopping = True
        raise qa_gates.Terminated(signum)

    names = (signal.SIGTERM, signal.SIGINT)
    previous = {name: signal.signal(name, stop) for name in names}
    try:
        yield
    finally:
        for name, handler in previous.items():
            signal.signal(name, handler)


# --- command line -------------------------------------------------------------------


def _load_selection(path: str) -> list[str]:
    return selected_addons(json.loads(Path(path).read_text(encoding="utf-8")))


def _versions(args: argparse.Namespace, root: Path) -> tuple[str, str]:
    if args.diff:
        base, head = component_catalog.diff_sides(args.diff)
        return (
            component_catalog._git_versions(str(root), base),
            component_catalog._git_versions(str(root), head),
        )
    if not (args.base_versions and args.head_versions):
        raise ValueError("give --diff, or --base-versions and --head-versions together")
    read = component_catalog._read_text
    return read(args.base_versions), read(args.head_versions)


def _upstream_failed(path: str | None) -> bool:
    if not path:
        return False
    rows, _ = qa_gates._read_rows([Path(path)])
    return any(row["outcome"] == FAILED for row in rows.values())


def _cmd_plan(args: argparse.Namespace, adapters: Adapters | None) -> int:
    print(json.dumps({"addons": _load_selection(args.selection)}, indent=2))
    return 0


def _cmd_run(args: argparse.Namespace, adapters: Adapters | None) -> int:
    run = args.run or secrets.token_hex(4)
    if not qa_gates._RUN_ID.fullmatch(run):
        raise ValueError("--run must be 1 to 23 characters of a-z, 0-9 and -")
    root = devops.repository(args.repo)
    profile = (
        Path(args.profile) if args.profile else root / validate_profile.PROFILE_PATH
    )
    addons = _load_selection(args.selection)
    texts = _versions(args, root)
    failed = _upstream_failed(args.static_ledger)
    use = adapters or Adapters(make_runner(root, profile, run))
    proof = Proof(run, use, addons, texts)
    with _terminable(proof):
        run_proof(proof, failed)
    report = report_of(proof)
    qa_gates._write_ledger(root, report, LEDGER_NAME)
    for line in report["lines"]:
        print(line)
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS" else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="R5: install and upgrade per add-on.")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="print the add-ons R5 runs for")
    plan.add_argument(
        "--selection", required=True, help="component_catalog select output"
    )
    plan.set_defaults(func=_cmd_plan)
    run = commands.add_parser("run", help="install and upgrade each selected add-on")
    run.add_argument(
        "--selection", required=True, help="component_catalog select output"
    )
    run.add_argument("--diff", help="a git range BASE..HEAD")
    run.add_argument("--base-versions", help="base platform/versions.yaml")
    run.add_argument("--head-versions", help="head platform/versions.yaml")
    run.add_argument("--repo", default=".", help="repository root")
    run.add_argument("--profile", help="profile file (default the repo profile)")
    run.add_argument("--run", help="run id of the cluster name and the label")
    run.add_argument("--static-ledger", help="static ledger; a failed row stops R5")
    run.set_defaults(func=_cmd_run)
    return parser


def main(argv: list[str] | None = None, adapters: Adapters | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.func(args, adapters))
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}", file=sys.stderr)
        return 2
    except (
        devops.Invalid,
        qa_gates.LedgerError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        print(redaction.redact(f"error: {error}"), file=sys.stderr)
        return 2
    except OSError as error:
        print(f"error: {qa_gates._describe(error)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
