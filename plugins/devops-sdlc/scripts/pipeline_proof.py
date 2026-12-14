#!/usr/bin/env python3
"""Runtime row R7: the observability pipeline proved in k3d (Story 8.19, FR-65).

``plan --selection FILE`` prints the parts that R7 runs, as JSON. FILE is the output
of ``component_catalog.py select``. R7 has two parts. The unit part (``unit``) runs
``vector test`` over every Vector pipeline. The alert part (``alert``) fires a
synthetic series through vmalert and Alertmanager to a fake webhook receiver. A change
that touches neither a rule nor a route (a retention change, a dashboard) runs the
unit part only, and the alert part reads ``not run (not applicable)``. A component
picked by a hint carries no path and runs both parts (fail closed).

``readiness --selection FILE [--repo DIR]`` checks that every changed route has a test
alert file ``platform/observability/alert-tests/<route>.yml``; a route without one is
the finding ``route-without-test-alert:<route>``. ``run`` applies the same check
before it creates a cluster.

``run --selection FILE [--repo DIR] [--profile FILE] [--run ID] [--static-ledger FILE]
--allow-network`` (the flag is required: ``run`` creates a cluster and exits 2 without
it, NFR-13) runs the unit part, then, when the alert part applies, creates the cluster
``qa-<run>-r7``, proves the alert and deletes the cluster on every path (a failure, a
timeout, SIGTERM, SIGINT). A sweep of what carries the run label follows and lists
what is left, which must be none (the cleanup sweep R4). Every call is
``devops_k8s.py exec --make-key pipeline_proof`` with the variables ``QA_RUN``,
``QA_LABEL``, ``QA_CLUSTER``, ``PIPELINE_STEP`` (``create``, ``prove`` or ``delete``),
``PIPELINE_PROOF`` (``unit`` or ``alert``) and, on ``delete``, ``QA_DOWN``
(``cluster`` or ``sweep``). The ``prove`` step prints one JSON record that this module
judges:

* ``unit``: ``{"pin", "pipelines": [{"name", "events_in", "json_parsed",
  "has_trace_id", "secret_forwarded", "archive_routed"}]}``. ``pin`` is ``confirmed``
  or ``deferred`` (the state of the Vector test tool pin, written to
  ``degrade_notes``). A deferred pin with no pipeline is ``vector-test-deferred``: no
  ``vector test`` ran, so the part is inconclusive and never passes. Findings:
  ``json-not-parsed``, ``trace-id-dropped``,
  ``secret-forwarded``, ``archive-not-routed``, each ``:<pipeline>``. A pipeline with
  no events in is ``no-data:<pipeline>``.
* ``alert``: ``{"samples", "rule", "expected_receiver", "route_receiver", "received",
  "seconds", "payload"}``. The receiver gets a payload with ``alertname``, ``service``
  and ``env`` within 120 seconds (exactly 120 passes, 121 fails). Findings:
  ``wrong-receiver``, ``alert-not-received``, ``receiver-late``,
  ``payload-missing:<label>``, ``payload-wrong-alertname`` (the payload names another
  rule than ``rule``). A record with no ``rule`` is malformed. No samples is
  ``no-data``.

A part with no data is ``inconclusive`` and the row is ``failed``, never ``passed``
(NFR-28). An output that is not that record is ``malformed-output`` and fails (fail
closed). The rule unit tests (``promtool test rules``) belong to G6 and do not run
here. The row is ``not run (not applicable)`` only when no component of R7 is touched.

Exit codes: 0 the row passed or is not applicable, 1 a part failed, 2 usage,
unreadable input or ``run`` without ``--allow-network``, 3 the row did not run (the
first printed line names the reason).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import secrets
import subprocess  # nosec B404
import sys
import time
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

__all__ = ["main", "readiness", "selected_parts"]

PASSED, FAILED, NOT_RUN = qa_gates.PASSED, qa_gates.FAILED, qa_gates.NOT_RUN
ExecResult = qa_gates.ExecResult
Step = qa_gates.Step
Adapters = addon_proof.Adapters
Runner = addon_proof.Runner
ROW = "R7"
MAKE_KEY = "pipeline_proof"
LEDGER_NAME = "r7.json"
R7_BUDGET_MINUTES = component_catalog.FIXED_MINUTES[ROW]
R7_BUDGET_SECONDS = R7_BUDGET_MINUTES * 60
WINDOW_SECONDS = 120
NOT_APPLICABLE = "not applicable"
INCONCLUSIVE = "inconclusive"
MALFORMED = "malformed-output"
PARTS = ("unit", "alert")
PAYLOAD_LABELS = ("alertname", "service", "env")
PINS = ("confirmed", "deferred")
TEST_ALERT_DIR = "platform/observability/alert-tests"
ROUTE_DIRS = ("platform/observability/alert-routes/",)
ALERTMANAGER_DIR = "platform/addons/alertmanager/"
ALERTMANAGER_ROUTE_FILES = tuple(
    f"{ALERTMANAGER_DIR}routes{suffix}" for suffix in (".yml", ".yaml", ".json")
)
RULE_DIRS = ("platform/observability/rules/",)
RULE_WORDS = ("rule", "alert")
ALERT_SIDE_DIRS = ("platform/addons/alert-bridge/", "platform/addons/victoria-metrics/")
CONFIG_SUFFIXES = (".yml", ".yaml", ".json")
SIGNAL = "signal"  # an internal stop marker, never a reason of the closed set
EARLY_STOPS = ("upstream gate failed", "no container engine")
PROMTOOL_NOTE = (
    "promtool test rules belongs to G6 (make.promtool); "
    "R7 runs vector test and the alert part"
)
SCOPE_NOTE = (
    "R7 proves that a synthetic series reaches the fake receiver within 120 seconds "
    "and that each Vector pipeline passes vector test; rule unit tests are G6."
)


class Verdict(NamedTuple):
    """What one record says: passed, failed, inconclusive or ``n/a``, and why."""

    outcome: str
    findings: list[str]
    note: str = ""


# --- selection ----------------------------------------------------------------------


def _r7_items(selection: Any) -> list[dict[str, Any]]:
    if not isinstance(selection, dict) or not isinstance(
        selection.get("components"), list
    ):
        raise ValueError("the selection must be the output of component_catalog select")
    return [
        item
        for item in selection["components"]
        if isinstance(item, dict) and ROW in addon_proof._proof_tokens(item)  # noqa: SLF001
    ]


def _name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _is_route(path: str) -> bool:
    """A route file: one of the routes directory or the named Alertmanager routes file.

    Chart.yaml, values files and templates of the Alertmanager add-on are not routes.
    """
    if path in ALERTMANAGER_ROUTE_FILES:
        return True
    return path.startswith(ROUTE_DIRS) and path.endswith(CONFIG_SUFFIXES)


def _is_rule(path: str) -> bool:
    if path.startswith(RULE_DIRS):
        return True
    if not path.startswith(ALERT_SIDE_DIRS):
        return False
    return any(word in _name(path) for word in RULE_WORDS)


def _alert_changed(item: dict[str, Any]) -> bool:
    paths = [str(path) for path in item.get("paths") or []]
    if not paths:  # a hint names no path: prove everything
        return True
    return any(
        _is_route(path) or _is_rule(path) or path.startswith(ALERTMANAGER_DIR)
        for path in paths
    )


def selected_parts(selection: Any) -> list[str]:
    """Return the parts of R7 that a ``component_catalog.py select`` output needs."""
    items = _r7_items(selection)
    if not items:
        return []
    if any(_alert_changed(item) for item in items):
        return list(PARTS)
    return ["unit"]


def readiness(selection: Any, has_test: Callable[[str], bool]) -> list[str]:
    """Name each changed route that has no test alert (FR-65)."""
    routes = {
        _name(str(path)).rsplit(".", 1)[0]
        for item in _r7_items(selection)
        for path in item.get("paths") or []
        if _is_route(str(path))
    }
    return [
        f"route-without-test-alert:{name}"
        for name in sorted(routes)
        if not has_test(name)
    ]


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


def _text(data: dict[str, Any], key: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise TypeError(key)
    return value


def _seconds(data: dict[str, Any], key: str) -> float:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(key)
    if not math.isfinite(value) or value < 0:
        raise TypeError(key)
    return float(value)


def _verdict(found: list[str], quiet: list[str], note: str = "") -> Verdict:
    """A failure wins over a part with no data, and both beat a pass."""
    if found:
        return Verdict(FAILED, found + quiet, note)
    return Verdict(INCONCLUSIVE if quiet else PASSED, quiet, note)


def _pipeline(item: dict[str, Any]) -> tuple[list[str], list[str]]:
    name = _text(item, "name")
    if _count(item, "events_in") < 1:
        return [], [f"no-data:{name}"]
    checks = (
        ("json_parsed", True, "json-not-parsed"),
        ("has_trace_id", True, "trace-id-dropped"),
        ("secret_forwarded", False, "secret-forwarded"),
        ("archive_routed", True, "archive-not-routed"),
    )
    found = [
        f"{label}:{name}" for key, good, label in checks if _flag(item, key) != good
    ]
    return found, []


def judge_unit(data: dict[str, Any]) -> Verdict:
    """Each Vector pipeline parses JSON, keeps ``trace_id``, redacts and routes."""
    pin = _text(data, "pin")
    if pin not in PINS:
        raise ValueError("pin")
    note = f"vector test pin {pin}"
    pipelines = _list(data, "pipelines")
    if not pipelines:
        quiet = ["vector-test-deferred"] if pin == "deferred" else ["no-data"]
        return Verdict(INCONCLUSIVE, quiet, note)
    found: list[str] = []
    quiet: list[str] = []
    for item in pipelines:
        bad, none = _pipeline(item)
        found += bad
        quiet += none
    return _verdict(found, quiet, note)


def _payload_findings(payload: Any, rule: str) -> list[str]:
    if not isinstance(payload, dict):
        raise TypeError("payload")
    found = [f"payload-missing:{k}" for k in PAYLOAD_LABELS if not payload.get(k)]
    if payload.get("alertname") and payload["alertname"] != rule:
        found.append("payload-wrong-alertname")
    return found


def judge_alert(data: dict[str, Any]) -> Verdict:
    """The receiver of the route gets the rule labels inside 120 seconds (FR-65)."""
    found: list[str] = []
    rule = _text(data, "rule")
    if not rule:
        raise ValueError("rule")
    if _text(data, "route_receiver") != _text(data, "expected_receiver"):
        found.append("wrong-receiver")
    if not _flag(data, "received"):
        found.append("alert-not-received")
    else:
        if _seconds(data, "seconds") > WINDOW_SECONDS:
            found.append("receiver-late")
        found += _payload_findings(data["payload"], rule)
    quiet = ["no-data"] if _count(data, "samples") < 1 else []
    return _verdict(found, quiet)


JUDGES: dict[str, Callable[[dict[str, Any]], Verdict]] = {
    "unit": judge_unit,
    "alert": judge_alert,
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


class PipelineProof(addon_proof.Proof):
    """Inputs, adapters and progress of one R7 run."""

    def __init__(
        self, run: str, adapters: Adapters, parts: list[str], unready: list[str]
    ) -> None:
        super().__init__(run, adapters, [], ("", ""))
        self.cluster = f"qa-{run}-r7"
        self.parts = parts
        self.unready = unready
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
        """Run one ``make.pipeline_proof`` call (``addon`` is the part)."""
        label = " ".join(part for part in (MAKE_KEY, op, addon) if part)
        left = int(deadline - self.adapters.clock())
        if left < 1:
            return Step(gate, label, NOT_RUN, "timeout", "the R7 budget is spent"), None
        env = {
            "QA_RUN": self.run,
            "QA_LABEL": f"{qa_gates.RUN_LABEL}={self.run}",
            "QA_CLUSTER": self.cluster,
            "PIPELINE_STEP": op,
            "PIPELINE_PROOF": addon,
        }
        if down:
            env["QA_DOWN"] = down
        result = self.adapters.runner(op, env, min(left, addon_proof.MAX_CALL_SECONDS))
        outcome, reason, detail = qa_gates.classify_exec(result)
        return Step(gate, label, outcome, reason, detail), result

    def prove(self, name: str, deadline: float) -> list[Step]:
        """Run the ``prove`` step of one part and judge what it printed."""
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
        if verdict.note:
            self.notes.append(verdict.note)
        outcome = PASSED if verdict.outcome == PASSED else FAILED
        detail = ", ".join([verdict.outcome, *verdict.findings])[:300]
        return [step, Step(f"R7-{name}", name, outcome, "", detail)]


def _alert_chain(proof: PipelineProof, deadline: float) -> list[Step]:
    """Create the cluster, then prove the alert path."""
    steps: list[Step] = []
    for call in (
        lambda: proof.coexist(ROW),
        lambda: proof.op(ROW, "create", "", "", deadline)[0],
    ):
        steps.append(proof.timed(ROW, call))
        if steps[-1].outcome != PASSED:
            proof.stopped = steps[-1].reason
            return steps
    return steps + proof.prove("alert", deadline)


def _alert_part(proof: PipelineProof, deadline: float) -> None:
    if proof.unready:
        proof.verdicts["alert"] = Verdict(FAILED, proof.unready)
        detail = ", ".join(proof.unready)[:300]
        proof.steps.append(Step("R7-alert", "readiness", FAILED, "", detail))
        return
    addon_proof._guarded(  # noqa: SLF001
        proof, ROW, "", lambda: _alert_chain(proof, deadline)
    )


def _parts(proof: PipelineProof) -> None:
    deadline = proof.adapters.clock() + R7_BUDGET_SECONDS
    try:
        if "unit" in proof.parts:
            steps = proof.prove("unit", deadline)
            proof.steps.extend(steps)
            if steps[0].outcome != PASSED:
                return
        if "alert" in proof.parts:
            _alert_part(proof, deadline)
    except qa_gates.Terminated:
        proof.stopping = True
        proof.stopped = SIGNAL  # the parts that did not start read as R5 reads them
        text = "ended by a termination signal"
        proof.notes.append(
            "a termination signal ended R7; the later parts did not start"
        )
        proof.steps.append(Step(ROW, "signal", FAILED, "", text))


def _not_run(proof: PipelineProof, reason: str, note: str) -> None:
    proof.notes.append(note)
    proof.stopped = reason


def run_proof(proof: PipelineProof, upstream_failed: bool) -> None:
    """Prove the selected parts of R7, then sweep on every path."""
    proof.notes.append(PROMTOOL_NOTE)
    if not proof.parts:
        _not_run(
            proof, NOT_APPLICABLE, "R7 is not applicable: its components are untouched"
        )
        return
    if upstream_failed:
        _not_run(
            proof, "upstream gate failed", "a static gate failed; R7 did not start"
        )
        return
    if not proof.adapters.engine():
        _not_run(
            proof, "no container engine", "no container engine answers on this host"
        )
        return
    try:
        _parts(proof)
    finally:
        proof.stopping = True
        addon_proof._sweep(proof)  # noqa: SLF001


# --- the report ---------------------------------------------------------------------


def _part_row(proof: PipelineProof, name: str) -> tuple[dict[str, str], str]:
    """The row and the line of one part."""
    label = f"R7-{name}"
    verdict = proof.verdicts.get(name)
    if name == proof.broken and verdict is None:
        return qa_gates.make_row(label, FAILED), f"{label}: failed (prove step)"
    if name not in proof.parts or verdict is None:
        reason = NOT_APPLICABLE if name not in proof.parts else proof.stopped
        if reason == SIGNAL:
            reason = "upstream gate failed"
        reason = reason or "upstream gate failed"
        row = qa_gates.make_row(label, NOT_RUN, reason)
        return row, f"{label}: not run ({reason})"
    if verdict.outcome == PASSED:
        return qa_gates.make_row(label, PASSED), f"{label}: passed"
    findings = ", ".join(verdict.findings)
    line = f"{label}: {verdict.outcome} ({findings}); the row is failed"
    return qa_gates.make_row(label, FAILED), line


def _dirty(proof: PipelineProof) -> bool:
    """True when the sweep left a resource or a delete failed."""
    return bool(proof.leftovers) or any(
        s.gate == "R4" and s.outcome != PASSED for s in proof.steps
    )


def _head(proof: PipelineProof, rows: list[dict[str, str]]) -> dict[str, str]:
    if not proof.parts or proof.stopped in EARLY_STOPS:
        reason = proof.stopped if proof.parts else NOT_APPLICABLE
        return qa_gates.make_row(ROW, NOT_RUN, reason)
    if _dirty(proof):
        return qa_gates.make_row(ROW, FAILED)
    parts = [(r["outcome"], r["reason"]) for r in rows if r["reason"] != NOT_APPLICABLE]
    steps = [(s.outcome, s.reason) for s in proof.steps if s.gate == ROW]
    return qa_gates.make_row(ROW, *qa_gates.combine(parts + steps))


def _status_of(rows: list[dict[str, str]]) -> str:
    if any(row["outcome"] == FAILED for row in rows):
        return "FAILED"
    open_rows = [
        r for r in rows if r["outcome"] == NOT_RUN and r["reason"] != NOT_APPLICABLE
    ]
    return "ESCALATED" if open_rows else "PASS"


def _head_line(head: dict[str, str]) -> str:
    if head["outcome"] == NOT_RUN:
        return f"{ROW}: not run ({head['reason']})"
    return f"{ROW}: {head['outcome']}"


def report_of(proof: PipelineProof) -> dict[str, Any]:
    pairs = [_part_row(proof, name) for name in PARTS] if proof.parts else []
    head = _head(proof, [row for row, _ in pairs])
    rows = [head, *(row for row, _ in pairs)]
    return {
        "scope": ROW,
        "run": proof.run,
        "status": _status_of(rows),
        "rows": rows,
        "lines": [_head_line(head), *(line for _, line in pairs)],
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
        stem = f"{run}-R7-{env['PIPELINE_PROOF'] or 'cluster'}-{op}-{stamp}"
        log = qa_gates._unused_log(logs, stem)  # noqa: SLF001
        full = {**os.environ, **env}
        return qa_gates.launch_call(argv, full, log, timeout + qa_gates.GRACE_SECONDS)

    return call


# --- command line -------------------------------------------------------------------


def _read(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _has_test(root: Path) -> Callable[[str], bool]:
    def check(name: str) -> bool:
        return (root / TEST_ALERT_DIR / f"{name}.yml").is_file()

    return check


def _cmd_plan(args: argparse.Namespace, adapters: Adapters | None) -> int:
    names = selected_parts(_read(args.selection))
    print(json.dumps({"parts": names, "applicable": bool(names)}, indent=2))
    return 0


def _cmd_readiness(args: argparse.Namespace, adapters: Adapters | None) -> int:
    root = devops.repository(args.repo)
    found = readiness(_read(args.selection), _has_test(root))
    print(json.dumps({"findings": found}, indent=2))
    return 1 if found else 0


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
    selection = _read(args.selection)
    parts = selected_parts(selection)
    unready = readiness(selection, _has_test(root))
    failed = addon_proof._upstream_failed(args.static_ledger)  # noqa: SLF001
    use = adapters or Adapters(make_runner(root, profile, run))
    proof = PipelineProof(run, use, parts, unready)
    with addon_proof._terminable(proof):  # noqa: SLF001
        run_proof(proof, failed)
    report = report_of(proof)
    qa_gates._write_ledger(root, report, LEDGER_NAME)  # noqa: SLF001
    for line in report["lines"]:
        print(line)
    print(SCOPE_NOTE)
    print(json.dumps(report, indent=2))
    return addon_proof.exit_code(report["status"])


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="R7: the observability pipeline.")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="print the parts R7 runs")
    plan.add_argument("--selection", required=True, help="component_catalog output")
    plan.set_defaults(func=_cmd_plan)
    ready = commands.add_parser("readiness", help="check each route has a test alert")
    ready.add_argument("--selection", required=True, help="component_catalog output")
    ready.add_argument("--repo", default=".", help="repository root")
    ready.set_defaults(func=_cmd_readiness)
    run = commands.add_parser("run", help="run the unit and alert parts of R7")
    run.add_argument("--selection", required=True, help="component_catalog output")
    run.add_argument("--repo", default=".", help="repository root")
    run.add_argument("--profile", help="profile file (default the repo profile)")
    run.add_argument("--run", help="run id of the cluster name and the label")
    run.add_argument("--static-ledger", help="static ledger; a failed row stops R7")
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
