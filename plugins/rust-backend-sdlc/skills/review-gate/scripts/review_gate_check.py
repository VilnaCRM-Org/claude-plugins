#!/usr/bin/env python3
"""Verify and render a review-gate record (schema ``review-gate/v1``).

Subcommands (``--head`` is the full 40-hex head commit):

* ``check --record FILE --head SHA`` exits 0 when all six reviewers pass on SHA.
* ``render --record FILE --head SHA`` prints the Markdown verdict table, but only
  when the record passes ``check`` for that head.

The security reviewer's ``summary`` must fullmatch the counts-only grammar
``<n> open[, <n> blocking][, <n> re-verified fixed]`` (ASCII digits). Its
verdict ``PASS`` needs an open count of 0.

Exit codes: 0 success, 1 gate failed (or render refused), 2 usage error,
unreadable or invalid record, or a malformed ``--head``.
Standard library only (Python 3.10+).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCHEMA = "review-gate/v1"
VERDICTS = ("PASS", "PASS WITH CONDITIONS", "FAIL")
MODES = ("full", "delta")
MAX_ROUND = 5
MIN_REASON = 10
CELL_CAP = 200
SHORT_SHA = 12
SHA_RE = re.compile(r"[0-9a-f]{40}")
SECURITY_SUMMARY_RE = re.compile(
    r"(?P<open>[0-9]+) open(, (?P<blocking>[0-9]+) blocking)?"
    r"(, [0-9]+ re-verified fixed)?"
)
ESCAPED = set("\\`*_[]<>&!@#|")
ZERO_WIDTH = "\u200b"
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
MODEL_RE = re.compile(
    r"(?:claude-(?:[0-9]+(?:-[0-9]+)?-)?)?(fable|opus|sonnet|haiku)"
    r"(?:-[A-Za-z0-9._\[\]-]+)?"
)

# role id -> (expected agent name, routed model). Order is the table order.
ROUTING = {
    "fr-nfr": ("gate-fr-nfr-reviewer", "opus"),
    "code": ("gate-code-reviewer", "opus"),
    "security": ("gate-security-reviewer", "opus"),
    "performance": ("gate-performance-reviewer", "opus"),
    "architecture": ("gate-architecture-reviewer", "opus"),
    "qa-ops": ("gate-qa-ops-reviewer", "opus"),
}

RECORD_ROLE = "record"
COLUMNS = ("Reviewer", "Agent", "Model", "Session", "Commit", "Verdict", "Summary")


class GateError(Exception):
    """Raised for unreadable or structurally invalid input (exit code 2)."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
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


def _label(value) -> str:
    """An id safe to echo: a short identifier, otherwise ``?``."""
    text = _text(value)
    return text if ID_RE.fullmatch(text) else "?"


def _family(value) -> str | None:
    """Model family (``opus``...) of an alias or full model id, else None."""
    match = MODEL_RE.fullmatch(_text(value))
    return match.group(1) if match else None


def _is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_sha(value) -> bool:
    return isinstance(value, str) and SHA_RE.fullmatch(value) is not None


def _check_agent_model(rev: dict, role: str) -> list[str]:
    reasons = []
    agent, model = ROUTING[role]
    if _text(rev.get("agent")) != agent:
        reasons.append(f"agent must be {agent}")
    if _family(rev.get("model")) == model:
        return reasons
    if len(_text(rev.get("model_override_reason"))) < MIN_REASON:
        reasons.append(
            f"model must be {model} (or give model_override_reason of "
            f"{MIN_REASON}+ characters)"
        )
    return reasons


def _check_commits(rev: dict, head: str) -> list[str]:
    reasons = []
    if not _is_sha(rev.get("commit")) or rev["commit"] != head:
        reasons.append("commit must be the 40-hex head")
    mode = rev.get("mode")
    if mode not in MODES:
        reasons.append("mode must be full or delta")
    elif mode == "delta" and not _is_sha(rev.get("reviewed_commit")):
        reasons.append("delta mode needs a 40-hex reviewed_commit")
    return reasons


def _check_identity(rev: dict, role: str, head: str) -> list[str]:
    reasons = _check_agent_model(rev, role) + _check_commits(rev, head)
    for key in ("session", "summary", "evidence"):
        if not _text(rev.get(key)):
            reasons.append(f"{key} is empty")
    if role == "security" and not _security_summary_ok(rev.get("summary")):
        reasons.append("security summary must be counts only")
    return reasons


def _security_summary_ok(summary) -> bool:
    if not isinstance(summary, str):
        return False
    return SECURITY_SUMMARY_RE.fullmatch(summary) is not None


def _positive(digits: str | None) -> bool:
    return bool(digits and digits.strip("0"))


def _summary_reasons(summary, verdict: str) -> list[str]:
    """Counts in the security summary that contradict a passing verdict."""
    match = SECURITY_SUMMARY_RE.fullmatch(summary) if isinstance(summary, str) else None
    if not match:
        return []
    reasons = []
    if _positive(match.group("blocking")):
        reasons.append("summary reports blocking findings under a passing verdict")
    if verdict == "PASS" and _positive(match.group("open")):
        reasons.append(
            "summary reports open findings: "
            "verdict must be PASS WITH CONDITIONS or FAIL"
        )
    return reasons


def _list_of(rev: dict, key: str) -> list:
    value = rev.get(key)
    return value if isinstance(value, list) else []


def _list_reasons(block: dict, key: str, name: str) -> list[str]:
    """An optional field, when present, must be a list."""
    if key in block and not isinstance(block[key], list):
        return [f"{name} must be a list"]
    return []


def _condition_reasons(cond) -> list[str]:
    if not isinstance(cond, dict):
        return ["condition is not an object"]
    label = _label(cond.get("id"))
    if cond.get("resolved") is not True:
        return [f"condition {label} is unresolved"]
    if not _text(cond.get("evidence")):
        return [f"condition {label} has no resolution evidence"]
    return []


def _conditions_reasons(rev: dict, verdict: str) -> list[str]:
    invalid = _list_reasons(rev, "conditions", "conditions")
    if invalid:
        return invalid
    conds = _list_of(rev, "conditions")
    if verdict == "PASS WITH CONDITIONS" and not conds:
        return ["PASS WITH CONDITIONS needs at least one condition"]
    return [reason for cond in conds for reason in _condition_reasons(cond)]


def _finding_reason(finding) -> list[str]:
    if not isinstance(finding, dict):
        return ["finding is not an object"]
    severity = finding.get("severity")
    if severity == "non-blocking":
        return []
    label = _label(finding.get("id"))
    if severity == "blocking":
        return [f"blocking finding {label} under a passing verdict"]
    return [f"finding {label} needs severity blocking or non-blocking"]


def _finding_reasons(rev: dict) -> list[str]:
    findings = _list_of(rev, "findings")
    reasons = [reason for item in findings for reason in _finding_reason(item)]
    return _list_reasons(rev, "findings", "findings") + reasons


def _check_verdict(rev: dict, role: str = "") -> list[str]:
    verdict = rev.get("verdict")
    if verdict not in VERDICTS:
        return ["verdict must be PASS, PASS WITH CONDITIONS or FAIL"]
    if verdict == "FAIL":
        return ["verdict is FAIL"]
    reasons = _finding_reasons(rev)
    if role == "security":
        reasons += _summary_reasons(rev.get("summary"), verdict)
    return reasons + _conditions_reasons(rev, verdict)


def _decision_reasons(decision) -> list[str]:
    if not isinstance(decision, dict):
        return ["partial decision is not an object"]
    missing = [k for k in ("id", "owner", "decision") if not _text(decision.get(k))]
    return [f"partial decision lacks {k}" for k in missing]


def _check_fr_nfr(rev: dict) -> list[str]:
    block = rev.get("fr_nfr")
    if not isinstance(block, dict):
        return ["fr_nfr block is missing"]
    reasons = _list_reasons(block, "partial_decisions", "fr_nfr.partial_decisions")
    if not _is_count(block.get("gap")) or block["gap"] != 0:
        reasons.append("fr_nfr.gap must be the integer 0")
    decisions = _list_of(block, "partial_decisions")
    if not _is_count(block.get("partial")) or block["partial"] != len(decisions):
        reasons.append("fr_nfr.partial must equal the number of partial_decisions")
    for decision in decisions:
        reasons += _decision_reasons(decision)
    return reasons


def review_reasons(rev: dict, role: str, head: str) -> list[str]:
    """All failure reasons for one reviewer entry (empty list means pass)."""
    reasons = _check_identity(rev, role, head) + _check_verdict(rev, role)
    if role == "fr-nfr":
        reasons += _check_fr_nfr(rev)
    elif "fr_nfr" in rev:
        reasons.append("fr_nfr is only allowed for the fr-nfr role")
    return reasons


def _group_by_role(reviewers: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for rev in reviewers:
        grouped.setdefault(_text(rev.get("role")), []).append(rev)
    return grouped


def _round_reasons(value) -> list[str]:
    if _is_count(value) and 1 <= value <= MAX_ROUND:
        return []
    return [f"round must be an integer 1 to {MAX_ROUND}"]


def _record_reasons(record: dict, head: str) -> list[str]:
    reasons = []
    if record.get("schema") != SCHEMA:
        reasons.append(f"schema must be {SCHEMA}")
    if not _is_sha(record.get("head_sha")) or record["head_sha"] != head:
        reasons.append("head_sha must be the 40-hex head")
    for key in ("plugin", "target"):
        if not _text(record.get(key)):
            reasons.append(f"{key} must be a non-empty string")
    return reasons + _round_reasons(record.get("round"))


def _role_reasons(entries: list[dict], role: str, head: str) -> list[str]:
    if not entries:
        return ["reviewer is missing"]
    if len(entries) > 1:
        return ["reviewer appears more than once"]
    return review_reasons(entries[0], role, head)


def evaluate(record: dict, head: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Return ``(failures, roles_to_rerun)`` for a loaded record."""
    failures = [(RECORD_ROLE, r) for r in _record_reasons(record, head)]
    rerun: list[str] = []
    grouped = _group_by_role(record["reviewers"])
    for role in grouped:
        if role not in ROUTING:
            failures.append((_label(role), "unknown reviewer role"))
    for role in ROUTING:
        reasons = _role_reasons(grouped.get(role, []), role, head)
        failures += [(role, reason) for reason in reasons]
        if reasons:
            rerun.append(role)
    return failures, rerun


def _head_arg(value: str) -> str:
    if not SHA_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("--head must be a full 40-hex commit sha")
    return value


def _print_failures(failures: list[tuple[str, str]], rerun: list[str], file) -> None:
    for role, reason in failures:
        print(f"REVIEW_GATE_FAIL: {role}: {reason}", file=file)
    if rerun:
        print(f"REVIEW_GATE_RERUN: {','.join(rerun)}", file=file)


def cmd_check(args: argparse.Namespace) -> int:
    record = load_record(args.record)
    failures, rerun = evaluate(record, args.head)
    if not failures:
        print(
            f"REVIEW_GATE: PASS ({len(ROUTING)}/{len(ROUTING)} on "
            f"{args.head[:SHORT_SHA]})"
        )
        return 0
    _print_failures(failures, rerun, sys.stdout)
    return 1


def _cell(value) -> str:
    """Escape untrusted text for a Markdown table cell, capped at CELL_CAP chars."""
    text = " ".join(str(value).split())[:CELL_CAP]
    text = text.replace("://", ":" + ZERO_WIDTH + "//")
    text = re.sub(r"(?i)www\.", lambda m: m.group(0)[:3] + ZERO_WIDTH + ".", text)
    out = []
    for ch in text:
        if ch in ESCAPED:
            out.append("\\" + ch + (ZERO_WIDTH if ch in "@#" else ""))
        else:
            out.append(ch)
    return "".join(out)


def _row(role: str, rev: dict) -> str:
    model = _text(rev["model"])
    cells = (
        role,
        ROUTING[role][0],
        _family(model) or "other",
        _cell(rev["session"]),
        rev["commit"][:SHORT_SHA],
        rev["verdict"],
        _cell(rev["summary"]),
    )
    return "| " + " | ".join(cells) + " |"


def cmd_render(args: argparse.Namespace) -> int:
    record = load_record(args.record)
    failures, rerun = evaluate(record, args.head)
    if failures:
        print("REVIEW_GATE_ERROR: render refused, record fails check", file=sys.stderr)
        _print_failures(failures, rerun, sys.stderr)
        return 1
    by_role = {_text(rev["role"]): rev for rev in record["reviewers"]}
    print("| " + " | ".join(COLUMNS) + " |")
    print("| " + " | ".join("---" for _ in COLUMNS) + " |")
    for role in ROUTING:
        print(_row(role, by_role[role]))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="review_gate_check.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    for name, func, text in (
        ("check", cmd_check, "verify the gate record on a head commit"),
        ("render", cmd_render, "print the Markdown verdict table (validated)"),
    ):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("--record", required=True)
        cmd.add_argument("--head", required=True, type=_head_arg)
        cmd.set_defaults(func=func)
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
