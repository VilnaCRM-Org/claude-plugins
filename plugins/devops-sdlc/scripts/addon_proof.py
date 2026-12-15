#!/usr/bin/env python3
"""Runtime row R5: install and upgrade of each touched add-on (Story 8.16, FR-63).

``plan --selection FILE`` prints the add-ons that R5 runs for, as JSON. FILE is the
output of ``component_catalog.py select``. R5 is chosen by the catalog field ``addons``
and not by a component range: a selected component whose proof holds ``R5`` brings the
``versions.yaml`` keys of its changed pins, or, when only its paths changed, the keys of
its ``addons`` list; the owner of the pin file (C-17) brings none by itself, so a docs
change or a pin-file-only change selects no add-on (FR-45, FR-63).

``run --selection FILE (--base-versions FILE --head-versions FILE | --diff BASE..HEAD)
[--repo DIR] [--profile FILE] [--run ID] [--static-ledger FILE] --allow-network``
(required: ``run`` creates clusters and exits 2 without it, NFR-13) proves every
selected add-on, one at a time, each in a cluster of its own named ``qa-<run>-r5``
(never beside another run cluster, NFR-19, NFR-27):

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
every Argo CD Application is ``Healthy`` and ``Synced``. Every add-on runs in a fresh
cluster of its own, so the objects that count are all those that the cluster does not
ship itself: the k3s workloads of ``kube-system`` (coredns, local-path-provisioner,
metrics-server, traefik, svclb, helm-install) and the CustomResourceDefinitions of the
k3s groups are left out. Any other object counts, also one in ``kube-system``, so a
controller that an add-on installs there is judged. A plugin add-on is judged by the
controller that hosts it, and a CustomResourceDefinition is judged whatever its API
group. An empty set is not healthy, except for an add-on without a resource footprint
(``vilna-platform``). A pod in ``CrashLoopBackOff`` fails the step at once. The wait
polls every 10 seconds for at most 10 minutes and inside the 25 minute budget of the
add-on.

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

``cluster --selection FILE [--mode suc|image] [--repo DIR] [--profile FILE]
[--run ID] [--static-ledger FILE] --allow-network`` (required, as for ``run``: it
creates a cluster and exits 2 without it, NFR-13) is the row ``R5-cluster`` (Story 8.17,
FR-63). It runs only when a selected component holds the proof ``R5-cluster``
(C-05, C-07, C-08).
One three-server k3d cluster ``qa-<run>-r5c`` takes an etcd snapshot, restores it and
runs a one-minor upgrade one server at a time. Every step is ``make.addon_proof`` with
``ADDON=cluster``, ``ADDON_STEP`` (``create``, ``snapshot``, ``restore``, ``upgrade``,
``state``, ``delete``), ``CLUSTER_MODE`` (``suc``: system-upgrade-controller applies the
Plan; ``image``: the node image is replaced; identical pass rules, ADR-56) and, on
``upgrade``, ``CLUSTER_SERVER``. After each step the cluster must hold three Ready
nodes and exactly one etcd leader; the ``state`` step prints
``{"leaders": [...], "memory_gb": N}``. A server that goes not-ready fails the row
after the 10 minute wait. The ledger is ``r5-cluster.json``; the budget is 40 minutes.

``measure --ledger FILE [--ledger FILE ...] [--profile FILE]`` reads the ``timings``
that ``run`` and ``cluster`` (and the other runtime proofs) write into their ledgers
and prints the seconds of each step and row, the total against
``quality.max_qa_minutes`` (150 by default), R7 against its 12 minute budget and the
runner-fit rule of the three-server cluster (peak memory at most 12 GB, Ready within
300 s, at most one etcd leader change; AS-5, ADR-56). It exits 1 above any limit. It
only prints: Story 8.53 writes the figures to ``docs/testing/epic-8-measurements.md``
(NFR-27, NFR-34).

Exit codes: 0 every row passed (or no add-on is selected), 1 a row failed, 2 usage or
unreadable input, 3 a row did not run (status ESCALATED).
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
from typing import Any, NamedTuple, TypeGuard

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import devops  # noqa: E402
import miniyaml  # noqa: E402
import qa_gates  # noqa: E402
import redaction  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["cluster_selected", "main", "selected_addons"]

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
LIFE_CYCLE = ("create", "install", "upgrade", "delete", "snapshot", "restore", "state")
CLUSTER_ROW = "R5-cluster"
CLUSTER_ADDON = "cluster"
CLUSTER_LEDGER = "r5-cluster.json"
CLUSTER_BUDGET_SECONDS = component_catalog.FIXED_MINUTES[CLUSTER_ROW] * 60
R7_BUDGET_SECONDS = component_catalog.FIXED_MINUTES["R7"] * 60
SERVERS = ("server-0", "server-1", "server-2")
MODES = ("suc", "image")
DEFAULT_MODE = "suc"
FIT_MEMORY_GB = 12  # AS-5: the peak memory of a job on the hosted runner
FIT_READY_SECONDS = 300
FIT_LEADER_CHANGES = 1
EXIT_NOT_RUN = 3
KUBECTL = {
    "health": [
        "kubectl",
        "get",
        "deployments,statefulsets,pods,customresourcedefinitions",
    ]
    + ["-A", "-o", "json"],
    "apps": ["kubectl", "get", "applications.argoproj.io", "-A", "-o", "json"],
    "nodes": ["kubectl", "get", "nodes", "-o", "json"],
}
NO_RESOURCE_TYPE = "doesn't have a resource type"
CRASH = "crash-looping"
NO_ADDON_RESOURCES = "no resource of the add-on exists yet"
PLATFORM_NAMESPACES = ("kube-system", "kube-public", "kube-node-lease", "default")
K3S_WORKLOADS = (
    "coredns",
    "local-path-provisioner",
    "metrics-server",
    "traefik",
    "svclb",
    "helm-install",
)
PLATFORM_CRD_SUFFIXES = (
    ".k3s.cattle.io",
    ".helm.cattle.io",
    ".traefik.io",
    ".traefik.containo.us",
)
NO_FOOTPRINT = ("vilna-platform",)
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


def _node(item: dict[str, Any]) -> str:
    conditions = (item.get("status") or {}).get("conditions") or []
    ready = any(
        c.get("type") == "Ready" and c.get("status") == "True" for c in conditions
    )
    return "" if ready else "not ready"


def _node_count(item: dict[str, Any]) -> str:
    have = item.get("have")
    return "" if have == len(SERVERS) else f"{have}/{len(SERVERS)} nodes"


def _etcd(item: dict[str, Any]) -> str:
    leaders = item.get("leaders") or []
    return "" if len(leaders) == 1 else f"{len(leaders)} etcd leaders"


JUDGES: dict[str, Callable[[dict[str, Any]], str]] = {
    "Node": _node,
    "NodeCount": _node_count,
    "EtcdState": _etcd,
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


def _is_platform(item: dict[str, Any]) -> bool:
    """True for an object that the cluster itself ships, not an add-on."""
    meta = item.get("metadata") or {}
    if item.get("kind") == "CustomResourceDefinition":
        return str(meta.get("name", "")).endswith(PLATFORM_CRD_SUFFIXES)
    if str(meta.get("namespace", "")) not in PLATFORM_NAMESPACES:
        return False
    name = str(meta.get("name", ""))
    return any(name == own or name.startswith(own + "-") for own in K3S_WORKLOADS)


def scoped(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop what the fresh cluster already ships; the rest belongs to the add-on."""
    return [item for item in items if not _is_platform(item)]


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
        self.timings: list[tuple[str, str, float]] = []
        self.stopping = False

    def record(self, gate: str, label: str, start: float) -> None:
        """Keep the seconds that the step ``label`` of ``gate`` took since ``start``."""
        self.timings.append((gate, label, self.adapters.clock() - start))

    def timed(self, gate: str, call: Callable[[], Step]) -> Step:
        start = self.adapters.clock()
        step = call()
        self.record(gate, step.label, start)
        return step

    def op(
        self,
        gate: str,
        op: str,
        addon: str,
        version: str,
        deadline: float,
        down: str = "",
        extra: dict[str, str] | None = None,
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
        env.update(extra or {})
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

    def found_problems(self, addon: str, items: list[dict[str, Any]]) -> list[str]:
        """The problems of one snapshot of the add-on, empty when it is healthy."""
        if addon != CLUSTER_ADDON:
            items = scoped(items)
        empty = not items and addon not in NO_FOOTPRINT and addon != CLUSTER_ADDON
        return problems(items) or ([NO_ADDON_RESOURCES] if empty else [])

    def wait(self, gate: str, addon: str, stage: str, deadline: float) -> Step:
        """Poll until the add-on is healthy, crash-loops, or the wait runs out."""
        label = f"wait {stage}"
        limit = min(self.adapters.clock() + WAIT_SECONDS, deadline)
        while True:
            step, items = self.snapshot(gate, addon, deadline)
            if step.outcome != PASSED:
                return Step(gate, label, step.outcome, step.reason, step.detail)
            found = self.found_problems(addon, items)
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
        steps.append(proof.timed(gate, call))
        if steps[-1].outcome != PASSED:
            return steps
    return steps


def _cleanup(proof: Proof, gate: str, addon: str, down: str) -> Step:
    start = proof.adapters.clock()
    deadline = start + CLEANUP_SECONDS
    try:
        step, _ = proof.op(gate, "delete", addon, "", deadline, down)
    except Exception as error:  # the sweep must still run
        text = redaction.redact(f"unexpected error: {error}")
        step = Step(gate, f"{MAKE_KEY} delete", FAILED, "", text)
    proof.record(gate, step.label, start)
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
    steps, done, stopped = _guarded(
        proof, gate, addon, lambda: _chain(proof, gate, addon, pins, deadline)
    )
    proof.lines.append(_summary(addon, steps, pins.base is None, done))
    return stopped


def _guarded(
    proof: Proof, gate: str, addon: str, chain: Callable[[], list[Step]]
) -> tuple[list[Step], Step, bool]:
    """Run ``chain``, then always delete the cluster; a signal ends it as ``failed``."""
    stopped = False
    try:
        steps = chain()
    except qa_gates.Terminated:
        stopped, proof.stopping = True, True
        text = "ended by a termination signal"
        steps = [Step(gate, "signal", FAILED, "", text)]
    proof.stopping = True  # a signal during the delete must not lose the row
    done = _cleanup(proof, gate, addon, "cluster")
    proof.stopping = stopped
    proof.steps.extend([*steps, done])
    proof.rows.append(qa_gates._row_of(gate, [*steps, done]))
    return steps, done, stopped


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
        "timings": timings_of(proof.timings),
    }


def timings_of(timings: list[tuple[str, str, float]]) -> dict[str, Any]:
    """The seconds of each step and, summed by gate, of each row (NFR-27)."""
    rows: dict[str, float] = {}
    steps = []
    for gate, label, seconds in timings:
        rows[gate] = round(rows.get(gate, 0.0) + seconds, 1)
        steps.append({"row": gate, "step": label, "seconds": round(seconds, 1)})
    return {"steps": steps, "rows": rows}


# --- R5-cluster ---------------------------------------------------------------------


def cluster_selected(selection: Any) -> bool:
    """True when a selected component holds the proof ``R5-cluster``."""
    if not isinstance(selection, dict) or not isinstance(
        selection.get("components"), list
    ):
        raise ValueError("the selection must be the output of component_catalog select")
    return any(CLUSTER_ROW in _proof_tokens(item) for item in selection["components"])


class ClusterProof(Proof):
    """Inputs, adapters and progress of one ``R5-cluster`` run."""

    def __init__(self, run: str, adapters: Adapters, mode: str) -> None:
        super().__init__(run, adapters, [], ("", ""))
        self.cluster = f"qa-{run}-r5c"
        self.mode = mode
        self.leader = ""
        self.reading = ""
        self.leader_changes = 0
        self.peak_memory_gb = 0.0
        self.ready_seconds: float | None = None

    def snapshot(
        self, gate: str, addon: str, deadline: float
    ) -> tuple[Step, list[dict[str, Any]]]:
        """Nodes of the cluster plus its etcd state; the wait judges both."""
        step, nodes = self.listing(gate, "nodes", addon, deadline)
        if step.outcome != PASSED:
            return step, []
        state, result = self.op(
            gate, "state", addon, "", deadline, extra=self.variables()
        )
        if state.outcome != PASSED or result is None:
            return state, []
        try:
            data = json.loads(qa_gates._stdout_of(result))
            leaders = [str(name) for name in data["leaders"]]
            memory = float(data["memory_gb"])
            if not math.isfinite(memory):
                raise ValueError("memory_gb")
        except (ValueError, KeyError, TypeError):
            text = "state output is not {leaders, memory_gb} JSON"
            return Step(gate, state.label, FAILED, "", text), []
        self.note(leaders, memory)
        extra = [{"kind": "NodeCount", "have": len(nodes)}]
        return step, nodes + extra + [{"kind": "EtcdState", "leaders": leaders}]

    def variables(self, server: str = "") -> dict[str, str]:
        found = {"CLUSTER_MODE": self.mode}
        if server:
            found["CLUSTER_SERVER"] = server
        return found

    def note(self, leaders: list[str], memory: float) -> None:
        """Keep the peak memory and the latest single-leader reading of a poll."""
        self.peak_memory_gb = max(self.peak_memory_gb, memory)
        if len(leaders) == 1:
            self.reading = leaders[0]

    def settle(self) -> None:
        """Count a leader change only at the settled reading after a step."""
        if self.reading:
            if self.leader and self.reading != self.leader:
                self.leader_changes += 1
            self.leader = self.reading

    def fit(self) -> dict[str, Any]:
        return {
            "peak_memory_gb": round(self.peak_memory_gb, 2),
            "ready_seconds": self.ready_seconds,
            "leader_changes": self.leader_changes,
        }


def _cluster_chain(proof: ClusterProof, deadline: float) -> list[Step]:
    """Create, snapshot, restore, then upgrade one server at a time, checking each."""
    gate = CLUSTER_ROW
    add = CLUSTER_ADDON
    ready = proof.adapters.clock()

    def act(op: str, server: str = "") -> Callable[[], Step]:
        extra = proof.variables(server)
        return lambda: proof.op(gate, op, add, "", deadline, extra=extra)[0]

    def check(stage: str) -> Callable[[], Step]:
        def run() -> Step:
            step = proof.wait(gate, add, stage, deadline)
            if step.outcome == PASSED:
                proof.settle()
            return step

        return run

    calls = [
        lambda: proof.coexist(gate),
        act("create"),
        check("create"),
        act("snapshot"),
        check("snapshot"),
        act("restore"),
        check("restore"),
    ]
    for server in SERVERS:
        calls += [act("upgrade", server), check(f"upgrade {server}")]
    steps: list[Step] = []
    for index, call in enumerate(calls):
        steps.append(proof.timed(gate, call))
        if steps[-1].outcome != PASSED:
            return steps
        if index == 2:  # the first Ready after create is the Ready time of the rule
            proof.ready_seconds = round(proof.adapters.clock() - ready, 1)
    return steps


def _cluster_line(steps: list[Step], cleanup: Step, mode: str) -> str:
    bad = next((step for step in steps if step.outcome != PASSED), None)
    if bad is None:
        line = (
            f"{CLUSTER_ROW}: snapshot passed, restore passed, upgrade passed ({mode})"
        )
    elif bad.outcome == NOT_RUN:
        line = f"{CLUSTER_ROW}: not run ({bad.reason})"
    elif bad.label == "signal":
        line = f"{CLUSTER_ROW}: failed (ended by a termination signal)"
    else:
        line = f"{CLUSTER_ROW}: failed at {bad.label}"
    return line if cleanup.outcome == PASSED else f"{line}, cleanup failed"


def run_cluster(proof: ClusterProof, selected: bool, upstream_failed: bool) -> None:
    """Prove the three-server cluster once and sweep on every path."""
    if not selected:
        proof.notes.append(
            "R5-cluster is not selected: C-05, C-07 and C-08 are untouched"
        )
        proof.lines.append(f"{CLUSTER_ROW}: not run (not applicable)")
        return
    reason = ""
    if upstream_failed:
        reason, note = (
            "upstream gate failed",
            "a static gate failed; R5-cluster did not start",
        )
    elif not proof.adapters.engine():
        reason, note = "no container engine", "no container engine answers on this host"
    if reason:
        proof.notes.append(note)
        proof.rows.append(qa_gates.make_row(CLUSTER_ROW, NOT_RUN, reason))
        proof.lines.append(f"{CLUSTER_ROW}: not run ({reason})")
        return
    try:
        deadline = proof.adapters.clock() + CLUSTER_BUDGET_SECONDS
        steps, done, _ = _guarded(
            proof,
            CLUSTER_ROW,
            CLUSTER_ADDON,
            lambda: _cluster_chain(proof, deadline),
        )
        proof.lines.append(_cluster_line(steps, done, proof.mode))
    finally:
        proof.stopping = True
        _sweep(proof)


def cluster_report_of(proof: ClusterProof) -> dict[str, Any]:
    sweep_failed = any(s.gate == "R4" and s.outcome != PASSED for s in proof.steps)
    rows = proof.rows
    if proof.leftovers or sweep_failed:
        rows = [qa_gates.make_row(CLUSTER_ROW, FAILED)]
    return {
        "scope": CLUSTER_ROW,
        "run": proof.run,
        "mode": proof.mode,
        "status": qa_gates._runtime_status(rows),
        "rows": rows,
        "lines": proof.lines,
        "findings": qa_gates._findings(proof.steps),
        "degrade_notes": proof.notes,
        "cleanup": {"leftovers": proof.leftovers},
        "timings": timings_of(proof.timings),
        "fit": proof.fit() if proof.ready_seconds is not None else None,
    }


# --- measure ------------------------------------------------------------------------


def exit_code(status: str) -> int:
    """0 passed, 1 failed, 3 not run (ESCALATED), the runtime proof contract."""
    return {"PASS": 0, "FAILED": 1}.get(status, EXIT_NOT_RUN)


def _finite(value: Any) -> TypeGuard[int | float]:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


def _number(value: Any, what: str) -> float:
    if not _finite(value) or value < 0:
        raise ValueError(f"{what} must be a number of seconds, got {value!r}")
    return float(value)


def _ledger_timings(path: str) -> tuple[list[dict[str, Any]], dict[str, Any], Any]:
    """Read the steps, the rows and the ``fit`` of one runtime ledger."""
    ledger = json.loads(Path(path).read_text(encoding="utf-8"))
    timings = ledger.get("timings") if isinstance(ledger, dict) else None
    if not isinstance(timings, dict) or not isinstance(timings.get("steps"), list):
        raise ValueError(f"{path} has no timings: it is not a runtime ledger")
    if not isinstance(timings.get("rows"), dict):
        raise ValueError(f"{path} has no timings of its rows")
    steps = []
    for entry in timings["steps"]:
        if not isinstance(entry, dict):
            raise ValueError(f"{path} has a timing step that is not a mapping")
        steps.append(
            {
                "row": str(entry.get("row")),
                "step": str(entry.get("step")),
                "seconds": _number(entry.get("seconds"), f"{path}: step seconds"),
            }
        )
    rows = {
        str(name): _number(seconds, f"{path}: row {name}")
        for name, seconds in timings["rows"].items()
    }
    return steps, rows, ledger.get("fit")


def read_timings(paths: list[str]) -> dict[str, Any]:
    """Merge the ``timings`` (and the ``fit`` of the cluster proof) of the ledgers."""
    steps: list[dict[str, Any]] = []
    rows: dict[str, float] = {}
    fit: dict[str, Any] | None = None
    seen: set[Path] = set()
    for path in paths:
        where = Path(path).resolve()
        if where in seen:
            raise ValueError(f"{path} is given twice: its rows would be counted twice")
        seen.add(where)
        found_steps, found_rows, found_fit = _ledger_timings(path)
        steps.extend(found_steps)
        for name, seconds in found_rows.items():
            rows[name] = rows.get(name, 0.0) + seconds
        if isinstance(found_fit, dict):
            fit = found_fit
    return {"steps": steps, "rows": rows, "fit": fit}


def _fit_over(fit: dict[str, Any]) -> list[str]:
    over = []
    memory = fit.get("peak_memory_gb")
    if not _finite(memory) or memory > FIT_MEMORY_GB:
        over.append(f"peak memory {memory} GB is above {FIT_MEMORY_GB} GB")
    ready = fit.get("ready_seconds")
    if not _finite(ready) or ready > FIT_READY_SECONDS:
        over.append(
            "Ready time is not a number"
            if not _finite(ready)
            else f"Ready time {ready} s is above {FIT_READY_SECONDS} s"
        )
    changes = fit.get("leader_changes")
    if not isinstance(changes, int) or changes > FIT_LEADER_CHANGES:
        over.append(f"{changes} etcd leader changes are above {FIT_LEADER_CHANGES}")
    return over


def measure(data: dict[str, Any], limit_minutes: int) -> dict[str, Any]:
    """Compare the measured seconds with the run limit, R7 and the runner-fit rule."""
    total = round(sum(data["rows"].values()), 1)
    over = []
    if total > limit_minutes * 60:
        over.append(f"total {total} s is above max_qa_minutes {limit_minutes}")
    r7 = data["rows"].get("R7")
    if r7 is not None and r7 > R7_BUDGET_SECONDS:
        over.append(f"R7 {r7} s is above its {R7_BUDGET_SECONDS // 60} minute budget")
    if data["fit"] is not None:
        over += _fit_over(data["fit"])
    return {
        "steps": data["steps"],
        "rows": data["rows"],
        "total_seconds": total,
        "limit_seconds": limit_minutes * 60,
        "r7_seconds": r7,
        "r7_limit_seconds": R7_BUDGET_SECONDS,
        "fit": data["fit"],
        "over": over,
    }


def _measure_lines(result: dict[str, Any]) -> list[str]:
    lines = [
        f"{entry['row']} / {entry['step']}: {entry['seconds']} s"
        for entry in result["steps"]
    ]
    lines += [f"row {name}: {sec} s" for name, sec in result["rows"].items()]
    lines.append(f"total: {result['total_seconds']} s of {result['limit_seconds']} s")
    r7 = result["r7_seconds"]
    r7_text = "not measured" if r7 is None else f"{r7} s"
    lines.append(f"R7: {r7_text} of {result['r7_limit_seconds']} s")
    if result["fit"] is not None:
        lines.append("runner fit: " + json.dumps(result["fit"], sort_keys=True))
    lines += [f"OVER: {text}" for text in result["over"]]
    return lines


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
            "--allow-network",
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
    refused = qa_gates.refuse_without_network(args, args.command)
    if refused is not None:
        return refused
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
    return exit_code(report["status"])


def _cmd_cluster(args: argparse.Namespace, adapters: Adapters | None) -> int:
    refused = qa_gates.refuse_without_network(args, args.command)
    if refused is not None:
        return refused
    run = args.run or secrets.token_hex(4)
    if not qa_gates._RUN_ID.fullmatch(run):
        raise ValueError("--run must be 1 to 23 characters of a-z, 0-9 and -")
    root = devops.repository(args.repo)
    profile = (
        Path(args.profile) if args.profile else root / validate_profile.PROFILE_PATH
    )
    selection = json.loads(Path(args.selection).read_text(encoding="utf-8"))
    selected = cluster_selected(selection)
    failed = _upstream_failed(args.static_ledger)
    use = adapters or Adapters(make_runner(root, profile, run))
    proof = ClusterProof(run, use, args.mode)
    with _terminable(proof):
        run_cluster(proof, selected, failed)
    report = cluster_report_of(proof)
    qa_gates._write_ledger(root, report, CLUSTER_LEDGER)
    for line in report["lines"]:
        print(line)
    print(json.dumps(report, indent=2))
    return exit_code(report["status"])


def host_resources() -> tuple[int, float]:
    """The vCPU count and the total memory in GB of the machine that runs the proof."""
    memory = 0.0
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("MemTotal:"):
                memory = int(line.split()[1]) / 1048576
    return os.cpu_count() or 0, memory


def runner_fit(
    runner: Any, host: tuple[int, float], peak_gb: float
) -> tuple[list[str], list[str]]:
    """Compare the host and the peak memory with the declared runner."""
    if not isinstance(runner, dict) or not all(
        isinstance(runner.get(key), int | float)
        and not isinstance(runner.get(key), bool)
        for key in ("vcpu", "memory_gb")
    ):
        return [], ["runner.vcpu and runner.memory_gb are not declared in the profile"]
    vcpu, memory = host
    want_cpu, want_mem = runner["vcpu"], runner["memory_gb"]
    lines = [
        f"runner: {vcpu} vCPU, {memory:.1f} GB; "
        f"declared {want_cpu} vCPU, {want_mem} GB",
        f"peak memory of the job: {peak_gb:.1f} GB (rule: at most {FIT_MEMORY_GB} GB)",
    ]
    over = []
    if vcpu < want_cpu or memory < want_mem - 1 or peak_gb > FIT_MEMORY_GB:
        over.append(
            "the hosted runner does not fit the declared "
            "runner.vcpu and runner.memory_gb"
        )
    return lines, over


def _peak_gb(path: str) -> float:
    """The peak of the used-memory samples (kB, one per line) in GB."""
    text = Path(path).read_text(encoding="utf-8")
    return max((int(v) for v in text.split()), default=0) / 1048576


def _cmd_measure(args: argparse.Namespace, adapters: Adapters | None) -> int:
    limit = component_catalog._read_profile(args.profile).max_minutes
    result = measure(
        read_timings(args.ledger), limit or component_catalog.DEFAULT_MAX_QA_MINUTES
    )
    lines = _measure_lines(result)
    if args.mem_file:
        text = Path(args.profile).read_text(encoding="utf-8") if args.profile else ""
        runner = miniyaml.loads(text).get("runner") if text else None
        extra, over = runner_fit(runner, host_resources(), _peak_gb(args.mem_file))
        lines += extra + [f"OVER: {reason}" for reason in over]
        result["over"] = [*result["over"], *over]
    for line in lines:
        print(line)
    print(json.dumps(result, indent=2))
    return 1 if result["over"] else 0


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
    run.add_argument("--allow-network", action="store_true")
    run.set_defaults(func=_cmd_run)
    cluster = commands.add_parser("cluster", help="R5-cluster: three-server proof")
    cluster.add_argument(
        "--selection", required=True, help="component_catalog select output"
    )
    cluster.add_argument("--mode", choices=MODES, default=DEFAULT_MODE)
    cluster.add_argument("--repo", default=".", help="repository root")
    cluster.add_argument("--profile", help="profile file (default the repo profile)")
    cluster.add_argument("--run", help="run id of the cluster name and the label")
    cluster.add_argument("--static-ledger", help="static ledger; a failed row stops it")
    cluster.add_argument("--allow-network", action="store_true")
    cluster.set_defaults(func=_cmd_cluster)
    gauge = commands.add_parser(
        "measure", help="print the seconds of each step and row"
    )
    gauge.add_argument(
        "--ledger", action="append", required=True, help="runtime ledger"
    )
    gauge.add_argument("--profile", help="profile file with quality.max_qa_minutes")
    gauge.add_argument(
        "--mem-file",
        help="used-memory samples in kB, one per line: compares the job with runner.*",
    )
    gauge.set_defaults(func=_cmd_measure)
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
