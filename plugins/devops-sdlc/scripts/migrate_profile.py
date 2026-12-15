#!/usr/bin/env python3
"""Convert a 0.1.0 JSON profile into the version 2 YAML profile (FR-9, NFR-17).

``targets[].stack_type`` becomes ``kind``. A command ``["make", X]`` becomes the
value of the existing ``make.*`` key of the stage it served, and only when the
stage maps to such a key and X is a bare make target name:

* the ``validate`` stage of a pulumi target maps to ``make.pulumi_validate``, unless
  its command needs credentials;
* the ``test`` stage maps to ``make.stack_test`` only when the 0.1.0 command was
  an end-to-end test (its make target name says ``e2e``); a unit-test command
  is not mapped;
* ``check``, ``security`` and ``preview`` have no matching key and are not mapped.

Whatever version 2 cannot hold is never dropped silently: every unmapped command,
every target of the removed terraform and terraspace engines, every credentialed
command at every stage (the validate stage included) and every environment entry
(stack, account id, region, backend) is printed as one ``degrade_notes: <text>`` line
on standard output.
The output file starts from the shipped defaults for the keys the 0.1.0 profile
did not have, is written with ``miniyaml.dumps`` and is checked with
``validate_profile.validate`` before it is written, so it always validates and a
second run on the same input is byte-identical.

Usage: ``migrate_profile.py --json FILE --out FILE``

Exit codes: 0 migrated, 1 nothing can be migrated (the result does not validate, for
example because only terraform or terraspace targets were present; no file is written; a
profile that keeps a helm target alone exits 0), 2 usage error or an input that is not a
0.1.0 profile.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
import validate_profile  # noqa: E402
from redaction import redact  # noqa: E402

__all__ = ["MigrationError", "main", "migrate"]

STAGES = ("validate", "test", "check", "security", "preview")
REMOVED_ENGINES = ("terraform", "terraspace")
ENV_FIELDS = ("stack", "account_id", "region", "backend")
DEFAULT_MODELS = {
    "review": "claude-opus-5-5",
    "judge": "claude-opus-5-5",
    "plan": "claude-sonnet-5-5",
    "implement": "claude-sonnet-5-5",
}
DEFAULT_PLATFORM_CONTRACT = "contract/platform-contract.yml"

_BARE_TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_E2E = re.compile(r"e2e|end-to-end", re.IGNORECASE)


class MigrationError(ValueError):
    """The input is not a readable 0.1.0 profile."""


def _mapped_key(stage: str, kind: str, make_target: str) -> str | None:
    """The existing ``make.*`` key a 0.1.0 stage served, or ``None``."""
    if stage == "validate" and kind == "pulumi":
        return "pulumi_validate"
    if stage == "test" and _E2E.search(make_target):
        return "stack_test"
    return None


def _why_unmapped(stage: str, kind: str, argv: list[str]) -> str:
    """The reason a command is not copied, checked in a fixed order."""
    if argv[0] != "make" or len(argv) != 2:
        return "not a bare make target"
    if not _BARE_TARGET.fullmatch(argv[1]):
        return "not a bare make target name"
    if stage == "test":
        return "unit-test command has no make key in schema 2"
    if stage == "validate":
        return f"{kind} validation has no make key in schema 2"
    return f"the {stage} stage has no make key in schema 2"


def _migrate_command(
    target_id: str,
    kind: str,
    stage: str,
    command: dict,
    make: dict[str, str | None],
    notes: list[str],
) -> None:
    argv = command["argv"]
    label = f"target {target_id} command {stage}: argv {json.dumps(argv)}"
    if command["requires_credentials"]:
        notes.append(f"{label} requires credentials, not migrated")
        return
    key = None
    if argv[0] == "make" and len(argv) == 2 and _BARE_TARGET.fullmatch(argv[1]):
        key = _mapped_key(stage, kind, argv[1])
    if key is None:
        notes.append(f"{label} not mapped: {_why_unmapped(stage, kind, argv)}")
    elif make[key] not in (None, argv[1]):
        notes.append(f"{label} not mapped: make.{key} is already {make[key]}")
    else:
        make[key] = argv[1]


def _migrate_environments(target_id: str, environments: dict, notes: list[str]):
    for name in sorted(environments):
        entry = environments[name]
        values = ", ".join(f"{field}={entry[field]}" for field in ENV_FIELDS)
        notes.append(
            f"target {target_id} environment {name}: {values} "
            "not representable in schema 2"
        )


def _migrate_target(
    target: dict,
    make: dict[str, str | None],
    notes: list[str],
) -> dict | None:
    target_id, kind = target["id"], target["stack_type"]
    _migrate_environments(target_id, target["environments"], notes)
    if kind in REMOVED_ENGINES:
        notes.append(f"target {target_id}: engine {kind} no longer exists, dropped")
        for stage in STAGES:
            command = target["commands"][stage]
            if command is not None:
                argv = json.dumps(command["argv"])
                notes.append(f"target {target_id} command {stage}: argv {argv} dropped")
        return None
    for stage in STAGES:
        command = target["commands"][stage]
        if command is not None:
            _migrate_command(target_id, kind, stage, command, make, notes)
    return {"id": target_id, "kind": kind, "root": target["root"]}


def _check_input(profile: Any) -> None:
    """Shape checks that the migration relies on; 0.1.0 validated the rest."""
    if not isinstance(profile, dict) or profile.get("schema_version") != 1:
        raise MigrationError("not a 0.1.0 profile: schema_version must be 1")
    project = profile.get("project")
    targets = profile.get("targets")
    if not isinstance(project, dict) or not isinstance(targets, list):
        raise MigrationError("not a 0.1.0 profile: project and targets are required")
    for target in targets:
        _check_target(target)


def _check_target(target: Any) -> None:
    if not isinstance(target, dict):
        raise MigrationError("not a 0.1.0 profile: a target is not a mapping")
    keys = ("id", "stack_type", "root")
    if not all(isinstance(target.get(key), str) for key in keys):
        raise MigrationError("not a 0.1.0 profile: target id, stack_type, root")
    _check_environments(target.get("environments"))
    commands = target.get("commands")
    if not isinstance(commands, dict):
        raise MigrationError("not a 0.1.0 profile: commands")
    for stage in STAGES:
        _check_command(commands.get(stage, False))


def _check_environments(environments: Any) -> None:
    if not isinstance(environments, dict):
        raise MigrationError("not a 0.1.0 profile: environments")
    for entry in environments.values():
        if not isinstance(entry, dict) or not all(f in entry for f in ENV_FIELDS):
            raise MigrationError("not a 0.1.0 profile: environment entry fields")


def _check_command(command: Any) -> None:
    if command is None:
        return
    argv = command.get("argv") if isinstance(command, dict) else None
    credentials = command.get("requires_credentials") if argv else None
    if not isinstance(argv, list) or not all(isinstance(t, str) for t in argv):
        raise MigrationError("not a 0.1.0 profile: command argv")
    if not argv or not isinstance(credentials, bool):
        raise MigrationError("not a 0.1.0 profile: command argv and credentials")


def _defaults() -> dict:
    return {
        "quality": {
            "max_trivy_high_critical": 0,
            "max_kube_linter_findings": 0,
            "max_policy_failures": 0,
            "required_gates": list(validate_profile.DEFAULT_GATES),
        },
        "scale": {"quick_max_lines": 200, "enterprise_min_services": 3},
        "platform_contract": DEFAULT_PLATFORM_CONTRACT,
        "contexts": {"local": ["k3d-*"], "main": [], "rehearsal": []},
        "models": dict(DEFAULT_MODELS),
        "versions": {},
    }


def migrate(profile: Any) -> tuple[dict, list[str]]:
    """Return the version 2 profile and the ``degrade_notes`` lines."""
    _check_input(profile)
    make: dict[str, str | None] = dict.fromkeys(validate_profile.MAKE_KEYS)
    notes: list[str] = []
    targets = []
    for target in profile["targets"]:
        migrated = _migrate_target(target, make, notes)
        if migrated is not None:
            targets.append(migrated)
    project = profile["project"]
    result: dict[str, Any] = {
        "schema_version": validate_profile.SCHEMA_VERSION,
        "project": {"name": project.get("name"), "repo": project.get("repo")},
        "targets": targets,
        "make": make,
        "engines": ["pulumi"] if targets else [],
    }
    result.update(_defaults())
    return result, notes


def _write_atomic(path: Path, text: str) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".migrate-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "strerror", None) or str(exc)
        raise MigrationError(f"cannot read {path}: {reason}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate a 0.1.0 JSON profile.")
    parser.add_argument("--json", required=True, help="0.1.0 profile file")
    parser.add_argument("--out", required=True, help="version 2 YAML profile to write")
    args = parser.parse_args(argv)
    try:
        profile, notes = migrate(_read_json(Path(args.json)))
        out = Path(args.out)
        findings = validate_profile.validate(profile)
        if findings:
            raise _Unmigratable([f"{key}: {reason}" for key, reason in findings], notes)
        _write_atomic(out, miniyaml.dumps(profile))
    except MigrationError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except _Unmigratable as error:
        for line in error.notes:
            print(f"degrade_notes: {redact(line)}")
        for reason in error.reasons:
            print(f"VIOLATION: {reason}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: cannot write {args.out}: {error.strerror}", file=sys.stderr)
        return 2
    for line in notes:
        print(f"degrade_notes: {redact(line)}")
    print(f"MIGRATED: {args.out}")
    return 0


class _Unmigratable(Exception):
    def __init__(self, reasons: list[str], notes: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons
        self.notes = notes


if __name__ == "__main__":
    sys.exit(main())
