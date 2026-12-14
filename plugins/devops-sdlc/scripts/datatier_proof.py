#!/usr/bin/env python3
"""Runtime row R6: the data tier in k3d with a local S3 store (Story 8.18, FR-64).

``plan --selection FILE`` prints the proofs that R6 runs for, as JSON. FILE is the
output of ``component_catalog.py select``. R6 runs one proof per touched component and
never all five (FR-64): C-29 (CloudNativePG cluster ``pg``) runs ``failover`` and
``pitr``; C-30 (the PgBouncer Pooler) runs ``pooler`` and ``failover``; C-31
(pgBackRest plugin to R2) runs ``pitr``; C-32 (Kafka) runs ``kafka``; C-33 (Valkey)
runs ``valkey``.

``run --selection FILE [--repo DIR] [--profile FILE] [--run ID] [--static-ledger FILE]
--allow-network`` (the flag is required: ``run`` creates a cluster and pulls images, and
exits 2 without it, NFR-13) creates one cluster ``qa-<run>-r6`` (three agents and an
in-cluster SeaweedFS S3 store as the stand-in of R2), runs the selected proofs one after
the other and deletes the cluster on every path (a failure, a timeout, SIGTERM, SIGINT),
then sweeps what carries the run label and lists what is left, which must be none (the
cleanup sweep R4). Every call is ``devops_k8s.py exec --make-key datatier_proof`` with
the variables ``QA_RUN``, ``QA_LABEL``, ``QA_CLUSTER``, ``DATATIER_STEP`` (``create``,
``prove`` or ``delete``), ``DATATIER_PROOF`` and, on ``delete``, ``QA_DOWN``
(``cluster`` or ``sweep``). The ``prove`` step prints one JSON record; this module
judges it and names each finding:

* ``failover``: ``{"instances", "synchronous", "promoted", "committed",
  "survivors"}``. A synchronous standby is promoted and every committed row
  survives. Findings: ``asynchronous-standby``, ``standby-not-promoted``,
  ``committed-row-lost``, ``no-committed-rows``. With ``instances`` of 1 (a
  test-environment single-instance spec) the proof records ``n/a (single
  instance)``.
* ``pitr``: ``{"expected", "restored"}``. The restored cluster holds exactly the
  rows up to the target. Findings: ``row-after-target``, ``row-duplicated``,
  ``row-missing``, ``no-rows-before-target``.
* ``kafka``: ``{"min_isr", "acks", "sent", "consumed"}``. A rolling restart with min
  ISR 2 and ``acks=all`` loses and duplicates no message. Findings:
  ``min-isr-below-2``, ``acks-not-all``, ``message-lost``, ``message-not-sent``,
  ``message-duplicated``, ``no-messages``.
* ``valkey``: ``{"targets": [{"name", "method", "replicas", "written",
  "on_replica"}]}`` for ``valkey`` (the Sentinel failover) and ``valkey-history``
  (the scripted promotion). The replica holds the written keys. Findings:
  ``target-missing``, ``method-mismatch``, ``no-replica``, ``key-missing``,
  ``no-keys``.
* ``pooler``: ``{"instances", "via_pooler", "queries_ok"}``. Findings:
  ``no-pooler``, ``bypassed-pooler``, ``query-failed``.

An output that is not that record is ``malformed-output`` and fails the proof (fail
closed, NFR-28). The row R6 is ``passed``, ``failed`` or ``not run`` with a reason of
the closed set of ``qa_gates``. It is ``not run (not applicable)`` only when none of
C-29 to C-33 is touched, and that row never ends a run; any other ``not run`` ends it
``ESCALATED``.

R6 proves the specs and the procedures. It does not prove the Contabo disks or the
real R2: the drill record (Story 8.13, row DE) is the proof for the hosted target
(FR-66). The report and the last printed line before the JSON say so.

Exit codes: 0 the row passed or is not applicable, 1 a proof failed, 2 usage,
unreadable input or ``run`` without ``--allow-network``, 3 not run (the first printed
line names the reason).
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess  # nosec B404
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import addon_proof  # noqa: E402
import component_catalog  # noqa: E402
import devops  # noqa: E402
import qa_gates  # noqa: E402
import redaction  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["main", "selected_proofs"]

PASSED, FAILED, NOT_RUN = qa_gates.PASSED, qa_gates.FAILED, qa_gates.NOT_RUN
ExecResult = qa_gates.ExecResult
Step = qa_gates.Step
Adapters = addon_proof.Adapters
Runner = addon_proof.Runner
ROW = "R6"
MAKE_KEY = "datatier_proof"
LEDGER_NAME = "r6.json"
PROOF_SECONDS = component_catalog.R6_MINUTES * 60
EXIT_NOT_RUN = 3
NOT_APPLICABLE = "not applicable"
NA = "n/a"
SINGLE = "n/a (single instance)"
MALFORMED = "malformed-output"
PROOF_ORDER = ("pooler", "failover", "pitr", "kafka", "valkey")
PROOFS_OF = {
    "C-29": ("failover", "pitr"),
    "C-30": ("pooler", "failover"),
    "C-31": ("pitr",),
    "C-32": ("kafka",),
    "C-33": ("valkey",),
}
VALKEY_METHODS = {"valkey": "sentinel", "valkey-history": "scripted"}
SCOPE_NOTE = (
    "R6 proves the specs and procedures of C-29 to C-33 in k3d against a local S3 "
    "store; "
    "it does not prove the Contabo disks or the real R2. The drill record "
    "(Story 8.13, row DE) is the proof for the hosted target."
)


class Verdict(NamedTuple):
    """What one proof record says: passed, failed or ``n/a``, and its findings."""

    outcome: str
    findings: list[str]
    note: str = ""


# --- selection ----------------------------------------------------------------------


def selected_proofs(selection: Any) -> list[str]:
    """Return the R6 proofs of a ``component_catalog.py select`` output in run order."""
    if not isinstance(selection, dict) or not isinstance(
        selection.get("components"), list
    ):
        raise ValueError("the selection must be the output of component_catalog select")
    names: set[str] = set()
    for item in selection["components"]:
        if ROW not in addon_proof._proof_tokens(item):  # noqa: SLF001
            continue
        found = PROOFS_OF.get(str(item.get("id")))
        if found is None:
            raise ValueError(f"{item.get('id')!r} holds R6 but has no data-tier proof")
        names.update(found)
    return [name for name in PROOF_ORDER if name in names]


# --- judging the records ------------------------------------------------------------


def _list(data: dict[str, Any], key: str) -> list[Any]:
    value = data[key]
    if not isinstance(value, list):
        raise TypeError(key)
    return value


def _flag(data: dict[str, Any], key: str) -> bool:
    value = data[key]
    if not isinstance(value, bool):
        raise TypeError(key)
    return value


def _count(data: dict[str, Any], key: str) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(key)
    return value


def _tally(items: list[Any]) -> Counter[str]:
    """Count the items as a multiset, so a duplicate is not a match."""
    return Counter(json.dumps(item, sort_keys=True) for item in items)


def _verdict(found: list[str]) -> Verdict:
    return Verdict(FAILED if found else PASSED, found)


def judge_failover(data: dict[str, Any]) -> Verdict:
    """A synchronous standby is promoted and no committed row is lost (FR-64)."""
    instances = _count(data, "instances")
    if instances < 1:
        raise ValueError("instances")
    synchronous, promoted = _flag(data, "synchronous"), _flag(data, "promoted")
    committed, survivors = _list(data, "committed"), _list(data, "survivors")
    if instances == 1:
        return Verdict(NA, [], SINGLE)
    found = []
    if not synchronous:
        found.append("asynchronous-standby")
    if not promoted:
        found.append("standby-not-promoted")
    if not committed:
        found.append("no-committed-rows")
    if [row for row in committed if row not in survivors]:
        found.append("committed-row-lost")
    return _verdict(found)


def judge_pitr(data: dict[str, Any]) -> Verdict:
    """The restore holds exactly the rows up to the target and none after (FR-64)."""
    expected, restored = _list(data, "expected"), _list(data, "restored")
    found = []
    if not expected:
        found.append("no-rows-before-target")
    want, got = _tally(expected), _tally(restored)
    if got.keys() - want.keys():
        found.append("row-after-target")
    if any(got[row] > count for row, count in want.items()):
        found.append("row-duplicated")
    if any(got[row] < count for row, count in want.items()):
        found.append("row-missing")
    return _verdict(found)


def judge_kafka(data: dict[str, Any]) -> Verdict:
    """A restart with min ISR 2 and ``acks=all`` loses and duplicates nothing."""
    found = []
    if _count(data, "min_isr") < 2:
        found.append("min-isr-below-2")
    if data["acks"] != "all":
        found.append("acks-not-all")
    sent, consumed = _list(data, "sent"), _list(data, "consumed")
    if not sent:
        found.append("no-messages")
    if [message for message in sent if message not in consumed]:
        found.append("message-lost")
    if _tally(consumed).keys() - _tally(sent).keys():
        found.append("message-not-sent")
    sent_count = _tally(sent)
    if any(count > sent_count[item] for item, count in _tally(consumed).items()):
        found.append("message-duplicated")
    return _verdict(found)


def _valkey_target(target: dict[str, Any]) -> list[str]:
    name = str(target["name"])
    found = []
    if target["method"] != VALKEY_METHODS[name]:
        found.append(f"method-mismatch:{name}")
    if _count(target, "replicas") < 1:
        found.append(f"no-replica:{name}")
    written, held = _list(target, "written"), _list(target, "on_replica")
    if not written:
        found.append(f"no-keys:{name}")
    if [key for key in written if key not in held]:
        found.append(f"key-missing:{name}")
    return found


def judge_valkey(data: dict[str, Any]) -> Verdict:
    """The replica holds the written keys of ``valkey`` and ``valkey-history``."""
    targets = {str(t["name"]): t for t in _list(data, "targets") if isinstance(t, dict)}
    found = []
    for name in VALKEY_METHODS:
        if name in targets:
            found += _valkey_target(targets[name])
        else:
            found.append(f"target-missing:{name}")
    return _verdict(found)


def judge_pooler(data: dict[str, Any]) -> Verdict:
    """The Pooler runs and the queries go through it (FR-64)."""
    found = []
    if _count(data, "instances") < 1:
        found.append("no-pooler")
    if not _flag(data, "via_pooler"):
        found.append("bypassed-pooler")
    if not _flag(data, "queries_ok"):
        found.append("query-failed")
    return _verdict(found)


JUDGES: dict[str, Callable[[dict[str, Any]], Verdict]] = {
    "failover": judge_failover,
    "pitr": judge_pitr,
    "kafka": judge_kafka,
    "valkey": judge_valkey,
    "pooler": judge_pooler,
}


def judge(name: str, text: str) -> Verdict:
    """Judge the record that the ``prove`` step of ``name`` printed (fail closed)."""
    try:
        lines = [line for line in text.splitlines() if line.strip()]
        data = json.loads(lines[-1] if lines else text)
        if not isinstance(data, dict):
            raise TypeError("record")
        return JUDGES[name](data)
    except (ValueError, KeyError, TypeError):
        return Verdict(FAILED, [MALFORMED])


# --- the run ------------------------------------------------------------------------


class DataProof(addon_proof.Proof):
    """Inputs, adapters and progress of one R6 run."""

    def __init__(self, run: str, adapters: Adapters, proofs: list[str]) -> None:
        super().__init__(run, adapters, [], ("", ""))
        self.cluster = f"qa-{run}-r6"
        self.proofs = proofs
        self.verdicts: dict[str, Verdict] = {}
        self.stopped = ""
        self.broken = ""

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
        """Run one ``make.datatier_proof`` call; ``addon`` is the proof name."""
        label = " ".join(part for part in (MAKE_KEY, op, addon) if part)
        left = int(deadline - self.adapters.clock())
        if left < 1:
            return Step(gate, label, NOT_RUN, "timeout", "the R6 budget is spent"), None
        env = {
            "QA_RUN": self.run,
            "QA_LABEL": f"{qa_gates.RUN_LABEL}={self.run}",
            "QA_CLUSTER": self.cluster,
            "DATATIER_STEP": op,
            "DATATIER_PROOF": addon,
        }
        if down:
            env["QA_DOWN"] = down
        result = self.adapters.runner(op, env, min(left, addon_proof.MAX_CALL_SECONDS))
        outcome, reason, detail = qa_gates.classify_exec(result)
        return Step(gate, label, outcome, reason, detail), result

    def prove(self, name: str, deadline: float) -> list[Step]:
        """Run the ``prove`` step of one proof and judge what it printed."""
        start = self.adapters.clock()
        step, result = self.op(ROW, "prove", name, "", deadline)
        self.record(ROW, step.label, start)
        if step.outcome != PASSED or result is None:
            self.stopped = step.reason
            if step.outcome == FAILED:
                self.broken = name
            return [step]
        verdict = judge(name, qa_gates._stdout_of(result))  # noqa: SLF001
        self.verdicts[name] = verdict
        outcome = FAILED if verdict.outcome == FAILED else PASSED
        detail = ", ".join(verdict.findings)[:300]
        return [step, Step(f"R6-{name}", name, outcome, "", detail)]


def _chain(proof: DataProof, deadline: float) -> list[Step]:
    """Create the cluster, then run each selected proof until one cannot run."""
    steps: list[Step] = []
    for call in (
        lambda: proof.coexist(ROW),
        lambda: proof.op(ROW, "create", "", "", deadline)[0],
    ):
        steps.append(proof.timed(ROW, call))
        if steps[-1].outcome != PASSED:
            return steps
    for name in proof.proofs:
        found = proof.prove(name, deadline)
        steps += found
        if found[0].outcome != PASSED:
            return steps
    return steps


def _not_run(proof: DataProof, reason: str, note: str) -> None:
    proof.notes.append(note)
    proof.stopped = reason
    proof.rows.append(qa_gates.make_row(ROW, NOT_RUN, reason))


def run_proof(proof: DataProof, upstream_failed: bool) -> None:
    """Prove each selected data-tier component, then sweep on every path."""
    if not proof.proofs:
        _not_run(
            proof, NOT_APPLICABLE, "R6 is not applicable: C-29 to C-33 are untouched"
        )
        return
    if upstream_failed:
        _not_run(
            proof, "upstream gate failed", "a static gate failed; R6 did not start"
        )
        return
    if not proof.adapters.engine():
        _not_run(
            proof, "no container engine", "no container engine answers on this host"
        )
        return
    try:
        deadline = proof.adapters.clock() + PROOF_SECONDS * len(proof.proofs)
        stopped = addon_proof._guarded(  # noqa: SLF001
            proof, ROW, "", lambda: _chain(proof, deadline)
        )[2]
        if stopped:  # the closed REASONS set has no signal reason
            proof.stopped = "timeout"
            proof.notes.append(
                "a termination signal ended R6; later proofs not started"
            )
    finally:
        proof.stopping = True
        addon_proof._sweep(proof)  # noqa: SLF001


# --- the report ---------------------------------------------------------------------


def _verdict_line(name: str, verdict: Verdict) -> str:
    if verdict.outcome == NA:
        return f"R6-{name}: {verdict.note}"
    if verdict.outcome == PASSED:
        return f"R6-{name}: passed"
    return f"R6-{name}: failed ({', '.join(verdict.findings)})"


def _proof_rows(proof: DataProof) -> tuple[list[dict[str, str]], list[str]]:
    """The row and the line of every selected proof; a proof not reached is not run."""
    rows, lines = [], []
    for name in proof.proofs:
        verdict = proof.verdicts.get(name)
        if verdict is None and name == proof.broken:
            rows.append(qa_gates.make_row(f"R6-{name}", FAILED))
            lines.append(f"R6-{name}: failed (prove step)")
            continue
        if verdict is None:
            reason = proof.stopped or "upstream gate failed"
            rows.append(qa_gates.make_row(f"R6-{name}", NOT_RUN, reason))
            lines.append(f"R6-{name}: not run ({reason})")
            continue
        outcome = FAILED if verdict.outcome == FAILED else PASSED
        rows.append(qa_gates.make_row(f"R6-{name}", outcome))
        lines.append(_verdict_line(name, verdict))
    return rows, lines


def _status_of(rows: list[dict[str, str]]) -> str:
    if any(row["outcome"] == FAILED for row in rows):
        return "FAILED"
    open_rows = [
        row
        for row in rows
        if row["outcome"] == NOT_RUN
        and not (row["name"] == ROW and row["reason"] == NOT_APPLICABLE)
    ]
    return "ESCALATED" if open_rows else "PASS"


def _head_line(row: dict[str, str]) -> str:
    if row["outcome"] == NOT_RUN:
        return f"{ROW}: not run ({row['reason']})"
    return f"{ROW}: {row['outcome']}"


def report_of(proof: DataProof) -> dict[str, Any]:
    sweep_failed = any(s.gate == "R4" and s.outcome != PASSED for s in proof.steps)
    head = proof.rows[0]
    rows, lines = _proof_rows(proof)
    if proof.leftovers or sweep_failed:
        head = qa_gates.make_row(ROW, FAILED)
    all_rows = [head, *rows]
    return {
        "scope": ROW,
        "run": proof.run,
        "status": _status_of(all_rows),
        "rows": all_rows,
        "lines": [_head_line(head), *lines],
        "findings": qa_gates._findings(proof.steps),  # noqa: SLF001
        "degrade_notes": proof.notes,
        "cleanup": {"leftovers": proof.leftovers},
        "timings": addon_proof.timings_of(proof.timings),
        "scope_note": SCOPE_NOTE,
    }


# --- the real adapter ---------------------------------------------------------------


def make_runner(root: Path, profile: Path, run: str) -> Runner:
    """Return the runner that starts ``devops_k8s.py exec`` for each call (no shell)."""
    script = Path(__file__).resolve().parent / "devops_k8s.py"

    def call(op: str, env: dict[str, str], timeout: int) -> ExecResult:
        argv = [sys.executable, "-I", str(script), "exec"]
        argv += ["--repo", str(root), "--profile", str(profile)]
        argv += ["--timeout", str(timeout), "--allow-network"]
        argv += ["--make-key", MAKE_KEY]
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        logs = qa_gates._inside(root, qa_gates.LOG_DIR)  # noqa: SLF001
        stem = f"{run}-R6-{env['DATATIER_PROOF'] or 'cluster'}-{op}-{stamp}"
        log = qa_gates._unused_log(logs, stem)  # noqa: SLF001
        full = {**os.environ, **env}
        return qa_gates.launch_call(argv, full, log, timeout + qa_gates.GRACE_SECONDS)

    return call


# --- command line -------------------------------------------------------------------


def _load_selection(path: str) -> list[str]:
    return selected_proofs(json.loads(Path(path).read_text(encoding="utf-8")))


def _cmd_plan(args: argparse.Namespace, adapters: Adapters | None) -> int:
    names = _load_selection(args.selection)
    print(json.dumps({"proofs": names, "applicable": bool(names)}, indent=2))
    return 0


def _cmd_run(args: argparse.Namespace, adapters: Adapters | None) -> int:
    refused = qa_gates.refuse_without_network(args, args.command)
    if refused is not None:
        return refused
    run = args.run or secrets.token_hex(4)
    if not qa_gates._RUN_ID.fullmatch(run):  # noqa: SLF001
        raise ValueError("--run must be 1 to 23 characters of a-z, 0-9 and -")
    root = devops.repository(args.repo)
    profile = (
        Path(args.profile) if args.profile else root / validate_profile.PROFILE_PATH
    )
    names = _load_selection(args.selection)
    failed = addon_proof._upstream_failed(args.static_ledger)  # noqa: SLF001
    use = adapters or Adapters(make_runner(root, profile, run))
    proof = DataProof(run, use, names)
    with addon_proof._terminable(proof):  # noqa: SLF001
        run_proof(proof, failed)
    report = report_of(proof)
    qa_gates._write_ledger(root, report, LEDGER_NAME)  # noqa: SLF001
    for line in report["lines"]:
        print(line)
    print(SCOPE_NOTE)
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "FAILED": 1}.get(report["status"], EXIT_NOT_RUN)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="R6: the data tier in k3d.")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="print the proofs R6 runs for")
    plan.add_argument("--selection", required=True, help="component_catalog output")
    plan.set_defaults(func=_cmd_plan)
    run = commands.add_parser("run", help="run the proof of each touched component")
    run.add_argument("--selection", required=True, help="component_catalog output")
    run.add_argument("--repo", default=".", help="repository root")
    run.add_argument("--profile", help="profile file (default the repo profile)")
    run.add_argument("--run", help="run id of the cluster name and the label")
    run.add_argument("--static-ledger", help="static ledger; a failed row stops R6")
    run.add_argument("--allow-network", action="store_true")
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
        print(f"error: {qa_gates._describe(error)}", file=sys.stderr)  # noqa: SLF001
        return 2


if __name__ == "__main__":
    sys.exit(main())
