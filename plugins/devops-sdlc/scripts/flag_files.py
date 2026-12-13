#!/usr/bin/env python3
"""Offline checker of the flag files ``deploy/flags/test.yaml`` and ``prod.yaml``.

``flag_files.py check FILE --env test|prod [--peer FILE]`` applies the
``flags-lint`` rules of the platform contract (FR-27, FR-40, Story 2.8):

- the flag key matches the contract key pattern;
- the flag schema holds only known keys; ``ignoreWarnings`` and ``skipChecklist``
  are blockers wherever they appear;
- the code default (``codeDefault``) is present and false;
- the default variation (``defaultRule.variation``) is ``off``, or the control
  variant for an experiment, until the flag has completed the ``100`` ladder
  step (``ladderStep: "100"``), where the treatment may become the default
  variation while the code default stays off;
- an ``experiment`` block holds ``id``, ``hypothesis``, ``owner``,
  ``primary_metric``, ``guardrail_metrics``, ``variants``, ``control``,
  ``start_date``, ``max_duration``, ``min_sample_size`` and ``kill_rule``;
- every flag has an entry in both environment files; the peer file is the
  sibling file of the other environment unless ``--peer`` names it.

The module opens no connection and reads no environment variable, so it holds
no credential and prints none (NFR-4, NFR-13). Findings are redacted before
they are printed. Exit 0 prints ``OK``; exit 1 prints one
``VIOLATION: <rule>: <flag key>: <detail>`` line per finding; exit 2 means a
file cannot be read. The ``kill-shape`` and ``ladder`` commands follow in later
stories of the plan.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
from contract_check import LADDER, flag_key_valid  # noqa: E402
from redaction import redact  # noqa: E402

__all__ = ["check_file", "check_flags", "main"]

Finding = tuple[str, str, str]

ENVIRONMENTS = ("test", "prod")
FORBIDDEN_KEYS = ("ignoreWarnings", "skipChecklist")
FLAG_KEYS = (
    "variations",
    "defaultRule",
    "targeting",
    "experiment",
    "metadata",
    "disable",
    "trackEvents",
    "version",
    "scheduledRollout",
    "progressiveRollout",
    "codeDefault",
    "ladderStep",
)
EXPERIMENT_KEYS = (
    "id",
    "hypothesis",
    "owner",
    "primary_metric",
    "guardrail_metrics",
    "variants",
    "control",
    "start_date",
    "max_duration",
    "min_sample_size",
    "kill_rule",
)
OFF = "off"
FINAL_STEP = LADDER[-1]
FIRST_STEP = LADDER[0]
_DURATION = re.compile(r"[1-9][0-9]*[dw]")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TEXT_FIELDS = ("id", "hypothesis", "owner", "primary_metric", "kill_rule")


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _names(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(_text(v) for v in value)


def _duration(value: Any) -> bool:
    return isinstance(value, str) and bool(_DURATION.fullmatch(value))


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _date(value: Any) -> bool:
    if not (isinstance(value, str) and _DATE.fullmatch(value)):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


_VALIDATORS = {
    **dict.fromkeys(_TEXT_FIELDS, _text),
    "guardrail_metrics": _names,
    "variants": _names,
    "start_date": _date,
    "max_duration": _duration,
    "min_sample_size": _count,
}


def _forbidden(node: Any, key: str, out: list[Finding]) -> None:
    """Report every ``ignoreWarnings`` or ``skipChecklist`` key below ``node``."""
    if isinstance(node, dict):
        for name, child in node.items():
            if name in FORBIDDEN_KEYS:
                out.append(("forbidden key", key, f"{name} is not allowed"))
            _forbidden(child, key, out)
    elif isinstance(node, list):
        for child in node:
            _forbidden(child, key, out)


def _experiment_fields(key: str, block: dict, out: list[Finding]) -> None:
    for name in EXPERIMENT_KEYS:
        if name not in block:
            out.append(("experiment", key, f"missing field {name}"))
    for name in block:
        if name not in EXPERIMENT_KEYS:
            out.append(("flag schema", key, f"unknown experiment key {name}"))


def _invalid_fields(block: dict) -> list[str]:
    return [
        name
        for name, valid in _VALIDATORS.items()
        if name in block and not valid(block[name])
    ]


def _control_ok(block: dict) -> bool:
    variants = block.get("variants")
    if not isinstance(variants, list) or not _names(variants):
        return True
    return len(variants) >= 2 and block.get("control") in variants


def _experiment_values(key: str, block: dict, out: list[Finding]) -> None:
    bad = _invalid_fields(block)
    if not _control_ok(block):
        bad.append("control")
    for name in bad:
        out.append(("experiment", key, f"invalid field {name}"))


def _check_experiment(key: str, flag: dict, out: list[Finding]) -> dict | None:
    block = flag.get("experiment")
    if block is None:
        return None
    if not isinstance(block, dict):
        out.append(("experiment", key, "experiment is not a mapping"))
        return None
    _experiment_fields(key, block, out)
    _experiment_values(key, block, out)
    return block


def _default_variation(flag: dict) -> Any:
    rule = flag.get("defaultRule")
    return rule.get("variation") if isinstance(rule, dict) else None


def _off_is_falsy(flag: dict) -> bool:
    variations = flag.get("variations")
    if not isinstance(variations, dict) or OFF not in variations:
        return True
    return not variations[OFF]


def _check_default_rule(key: str, flag: dict, step: str, out: list[Finding]) -> None:
    rule = flag.get("defaultRule")
    if step == FINAL_STEP or not isinstance(rule, dict):
        return
    for field in ("percentage", "progressiveRollout"):
        if field in rule:
            out.append(("default variation", key, f"defaultRule holds {field}"))


def _check_defaults(
    key: str, flag: dict, experiment: dict | None, out: list[Finding]
) -> None:
    if flag.get("codeDefault") is not False:
        out.append(("code default", key, "codeDefault must be present and false"))
    step = flag.get("ladderStep", FIRST_STEP)
    if step not in LADDER:
        out.append(("ladder step", key, "ladderStep is not a ladder step"))
        return
    default = _default_variation(flag)
    if default is None:
        out.append(("default variation", key, "defaultRule.variation is missing"))
        return
    _check_default_rule(key, flag, step, out)
    if step == FINAL_STEP:
        return
    if experiment is not None:
        if default != experiment.get("control"):
            out.append(("default variation", key, "default is not the control"))
    elif default != OFF:
        out.append(("default variation", key, "default variation is on"))
    elif not _off_is_falsy(flag):
        out.append(
            ("default variation", key, "the off variation does not evaluate off")
        )


def _check_flag(key: Any, flag: Any, out: list[Finding]) -> None:
    name = str(key)
    if not flag_key_valid(name):
        out.append(("flag key", name, "key does not match the contract pattern"))
    if not isinstance(flag, dict):
        out.append(("flag schema", name, "flag is not a mapping"))
        return
    _forbidden(flag, name, out)
    for field in flag:
        if field not in FLAG_KEYS and field not in FORBIDDEN_KEYS:
            out.append(("flag schema", name, f"unknown key {field}"))
    experiment = _check_experiment(name, flag, out)
    _check_defaults(name, flag, experiment, out)


def check_flags(doc: Any, peer: Any = None) -> list[Finding]:
    """Return the findings of a parsed flag file, and of its peer coverage."""
    out: list[Finding] = []
    if not isinstance(doc, dict):
        return [("flag schema", "-", "the file is not a mapping of flags")]
    for key, flag in doc.items():
        _check_flag(key, flag, out)
    if isinstance(peer, dict):
        for key in doc:
            if key not in peer:
                out.append(("flag coverage", str(key), "no entry in the other file"))
        for key in peer:
            if key not in doc:
                out.append(("flag coverage", str(key), "no entry in this file"))
    return out


def _load(path: Path) -> tuple[Any, list[Finding]]:
    try:
        return miniyaml.loads(path.read_text(encoding="utf-8")), []
    except miniyaml.YamlError as error:
        return None, [("unreadable", "-", f"{path.name}: {error}")]


def check_file(path: str | Path, peer: str | Path) -> list[Finding]:
    """Read ``path`` and ``peer``; raise ``OSError`` when either is unreadable."""
    doc, out = _load(Path(path))
    other, peer_out = _load(Path(peer))
    if out or peer_out:
        return out + peer_out
    return check_flags(doc, other)


def _peer_of(args: argparse.Namespace) -> Path:
    if args.peer:
        return Path(args.peer)
    other = ENVIRONMENTS[1 - ENVIRONMENTS.index(args.env)]
    return Path(args.file).with_name(f"{other}.yaml")


def _cmd_check(args: argparse.Namespace) -> int:
    peer = _peer_of(args)
    try:
        findings = check_file(args.file, peer)
    except (OSError, UnicodeDecodeError) as error:
        print(redact(f"ERROR: cannot read the flag files: {error}"), file=sys.stderr)
        return 2
    for rule, key, detail in findings:
        print(redact(f"VIOLATION: {rule}: {key}: {detail}"))
    if findings:
        return 1
    print("OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the offline flag files.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check one flag file")
    check.add_argument("file", help="path of deploy/flags/<env>.yaml")
    check.add_argument("--env", required=True, choices=ENVIRONMENTS)
    check.add_argument("--peer", help="flag file of the other environment")
    check.set_defaults(func=_cmd_check)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
