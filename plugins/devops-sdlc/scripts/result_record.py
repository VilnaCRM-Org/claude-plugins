#!/usr/bin/env python3
"""Result record: render, validate and post the one record every run ends with.

The record is a worker-neutral core plus one namespaced extension object per
worker (ADR-29). This plugin owns ``extensions.devops-sdlc``. ``render`` turns
the facts of a finished run into a record with the keys in a fixed order,
``validate`` returns every violated rule, and ``post`` validates first and then
writes one ``<!-- sdlc-result -->`` comment per head SHA to the issue and to
the pull request (FR-5, NFR-14, NFR-20). The records of a run are kept at
``target/do-sdlc/result/<N>-<slug>.json``, scoped to the issue so that
overlapping runs never overwrite each other.

Two ``not run`` required gates are accepted in a ``SUCCESS`` record (FR-39):

* gate RS with reason ``not applicable``, only when ``services_touched`` is 0
  and the S1 recomputed from the diff or the change list is 0 as well;
* gate R3 with the bootstrap reason, a ``bootstrap-mode:`` note and a valid
  unexpired ``bootstrap`` profile entry while the stack is not available.

``validate`` needs the profile and the diff or change list only for a record
that claims RS ``not applicable`` (or the R3 waiver, which needs the profile).
Every other record, an ``ESCALATED`` one on the setup-failure path included,
validates without them.

``post`` takes ``--mcp-log`` too and refuses (exit 1) a record that carries an
``mcp`` summary when the flag is missing, so the summary is always checked
against ``mcp-calls.jsonl`` before anything is published.

Exit codes: 0 success, 1 invalid record or failure, 2 usage, unreadable input
or posting refused, 3 comment conflict.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import json
import re
import subprocess  # nosec B404
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import gh_comments as gh  # noqa: E402
import mcp_guard  # noqa: E402
import miniyaml  # noqa: E402
import scale_select  # noqa: E402
import validate_profile  # noqa: E402
from redaction import redact  # noqa: E402

MARKER = "<!-- sdlc-result -->"
SCHEMA_VERSION = 1
WORKER = "devops-sdlc"
STATUSES = ("SUCCESS", "ESCALATED")
OUTCOMES = ("passed", "failed", "not run")
STAGE_RESULTS = ("PASS", "IN_PROGRESS", "ESCALATED")
SCALES = ("quick-flow", "bmad-method", "enterprise")
CORE_KEYS = (
    "schema_version",
    "status",
    "worker",
    "plugin_version",
    "issue",
    "pr",
    "branch",
    "head_sha",
    "stages",
    "gates",
    "evidence",
    "degrade_notes",
    "escalation",
    "extensions",
)
ESCALATION_KEYS = (
    "stage",
    "exit_condition",
    "blocking_finding",
    "recommended_action",
    "owner",
)
STAGE_KEYS = ("stage", "result", "iterations")
GATE_KEYS = ("name", "outcome", "reason")
EXTENSION_KEYS = ("scale", "scale_reason", "services_touched", "flags", "rollouts")
CATALOG_PATH = (
    Path(__file__).resolve().parents[1] / "contract" / "component-catalog.yml"
)
OPTIONAL_EXTENSION_KEYS = ("components", "mcp", "best_practices")
MCP_KEYS = ("calls", "counts", "denied")
DENIED_KEYS = ("server", "tool", "reason")
REPORT_FIELDS = (
    "task",
    "branch",
    "result",
    "stages",
    "artifacts",
    "degrade_notes",
    "targets_not_run",
    "escalation",
)
RS_GATE = "RS"
RS_REASON = "not applicable"
R3_GATE = "R3"
R3_REASON = "not applicable: bootstrap, stack not yet available"
BOOTSTRAP_NOTE = "bootstrap-mode:"
FR_NFR_GATE = "fr-nfr-gate"
REVIEW_GATE = "review-gate"
DEFAULT_CONTRACT = (
    Path(__file__).resolve().parents[1] / "contract" / "platform-contract.yml"
)
RESULT_DIR = "target/do-sdlc/result"
SLUG_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
EXIT_USAGE = 2
_WORKER = re.compile(r"[a-z][a-z0-9-]*")
_COMPONENT = re.compile(r"C-\d{2}")
_BEST_PRACTICES = re.compile(
    r"best-practices: (\d+) applicable, (\d+) pass, (\d+) not applicable, "
    r"(\d+) blocking fail"
)
_SHA = re.compile(r"[0-9a-f]{7,40}")
_REF = re.compile(r"[A-Za-z0-9_.@^~/][A-Za-z0-9_.@^~/-]*")
_DEFAULTS: dict[str, Any] = {
    "pr": None,
    "evidence": [],
    "degrade_notes": [],
    "extensions": {},
}


class RecordError(ValueError):
    """The record, its facts or an input file cannot be used."""


class InvalidRecordError(RecordError):
    """The record breaks a validation rule; CLIs map this to exit 1."""


@dataclass(frozen=True)
class Context:
    """Optional inputs of ``validate``; each is read only when a rule needs it."""

    profile: dict[str, Any] | None = None
    paths: list[str] | None = None
    contract: dict[str, Any] | None = None
    today: date | None = None
    mcp_log: str | None = None


def record_path(issue: int, slug: str) -> str:
    """Return the per-issue path every run writes its record to."""
    if not SLUG_PATTERN.fullmatch(slug):
        raise RecordError(
            "slug must be lowercase letters and digits, separated by single hyphens"
        )
    if not _is_int(issue) or issue < 1:
        raise RecordError("issue must be a positive integer")
    return f"{RESULT_DIR}/{issue}-{slug}.json"


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _check_keys(
    node: Any, allowed: tuple[str, ...], where: str, out: list[str]
) -> bool:
    """Require a mapping with exactly ``allowed`` keys; report the difference."""
    if not isinstance(node, dict):
        out.append(f"{where}-shape: {where} must be an object")
        return False
    for key in sorted(set(node) - set(allowed)):
        out.append(f"{where}-key: unknown key {key!r}")
    for key in allowed:
        if key not in node:
            out.append(f"{where}-key: missing key {key!r}")
    return set(node) == set(allowed)


def _check_core_keys(record: dict[str, Any], out: list[str]) -> None:
    for key in CORE_KEYS:
        if key not in record and key != "escalation":
            out.append(f"core-key: missing core key {key!r}")
    for key in sorted(set(record) - set(CORE_KEYS)):
        out.append(f"core-key: key {key!r} is outside the core and extensions")


def _non_empty(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _positive(value: Any) -> bool:
    return _is_int(value) and value > 0


def _scalar_rules() -> tuple[tuple[str, str, str, Callable[[Any], bool]], ...]:
    return (
        (
            "schema_version",
            "schema-version",
            f"must be {SCHEMA_VERSION}",
            lambda v: _is_int(v) and v == SCHEMA_VERSION,
        ),
        ("status", "status", f"must be one of {STATUSES}", lambda v: v in STATUSES),
        (
            "worker",
            "worker",
            "must match ^[a-z][a-z0-9-]*$",
            lambda v: isinstance(v, str) and bool(_WORKER.fullmatch(v)),
        ),
        ("plugin_version", "plugin-version", "must be a non-empty string", _non_empty),
        ("branch", "branch", "must be a non-empty string", _non_empty),
        ("issue", "issue", "must be a positive integer", _positive),
        (
            "pr",
            "pr",
            "must be a positive integer or null",
            lambda v: v is None or _positive(v),
        ),
        (
            "head_sha",
            "head-sha",
            "must be 7 to 40 lowercase hex digits",
            lambda v: isinstance(v, str) and bool(_SHA.fullmatch(v)),
        ),
    )


def _check_scalars(record: dict[str, Any], out: list[str]) -> None:
    for key, rule, message, valid in _scalar_rules():
        if key in record and not valid(record[key]):
            out.append(f"{rule}: {key} {message}")


def _check_stages(record: dict[str, Any], out: list[str]) -> None:
    stages = record.get("stages")
    if "stages" not in record:
        return
    if not isinstance(stages, list):
        out.append("stages-shape: stages must be a list")
        return
    for index, stage in enumerate(stages):
        where = f"stages[{index}]"
        if not _check_keys(stage, STAGE_KEYS, "stage", out):
            continue
        if not (isinstance(stage["stage"], str) and stage["stage"]):
            out.append(f"stage-value: {where}.stage must be a non-empty string")
        if stage["result"] not in STAGE_RESULTS:
            out.append(f"stage-result: {where}.result must be in {STAGE_RESULTS}")
        if not (_is_int(stage["iterations"]) and stage["iterations"] >= 0):
            out.append(f"stage-value: {where}.iterations must be an integer >= 0")


def _check_gates(record: dict[str, Any], out: list[str]) -> None:
    gates = record.get("gates")
    if "gates" not in record:
        return
    if not isinstance(gates, list):
        out.append("gates-shape: gates must be a list")
        return
    seen: set[str] = set()
    for index, gate in enumerate(gates):
        where = f"gates[{index}]"
        if not _check_keys(gate, GATE_KEYS, "gate", out):
            continue
        if not (isinstance(gate["name"], str) and gate["name"]):
            out.append(f"gate-value: {where}.name must be a non-empty string")
        elif gate["name"] in seen:
            out.append(f"gate-duplicate: gate {gate['name']!r} appears twice")
        seen.add(str(gate["name"]))
        if gate["outcome"] not in OUTCOMES:
            out.append(f"gate-outcome: {where}.outcome must be in {OUTCOMES}")
        if not isinstance(gate["reason"], str):
            out.append(f"gate-value: {where}.reason must be a string")


def _check_lists(record: dict[str, Any], out: list[str]) -> None:
    for key in ("evidence", "degrade_notes"):
        if key in record and not _text_list(record[key]):
            out.append(f"{key}: must be a list of strings")


def _check_escalation(record: dict[str, Any], out: list[str]) -> None:
    status = record.get("status")
    if status == "ESCALATED" and "escalation" not in record:
        out.append("escalation-missing: an ESCALATED record needs escalation")
    elif status == "SUCCESS" and "escalation" in record:
        out.append("escalation-on-success: a SUCCESS record has no escalation")
    elif "escalation" in record and _check_keys(
        record["escalation"], ESCALATION_KEYS, "escalation", out
    ):
        for key in ESCALATION_KEYS:
            if not (
                isinstance(record["escalation"][key], str) and record["escalation"][key]
            ):
                out.append(
                    f"escalation-value: escalation.{key} must be a non-empty string"
                )


def _extension_rules() -> tuple[tuple[str, str, str, Callable[[Any], bool]], ...]:
    return (
        ("scale", "extension-scale", f"must be one of {SCALES}", lambda v: v in SCALES),
        (
            "scale_reason",
            "extension-value",
            "must be a string",
            lambda v: isinstance(v, str),
        ),
        (
            "services_touched",
            "extension-services-touched",
            "must be an integer >= 0",
            lambda v: _is_int(v) and v >= 0,
        ),
        ("flags", "extension-value", "must be a list of strings", _text_list),
        ("rollouts", "extension-value", "must be a list of strings", _text_list),
    )


def _check_components(node: dict[str, Any], out: list[str]) -> None:
    """``components`` is the sorted array of unique ids; empty for a docs-only run."""
    if "components" not in node:
        return
    ids = node["components"]
    where = f"extensions.{WORKER}.components"
    if not (
        isinstance(ids, list)
        and all(isinstance(i, str) and _COMPONENT.fullmatch(i) for i in ids)
    ):
        out.append(f"extension-components: {where} must be a list of C-nn ids")
    elif ids != sorted(set(ids)):
        out.append(f"extension-components: {where} must be sorted, no duplicates")
    else:
        _check_catalog_ids(ids, where, out)


def _check_catalog_ids(ids: list[str], where: str, out: list[str]) -> None:
    """Every component id of the record must be a row of the shipped catalog."""
    try:
        known = {row["id"] for row in component_catalog._components(str(CATALOG_PATH))}  # noqa: SLF001
    except (OSError, ValueError, KeyError, TypeError):
        out.append("extension-components: the component catalog is unreadable")
        return
    unknown = [i for i in ids if i not in known]
    if unknown:
        text = ", ".join(unknown)
        out.append(f"extension-components: {where} names {text}, not in the catalog")


def _counts_ok(counts: Any) -> bool:
    return isinstance(counts, dict) and all(
        isinstance(server, str)
        and isinstance(per_class, dict)
        and all(
            isinstance(cls, str) and _positive(number)
            for cls, number in per_class.items()
        )
        for server, per_class in counts.items()
    )


def _denied_ok(denied: Any) -> bool:
    return isinstance(denied, list) and all(
        isinstance(item, dict)
        and set(item) == set(DENIED_KEYS)
        and all(isinstance(item[key], str) for key in DENIED_KEYS)
        for item in denied
    )


def _mcp_shape_problem(mcp: Any) -> str | None:
    if not isinstance(mcp, dict):
        return "must be an object"
    if set(mcp) != set(MCP_KEYS):
        return f"must hold exactly {MCP_KEYS}"
    if not (_is_int(mcp["calls"]) and mcp["calls"] >= 0):
        return "calls must be an integer >= 0"
    if not _counts_ok(mcp["counts"]):
        return "counts must map a server to a class to a positive integer"
    if not _denied_ok(mcp["denied"]):
        return f"denied must be a list of objects with {DENIED_KEYS}"
    if sum(n for per in mcp["counts"].values() for n in per.values()) != mcp["calls"]:
        return "calls must equal the sum of counts"
    return None


def _check_mcp(node: dict[str, Any], out: list[str]) -> None:
    problem = _mcp_shape_problem(node["mcp"]) if "mcp" in node else None
    if problem:
        out.append(f"extension-mcp: extensions.{WORKER}.mcp {problem}")


def _check_best_practices(
    record: dict[str, Any], node: dict[str, Any], out: list[str]
) -> None:
    if "best_practices" not in node:
        return
    line = node["best_practices"]
    found = _BEST_PRACTICES.fullmatch(line) if isinstance(line, str) else None
    if found is None:
        out.append(
            f"extension-best-practices: extensions.{WORKER}.best_practices must be "
            "the line printed by best_practice.py check"
        )
        return
    applicable, passed, not_applicable, blocking = map(int, found.groups())
    if passed + not_applicable + blocking > applicable:
        out.append(
            "extension-best-practices: the verdict counts exceed the applicable count"
        )
    if record.get("status") == "SUCCESS" and blocking:
        out.append("best-practices-blocking: a SUCCESS record has 0 blocking fail")


def _summarize_log(path: str | Path) -> dict[str, Any]:
    """Summarize and redact a call log; malformed input is a ``GuardError``."""
    try:
        return _redacted(mcp_guard.summarize(path))
    except mcp_guard.GuardError:
        raise
    except (UnicodeDecodeError, TypeError, ValueError) as error:
        raise mcp_guard.GuardError(
            "the call log is not valid UTF-8 text made of call records"
        ) from error


def _check_mcp_log(record: dict[str, Any], ctx: Context, out: list[str]) -> None:
    """The ``mcp`` summary equals the summary of the lines of ``mcp-calls.jsonl``."""
    node = _own_extension(record)
    if ctx.mcp_log is None or "mcp" not in node:
        return
    try:
        expected = _summarize_log(ctx.mcp_log)
    except mcp_guard.GuardError as error:
        out.append(f"mcp-log: {error}")
        return
    if node["mcp"] != expected:
        out.append("mcp-log: the mcp summary differs from mcp-calls.jsonl")


def _check_own_extension(
    record: dict[str, Any], node: dict[str, Any], out: list[str]
) -> None:
    known = (*EXTENSION_KEYS, *OPTIONAL_EXTENSION_KEYS)
    for key in sorted(set(node) - set(known)):
        out.append(f"extension-key: extensions.{WORKER} has unknown key {key!r}")
    for key, rule, message, valid in _extension_rules():
        if key in node and not valid(node[key]):
            out.append(f"{rule}: extensions.{WORKER}.{key} {message}")
    _check_components(node, out)
    _check_mcp(node, out)
    _check_best_practices(record, node, out)
    if record.get("status") == "SUCCESS" and record.get("worker") == WORKER:
        out.extend(
            f"extension-key: SUCCESS needs extensions.{WORKER}.{key}"
            for key in EXTENSION_KEYS
            if key not in node
        )


def _check_extensions(record: dict[str, Any], out: list[str]) -> None:
    extensions = record.get("extensions")
    if "extensions" not in record:
        return
    if not isinstance(extensions, dict):
        out.append("extensions-shape: extensions must be an object")
        return
    for name, node in extensions.items():
        if not (isinstance(name, str) and _WORKER.fullmatch(name)):
            out.append(f"extensions-name: {name!r} must match ^[a-z][a-z0-9-]*$")
        elif not isinstance(node, dict):
            out.append(f"extensions-shape: extensions.{name} must be an object")
    own = extensions.get(WORKER)
    if isinstance(own, dict):
        _check_own_extension(record, own, out)
    elif record.get("worker") == WORKER and record.get("status") == "SUCCESS":
        out.append(f"extension-key: SUCCESS needs extensions.{WORKER}")


def _strings(node: Any, where: str) -> list[tuple[str, str]]:
    if isinstance(node, str):
        return [(where, node)]
    if isinstance(node, dict):
        pairs = [(f"{where}.{key}", key) for key in node if isinstance(key, str)]
        return pairs + [
            item
            for key, value in node.items()
            for item in _strings(value, f"{where}.{key}")
        ]
    if isinstance(node, list):
        return [
            item
            for index, value in enumerate(node)
            for item in _strings(value, f"{where}[{index}]")
        ]
    return []


def _check_secrets(record: dict[str, Any], out: list[str]) -> None:
    for where, value in _strings(record, "record"):
        if redact(value) != value:
            out.append(f"secret-shape: {where} holds a secret-shaped string")


def _gates(record: dict[str, Any]) -> list[dict[str, Any]]:
    gates = record.get("gates")
    if not isinstance(gates, list):
        return []
    return [
        gate for gate in gates if isinstance(gate, dict) and set(gate) == set(GATE_KEYS)
    ]


def _own_extension(record: dict[str, Any]) -> dict[str, Any]:
    extensions = record.get("extensions") if isinstance(record, dict) else None
    own = extensions.get(WORKER) if isinstance(extensions, dict) else None
    return own if isinstance(own, dict) else {}


def services_touched(paths: list[str], profile: dict[str, Any]) -> int:
    """Recompute S1 of the scale decision with ``scale_select.compute``.

    The change list carries no line counts or contract change here: only S1,
    the number of distinct service directories, is read from the result.
    """
    changes = {
        "files": [{"path": path, "lines": 0} for path in paths],
        "contract_change": "none",
    }
    scale = profile.get("scale")
    decision = scale_select.compute(changes, scale if isinstance(scale, dict) else {})
    return int(decision["signals"]["S1"])


def _rs_claims(record: dict[str, Any]) -> bool:
    return any(
        gate["name"] == RS_GATE
        and gate["outcome"] == "not run"
        and gate["reason"] == RS_REASON
        for gate in _gates(record)
    )


def _check_rs(record: dict[str, Any], ctx: Context, out: list[str]) -> None:
    """RS ``not applicable`` holds only when S1 is 0, recomputed from the diff."""
    if not _rs_claims(record):
        return
    claimed = _own_extension(record).get("services_touched")
    if not (_is_int(claimed) and claimed == 0):
        out.append("rs-not-applicable: services_touched must be 0")
    elif ctx.profile is None or ctx.paths is None:
        out.append("rs-not-applicable: needs --profile and a diff or change list")
    else:
        computed = services_touched(ctx.paths, ctx.profile)
        if computed != 0:
            out.append(
                f"rs-not-applicable: the diff touches {computed} service "
                "directories, not 0"
            )


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _bootstrap_entry_problems(profile: dict[str, Any], today: date) -> list[str]:
    entry = profile.get("bootstrap")
    if not isinstance(entry, dict):
        return ["the profile has no bootstrap entry"]
    repository = (profile.get("project") or {}).get("repo")
    until = _parse_date(entry.get("until"))
    checks = (
        (
            entry.get("waive") == [R3_GATE],
            f"the bootstrap entry must waive exactly [{R3_GATE}]",
        ),
        (
            repository in (entry.get("repositories") or []),
            "the bootstrap entry does not list this repository",
        ),
        (
            until is not None and until >= today,
            "the bootstrap entry is expired or has no valid until date",
        ),
        (_non_empty(entry.get("approved_by")), "the bootstrap entry lacks approved_by"),
        (
            _non_empty(entry.get("approval_ref")),
            "the bootstrap entry lacks approval_ref",
        ),
        (
            (profile.get("make") or {}).get("stack_test") is None,
            "make.stack_test is mapped, bootstrap mode is forbidden",
        ),
    )
    return [message for ok, message in checks if not ok]


def _bootstrap_contract_problems(
    profile: dict[str, Any], contract: dict[str, Any] | None
) -> list[str]:
    if contract is None:
        return ["the platform contract was not read"]
    problems: list[str] = []
    if (contract.get("stack") or {}).get("status") == "available":
        problems.append("stack.status is available, bootstrap mode is forbidden")
    # An omitted ceiling is 1, the default of the profile validator.
    ceiling = (profile.get("bootstrap") or {}).get("contract_version_ceiling", 1)
    version = contract.get("contract_version")
    if not _positive(ceiling):
        problems.append("contract_version_ceiling must be a positive integer")
    elif not _positive(version):
        problems.append("contract_version must be a positive integer")
    elif version > ceiling:
        problems.append("contract_version is above contract_version_ceiling")
    return problems


def _bootstrap_problems(record: dict[str, Any], ctx: Context) -> list[str]:
    if ctx.profile is None:
        return ["needs --profile with a bootstrap entry"]
    today = ctx.today or date.today()
    problems = _bootstrap_entry_problems(ctx.profile, today)
    problems += _bootstrap_contract_problems(ctx.profile, ctx.contract)
    reference = (ctx.profile.get("bootstrap") or {}).get("approval_ref")
    notes = record.get("degrade_notes")
    named = isinstance(notes, list) and any(
        isinstance(note, str)
        and note.startswith(BOOTSTRAP_NOTE)
        and isinstance(reference, str)
        and reference in note
        for note in notes
    )
    if not named:
        problems.append(
            f"degrade_notes lacks a {BOOTSTRAP_NOTE} line naming the approval_ref"
        )
    return problems


def _required_names(ctx: Context, gates: list[dict[str, Any]]) -> set[str]:
    quality = (ctx.profile or {}).get("quality") or {}
    listed = quality.get("required_gates")
    if isinstance(listed, list):
        return {name for name in listed if isinstance(name, str)}
    return {gate["name"] for gate in gates if isinstance(gate["name"], str)}


def _not_run_problem(
    gate: dict[str, Any], record: dict[str, Any], ctx: Context
) -> str | None:
    """Return the violation for a ``not run`` required gate, None when waived."""
    if gate["name"] == RS_GATE and gate["reason"] == RS_REASON:
        return None
    if gate["name"] == R3_GATE and gate["reason"] == R3_REASON:
        problems = _bootstrap_problems(record, ctx)
        return f"bootstrap-waiver: {'; '.join(problems)}" if problems else None
    return f"not-run-gate: required gate {gate['name']!r} is not run"


def _check_outcomes(
    record: dict[str, Any], ctx: Context, out: list[str], required: set[str]
) -> None:
    for gate in _gates(record):
        if gate["outcome"] == "failed":
            out.append(f"failed-gate: gate {gate['name']!r} failed")
        elif gate["outcome"] == "not run" and gate["name"] in required:
            problem = _not_run_problem(gate, record, ctx)
            if problem:
                out.append(problem)


def _check_success(record: dict[str, Any], ctx: Context, out: list[str]) -> None:
    gates = _gates(record)
    required = _required_names(ctx, gates)
    _check_outcomes(record, ctx, out, required)
    if ctx.profile is not None:
        absent = sorted(required - {gate["name"] for gate in gates})
        out.extend(f"required-gate-missing: gate {n!r} is absent" for n in absent)
    if not any(g["name"] == FR_NFR_GATE and g["outcome"] == "passed" for g in gates):
        out.append(f"fr-nfr-gate: {FR_NFR_GATE} must be passed in a SUCCESS record")
    if not any(g["name"] == REVIEW_GATE and g["outcome"] == "passed" for g in gates):
        out.append(f"review-gate: {REVIEW_GATE} must be passed in a SUCCESS record")


def validate(record: Any, ctx: Context | None = None) -> list[str]:
    """Return every violated rule of a record, in a fixed order."""
    ctx = ctx or Context()
    if not isinstance(record, dict):
        return ["record-shape: the record must be a JSON object"]
    out: list[str] = []
    _check_core_keys(record, out)
    _check_scalars(record, out)
    _check_stages(record, out)
    _check_gates(record, out)
    _check_lists(record, out)
    _check_escalation(record, out)
    _check_extensions(record, out)
    _check_secrets(record, out)
    _check_rs(record, ctx, out)
    _check_mcp_log(record, ctx, out)
    if record.get("status") == "SUCCESS":
        _check_success(record, ctx, out)
    return out


def _ordered(merged: dict[str, Any]) -> dict[str, Any]:
    keep_escalation = merged["status"] == "ESCALATED"
    ordered = {
        key: merged[key]
        for key in CORE_KEYS
        if key in merged and (key != "escalation" or keep_escalation)
    }
    extras = {key: value for key, value in merged.items() if key not in CORE_KEYS}
    return {**ordered, **extras}


def render(facts: Any) -> dict[str, Any]:
    """Return the record of a finished run with its keys in the fixed order."""
    if not isinstance(facts, dict):
        raise RecordError("facts must be a JSON object")
    optional = (*_DEFAULTS, "schema_version", "escalation")
    missing = [k for k in CORE_KEYS if k not in optional and k not in facts]
    if missing:
        raise RecordError(f"facts lack {', '.join(missing)}")
    merged = {**copy.deepcopy(_DEFAULTS), **copy.deepcopy(facts)}
    merged["schema_version"] = SCHEMA_VERSION
    return _ordered(merged)


def _redacted(node: Any) -> Any:
    if isinstance(node, str):
        return redact(node)
    if isinstance(node, dict):
        return {redact(key): _redacted(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_redacted(value) for value in node]
    return node


def mcp_summary(log_path: str | Path) -> dict[str, Any]:
    """Return the summary of ``mcp-calls.jsonl`` with no credential value in it."""
    try:
        return _summarize_log(log_path)
    except mcp_guard.GuardError as error:
        raise RecordError(str(error)) from error


def with_extensions(
    facts: Any,
    *,
    components: list[str] | None = None,
    mcp_log: str | Path | None = None,
    best_practices: str | None = None,
) -> Any:
    """Return facts whose own extension carries components, mcp and best_practices.

    ``components`` is stored sorted without duplicates (empty for a docs-only
    run). An argument left out leaves its key as the facts hold it; facts that
    are not an object are returned for ``render`` to refuse.
    """
    if not isinstance(facts, dict):
        return facts
    merged = copy.deepcopy(facts)
    extensions = merged.setdefault("extensions", {})
    own = extensions.setdefault(WORKER, {}) if isinstance(extensions, dict) else None
    if not isinstance(own, dict):
        raise RecordError(f"facts extensions.{WORKER} must be an object")
    if components is not None:
        own["components"] = sorted(set(components))
    if mcp_log is not None:
        own["mcp"] = mcp_summary(mcp_log)
    if best_practices is not None:
        own["best_practices"] = best_practices.strip()
    return merged


def _escalation_line(record: dict[str, Any]) -> str:
    escalation = record.get("escalation")
    if not isinstance(escalation, dict):
        return "none"
    return (
        f"{escalation.get('stage')}: {escalation.get('blocking_finding')} "
        f"(owner {escalation.get('owner')})"
    )


def human_report(record: dict[str, Any], task: str | None = None) -> str:
    """Return the eight-field report; ``result:`` equals the record status."""
    stages = ", ".join(f"{s['stage']}={s['result']}" for s in record["stages"])
    not_run = [g["name"] for g in record["gates"] if g["outcome"] == "not run"]
    values = {
        "task": task or f"issue #{record['issue']}",
        "branch": record["branch"],
        "result": record["status"],
        "stages": stages or "none",
        "artifacts": ", ".join(record["evidence"]) or "none",
        "degrade_notes": "; ".join(record["degrade_notes"]) or "none",
        "targets_not_run": ", ".join(not_run) or "none",
        "escalation": _escalation_line(record),
    }
    return "".join(f"{field}: {values[field]}\n" for field in REPORT_FIELDS)


def comment_marker(record: dict[str, Any]) -> str:
    """Return the marker that keys the comment by head SHA."""
    return f"{MARKER}\n<!-- head: {record['head_sha']} -->"


def comment_body(record: dict[str, Any]) -> str:
    """Return the comment body: the marker and one fenced json block."""
    block = json.dumps(record, indent=2)
    return f"{comment_marker(record)}\n```json\n{block}\n```\n"


def post(
    record: dict[str, Any],
    ctx: Context,
    *,
    repo: str,
    issue: int,
    pr: int | None,
    allow_network: bool,
    runner: gh.Runner = gh.default_runner,
) -> list[dict[str, Any]]:
    """Validate, then upsert the comment on the issue and on the pull request."""
    if ctx.mcp_log is None and "mcp" in _own_extension(record):
        raise InvalidRecordError(
            "mcp-log: a record with an mcp summary needs --mcp-log to be posted"
        )
    violations = validate(record, ctx)
    if violations:
        raise InvalidRecordError(
            "refusing to post an invalid record: " + "; ".join(violations)
        )
    if not allow_network:
        raise gh.NetworkRefusedError("posting a comment requires --allow-network")
    author = gh.current_login(runner)
    targets = [("issue", issue)] + ([("pr", pr)] if pr is not None else [])
    posted = []
    for label, number in targets:
        stored = gh.upsert(
            repo,
            number,
            comment_marker(record),
            author,
            comment_body(record),
            allow_network=True,
            runner=runner,
        )
        posted.append(
            {
                "target": label,
                "number": number,
                "comment_id": stored["id"],
                "created": stored["created"],
            }
        )
    return posted


def _read_json(path: str) -> Any:
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text("utf-8")
        return json.loads(text)
    except (OSError, ValueError) as error:
        raise RecordError(f"cannot read JSON from {path}: {error}") from error


def git_diff_names(base: str, head: str, cwd: Path | None = None) -> list[str]:
    """Return ``git diff --name-only base...head`` run in ``cwd`` as a list of paths."""
    for ref in (base, head):
        if not _REF.fullmatch(ref):
            raise RecordError(f"{ref!r} is not a usable git ref")
    try:
        result = subprocess.run(
            ["git", "diff", "--name-only", f"{base}...{head}", "--"],
            capture_output=True,
            text=True,
            check=False,
            timeout=gh.DEFAULT_TIMEOUT,
            cwd=cwd,
        )  # nosec B603 B607
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RecordError(f"git could not run: {error}") from error
    if result.returncode != 0:
        raise RecordError(f"git diff failed: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line]


def _change_paths(path: str) -> list[str]:
    data = _read_json(path)
    files = data.get("files") if isinstance(data, dict) else None
    paths = (
        [f.get("path") for f in files if isinstance(f, dict)]
        if isinstance(files, list)
        else None
    )
    if paths is None or not all(isinstance(p, str) for p in paths):
        raise RecordError(f"{path} must hold files: [{{path: ...}}]")
    return paths


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        data = miniyaml.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RecordError(f"cannot read {path}: {error}") from error
    if not isinstance(data, dict):
        raise RecordError(f"{path} must hold a mapping")
    return data


# The bootstrap findings that ``validate`` rechecks against the record and the
# contract at run time. Every other finding, a missing or mistyped field included,
# keeps the profile invalid, so a malformed entry never reaches the waiver check.
_RECHECKED_BOOTSTRAP_FINDINGS = frozenset(
    {
        ("bootstrap", "forbidden: stack.status is available"),
        ("bootstrap", "forbidden: make.stack_test is set"),
        ("bootstrap", "platform contract unreadable"),
        ("bootstrap.contract_version_ceiling", "below the contract_version"),
        ("bootstrap.until", "expired"),
        ("bootstrap.repositories", "the current repository is not listed"),
    }
)


def _load_profile_for_waiver(path: str) -> dict[str, Any]:
    """Load a profile; bootstrap findings stay data for the R3 waiver check."""
    try:
        profile = miniyaml.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RecordError(f"profile is invalid: cannot read {path}") from error
    findings = [
        finding
        for finding in validate_profile.validate(profile)
        if finding not in _RECHECKED_BOOTSTRAP_FINDINGS
    ]
    if findings or not isinstance(profile, dict):
        raise RecordError(f"profile is invalid: {findings}")
    return profile


def build_context(
    args: argparse.Namespace, differ: Callable[[str, str], list[str]] = git_diff_names
) -> Context:
    """Read the profile, the contract and the paths named on the command line."""
    if bool(args.base) != bool(args.head) or (args.changes and args.base):
        raise RecordError("use either --base with --head, or --changes")
    paths = None
    if args.changes:
        paths = _change_paths(args.changes)
    elif args.base:
        paths = differ(args.base, args.head)
    profile = contract = None
    if args.profile:
        profile = _load_profile_for_waiver(args.profile)
        contract = _load_yaml(Path(args.contract))
    return Context(profile=profile, paths=paths, contract=contract)


def _add_context_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--profile")
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--changes")
    parser.add_argument("--contract", default=str(DEFAULT_CONTRACT))
    parser.add_argument("record", help="record file, - for stdin")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Result record.")
    sub = parser.add_subparsers(dest="command", required=True)
    render_parser = sub.add_parser("render")
    render_parser.add_argument("facts", help="facts file, - for stdin")
    render_parser.add_argument("--format", choices=("json", "report"), default="json")
    render_parser.add_argument("--task")
    render_parser.add_argument("--out", type=Path)
    render_parser.add_argument(
        "--slug", help="write to target/do-sdlc/result/<issue>-<slug>.json"
    )
    render_parser.add_argument(
        "--components", help="comma separated component ids, empty for none"
    )
    render_parser.add_argument("--mcp-log", help="path of mcp-calls.jsonl")
    render_parser.add_argument(
        "--best-practices", help="the line printed by best_practice.py check"
    )
    validate_parser = sub.add_parser("validate")
    _add_context_arguments(validate_parser)
    validate_parser.add_argument("--mcp-log", help="path of mcp-calls.jsonl")
    post_parser = sub.add_parser("post")
    _add_context_arguments(post_parser)
    post_parser.add_argument("--mcp-log", help="path of mcp-calls.jsonl")
    post_parser.add_argument("--issue", required=True, type=int)
    post_parser.add_argument("--pr", type=int)
    post_parser.add_argument("--repo")
    post_parser.add_argument("--allow-network", action="store_true")
    return parser


def _run_render(args: argparse.Namespace) -> str:
    components = (
        None
        if args.components is None
        else [item for item in args.components.split(",") if item]
    )
    facts = with_extensions(
        _read_json(args.facts),
        components=components,
        mcp_log=args.mcp_log,
        best_practices=args.best_practices,
    )
    record = render(facts)
    text = json.dumps(record, indent=2) + "\n"
    if args.slug is not None and args.out is not None:
        raise RecordError("--slug and --out exclude each other")
    if args.slug is not None:
        out = Path(record_path(record["issue"], args.slug))
    else:
        out = args.out
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return human_report(record, args.task) if args.format == "report" else text


def _run_validate(args: argparse.Namespace, differ: Callable) -> tuple[int, str]:
    record = _read_json(args.record)
    ctx = dataclasses.replace(build_context(args, differ), mcp_log=args.mcp_log)
    violations = validate(record, ctx)
    if violations:
        return 1, "".join(f"VIOLATION: {item}\n" for item in violations)
    return 0, "VALID\n"


def _run_post(args: argparse.Namespace, differ: Callable, runner: gh.Runner) -> str:
    record = _read_json(args.record)
    ctx = dataclasses.replace(build_context(args, differ), mcp_log=args.mcp_log)
    repo = args.repo or ((ctx.profile or {}).get("project") or {}).get("repo")
    if not repo:
        raise RecordError("post needs --repo or a --profile with project.repo")
    posted = post(
        record,
        ctx,
        repo=repo,
        issue=args.issue,
        pr=args.pr,
        allow_network=args.allow_network,
        runner=runner,
    )
    return json.dumps(posted, indent=2) + "\n"


def main(
    argv: list[str] | None = None,
    runner: gh.Runner = gh.default_runner,
    differ: Callable[[str, str], list[str]] = git_diff_names,
) -> int:
    """Run the CLI; map conflicts to 3, refusals and bad input to 2."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "render":
            sys.stdout.write(_run_render(args))
        elif args.command == "validate":
            code, text = _run_validate(args, differ)
            sys.stdout.write(text)
            return code
        else:
            sys.stdout.write(_run_post(args, differ, runner))
    except gh.ConflictError as error:
        print(f"result_record: conflict: {error}", file=sys.stderr)
        return gh.EXIT_CONFLICT
    except (gh.NetworkRefusedError, RecordError, OSError) as error:
        print(f"result_record: {error}", file=sys.stderr)
        return 1 if isinstance(error, InvalidRecordError) else EXIT_USAGE
    except gh.GhError as error:
        print(f"result_record: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
