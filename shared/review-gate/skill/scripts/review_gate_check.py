#!/usr/bin/env python3
"""Verify and render a review-gate record (schema ``review-gate/v1``).

Subcommands:

* ``check --record FILE --head SHA`` exits 0 when all six reviewers pass on SHA.
* ``render --record FILE`` prints the Markdown verdict table.

Exit codes: 0 success, 1 gate failed, 2 usage or unreadable/invalid record.
Standard library only (Python 3.10+).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCHEMA = "review-gate/v1"
VERDICTS = ("PASS", "PASS WITH CONDITIONS", "FAIL")
SHORT_SHA = 12

# role id -> (expected agent name, routed model). Order is the table order.
ROUTING = {
    "fr-nfr": ("gate-fr-nfr-reviewer", "fable"),
    "code": ("gate-code-reviewer", "opus"),
    "security": ("gate-security-reviewer", "fable"),
    "performance": ("gate-performance-reviewer", "opus"),
    "architecture": ("gate-architecture-reviewer", "opus"),
    "qa-ops": ("gate-qa-ops-reviewer", "opus"),
}

RECORD_ROLE = "record"
COLUMNS = ("Reviewer", "Agent", "Model", "Session", "Commit", "Verdict", "Summary")


class GateError(Exception):
    """Raised for unreadable or structurally invalid input (exit code 2)."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # type: ignore[override]
        print(f"REVIEW_GATE_ERROR: {message}", file=sys.stderr)
        raise SystemExit(2)


def _text(value) -> str:
    """Stripped string for str values, otherwise the empty string."""
    return value.strip() if isinstance(value, str) else ""


def load_record(path: str) -> dict:
    """Read the JSON record or raise GateError."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise GateError(f"cannot read record {path}: {exc.strerror or exc}") from exc
    except ValueError as exc:
        raise GateError(f"record {path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise GateError("record must be a JSON object")
    reviewers = data.get("reviewers")
    if not isinstance(reviewers, list) or not all(
        isinstance(item, dict) for item in reviewers
    ):
        raise GateError("record 'reviewers' must be a list of objects")
    return data


def _is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_identity(rev: dict, role: str, head: str) -> list[str]:
    reasons = []
    agent, model = ROUTING[role]
    if _text(rev.get("agent")) != agent:
        reasons.append(f"agent must be {agent}")
    if _text(rev.get("commit")) != head:
        reasons.append("commit does not match head")
    if _text(rev.get("model")) != model and not _text(rev.get("model_override_reason")):
        reasons.append(f"model must be {model} (or give model_override_reason)")
    for key in ("session", "summary", "evidence"):
        if not _text(rev.get(key)):
            reasons.append(f"{key} is empty")
    return reasons


def _conditions(rev: dict) -> list:
    conds = rev.get("conditions")
    return conds if isinstance(conds, list) else []


def _condition_reasons(cond, with_evidence: bool) -> list[str]:
    if not isinstance(cond, dict):
        return ["condition is not an object"]
    label = _text(cond.get("id")) or "?"
    if cond.get("resolved") is not True:
        return [f"condition {label} is unresolved"]
    if with_evidence and not _text(cond.get("evidence")):
        return [f"condition {label} has no resolution evidence"]
    return []


def _check_verdict(rev: dict) -> list[str]:
    verdict = rev.get("verdict")
    if verdict not in VERDICTS:
        return ["verdict must be PASS, PASS WITH CONDITIONS or FAIL"]
    conds = _conditions(rev)
    if verdict == "FAIL":
        return ["verdict is FAIL"]
    reasons = []
    if verdict == "PASS WITH CONDITIONS" and not conds:
        reasons.append("PASS WITH CONDITIONS needs at least one condition")
    for cond in conds:
        reasons += _condition_reasons(cond, verdict == "PASS WITH CONDITIONS")
    return reasons


def _decision_reasons(decision) -> list[str]:
    if not isinstance(decision, dict):
        return ["partial decision is not an object"]
    missing = [k for k in ("id", "owner", "decision") if not _text(decision.get(k))]
    return [f"partial decision lacks {k}" for k in missing]


def _check_fr_nfr(rev: dict) -> list[str]:
    block = rev.get("fr_nfr")
    if not isinstance(block, dict):
        return ["fr_nfr block is missing"]
    reasons = []
    if not _is_count(block.get("gap")) or block["gap"] != 0:
        reasons.append("fr_nfr.gap must be the integer 0")
    decisions = block.get("partial_decisions")
    decisions = decisions if isinstance(decisions, list) else []
    if not _is_count(block.get("partial")) or block["partial"] != len(decisions):
        reasons.append("fr_nfr.partial must equal the number of partial_decisions")
    for decision in decisions:
        reasons += _decision_reasons(decision)
    return reasons


def review_reasons(rev: dict, role: str, head: str) -> list[str]:
    """All failure reasons for one reviewer entry (empty list means pass)."""
    reasons = _check_identity(rev, role, head) + _check_verdict(rev)
    if role == "fr-nfr":
        reasons += _check_fr_nfr(rev)
    return reasons


def _group_by_role(reviewers: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for rev in reviewers:
        grouped.setdefault(_text(rev.get("role")), []).append(rev)
    return grouped


def _record_reasons(record: dict, head: str) -> list[str]:
    reasons = []
    if record.get("schema") != SCHEMA:
        reasons.append(f"schema must be {SCHEMA}")
    if _text(record.get("head_sha")) != head:
        reasons.append("head_sha does not match --head")
    return reasons


def evaluate(record: dict, head: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Return ``(failures, roles_to_rerun)`` for a loaded record."""
    failures = [(RECORD_ROLE, r) for r in _record_reasons(record, head)]
    rerun: list[str] = []
    grouped = _group_by_role(record["reviewers"])
    for role in grouped:
        if role not in ROUTING:
            failures.append((role or "?", "unknown reviewer role"))
    for role in ROUTING:
        entries = grouped.get(role, [])
        reasons = _role_reasons(entries, role, head)
        failures += [(role, reason) for reason in reasons]
        if reasons:
            rerun.append(role)
    return failures, rerun


def _role_reasons(entries: list[dict], role: str, head: str) -> list[str]:
    if not entries:
        return ["reviewer is missing"]
    if len(entries) > 1:
        return ["reviewer appears more than once"]
    return review_reasons(entries[0], role, head)


def cmd_check(args: argparse.Namespace) -> int:
    record = load_record(args.record)
    failures, rerun = evaluate(record, args.head)
    if not failures:
        print(
            f"REVIEW_GATE: PASS ({len(ROUTING)}/{len(ROUTING)} on "
            f"{args.head[:SHORT_SHA]})"
        )
        return 0
    for role, reason in failures:
        print(f"REVIEW_GATE_FAIL: {role}: {reason}")
    if rerun:
        print(f"REVIEW_GATE_RERUN: {','.join(rerun)}")
    return 1


def _cell(value) -> str:
    text = " ".join(str(value if value is not None else "").split())
    return text.replace("|", "\\|")


def _row(rev: dict) -> str:
    commit = _text(rev.get("commit"))[:SHORT_SHA]
    cells = (
        rev.get("role"),
        rev.get("agent"),
        rev.get("model"),
        rev.get("session"),
        commit,
        rev.get("verdict"),
        rev.get("summary"),
    )
    return "| " + " | ".join(_cell(c) for c in cells) + " |"


def cmd_render(args: argparse.Namespace) -> int:
    record = load_record(args.record)
    print("| " + " | ".join(COLUMNS) + " |")
    print("| " + " | ".join("---" for _ in COLUMNS) + " |")
    for rev in record["reviewers"]:
        print(_row(rev))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="review_gate_check.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    check = sub.add_parser("check", help="verify the gate record on a head commit")
    check.add_argument("--record", required=True)
    check.add_argument("--head", required=True)
    check.set_defaults(func=cmd_check)
    render = sub.add_parser("render", help="print the Markdown verdict table")
    render.add_argument("--record", required=True)
    render.set_defaults(func=cmd_render)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except GateError as exc:
        print(f"REVIEW_GATE_ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
