#!/usr/bin/env python3
"""Delivery-scale selection and bundle check (FR-6, FR-15).

``scale_select.py --changes FILE --profile FILE [--label scale:NAME]`` reads the
planned change list ``{"files": [{"path": P, "lines": N}], "contract_change":
"none|additive|breaking"}`` and prints one JSON object::

    {"signals": {"S1": 2, "S2": true, "S3": "additive", "S4": false, "S5": false,
                 "S6": true, "S7": 640},
     "scale": "enterprise", "reason": "...", "label": null,
     "label_ignored": false, "degrade_notes": []}

The signals come from the profile globs and never from judgement. The rule, in
this order: ``enterprise`` when S4, S5 or S6 holds, or S1 reaches
``scale.enterprise_min_services``, or S3 is ``breaking``; else ``quick-flow``
when S1 is at most 1, none of S2 to S6 holds and S7 is at most
``scale.quick_max_lines``; else ``bmad-method``. An issue label ``scale:NAME``
may raise the result and never lowers it; a lowering label sets
``label_ignored`` and adds a degrade note. ``reason`` names the branch that
decided.

``scale_select.py bundle-check --scale S --dir D [--ledger FILE]`` checks that a
planning bundle holds the files and the ``prd.md`` headings its scale requires
and lists what is missing. The ledger check for the ``rollout-safety-reviewer``
pass of an enterprise bundle runs only when ``--ledger`` is given, because the
ledger writer belongs to a later story.

``scale_select.py platform --selection FILE [--catalog PATH] [--profile FILE]
[--sizes FILE]`` is the short form for platform changes (Story 8.22, FR-46,
FR-67). ``FILE`` is the output of ``component_catalog.py select``. It prints one
JSON object whose ``checks`` list holds every required proof, every drill and the
cost check, each proof and drill with the component ids that need it. The cost
check is the ``cost_check.py money`` run when ``--profile`` is given; it and the
bare node count of ``--sizes`` (``main_nodes``, else the length of ``nodes``) add
the three-node limit finding when the count is above three. A component id that
the catalog does not hold is a usage error (exit 2); a finding exits 1.

Exit codes: 0 success or complete bundle, 1 invalid profile, incomplete bundle or
a finding of ``platform``, 2 usage error or unreadable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import cost_check  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["bundle_check", "compute", "main", "platform_list"]

SCALES = ("quick-flow", "bmad-method", "enterprise")
CONTRACT_CHANGES = ("none", "additive", "breaking")
DEFAULT_QUICK_MAX_LINES = 200
DEFAULT_ENTERPRISE_MIN_SERVICES = 3
PROTECTED_PATH = "protected-config.toml"
QUICK_FILES = (
    "prd.md",
    "epics.md",
    "scale-decision.json",
    "rollout-plan.md",
    "flag-plan.md",
    "contract-table.md",
)
BMAD_FILES = ("research.md", "product-brief.md")
ENTERPRISE_FILES = ("architecture.md", "implementation-readiness.md")
PRD_HEADINGS = (
    "Executive Summary",
    "Functional Requirements",
    "Non-Functional Requirements",
    "Product Scope",
)
SAFETY_REVIEWER = "rollout-safety-reviewer"
VERDICT_LINE = re.compile(r"^Verdict:", re.MULTILINE)


class InputError(ValueError):
    """An input that cannot be read or has the wrong shape (exit 2)."""


def _glob_regex(pattern: str) -> re.Pattern[str]:
    """Translate a path glob: ``**/`` any directories, ``*`` one segment."""
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def _matches(path: str, patterns: list[str]) -> bool:
    return any(_glob_regex(pattern).match(path) for pattern in patterns)


def _service_directory(path: str, roots: list[str]) -> str | None:
    """The directory directly under the first service root that prefixes the path."""
    for root in roots:
        prefix = root if root.endswith("/") else root + "/"
        if path.startswith(prefix):
            segment, slash, _ = path[len(prefix) :].partition("/")
            return prefix + segment if slash and segment else None
    return None


def _signals(changes: dict, cfg: dict, protected: list[str]) -> dict:
    paths = [entry["path"] for entry in changes["files"]]
    roots = list(cfg.get("service_roots", []))
    services = {_service_directory(path, roots) for path in paths}
    services.discard(None)

    def any_match(key: str, extra: list[str] | None = None) -> bool:
        patterns = list(cfg.get(key, [])) + (extra or [])
        return any(_matches(path, patterns) for path in paths)

    return {
        "S1": len(services),
        "S2": any_match("migration_globs"),
        "S3": changes["contract_change"],
        "S4": any_match("hosting_globs"),
        "S5": any_match("protected_globs", protected),
        "S6": any_match("shared_globs"),
        "S7": sum(entry["lines"] for entry in changes["files"]),
    }


def _enterprise_reason(signals: dict, min_services: int) -> str | None:
    named = (
        ("S4", "S4 hosting layer or IAM holds"),
        ("S5", "S5 protected path holds"),
        ("S6", "S6 blast radius holds"),
    )
    for key, text in named:
        if signals[key]:
            return text
    if signals["S1"] >= min_services:
        return f"S1 services touched {signals['S1']} reaches {min_services}"
    if signals["S3"] == "breaking":
        return "S3 contract change is breaking"
    return None


def _not_quick_reason(signals: dict, quick_max: int) -> str | None:
    if signals["S1"] > 1:
        return f"S1 services touched is {signals['S1']}, above 1"
    if signals["S2"]:
        return "S2 DB migration holds"
    if signals["S3"] != "none":
        return f"S3 contract change is {signals['S3']}"
    if signals["S7"] > quick_max:
        return f"S7 planned diff lines {signals['S7']} above {quick_max}"
    return None


def _decide(signals: dict, cfg: dict) -> tuple[str, str]:
    min_services = cfg.get("enterprise_min_services", DEFAULT_ENTERPRISE_MIN_SERVICES)
    quick_max = cfg.get("quick_max_lines", DEFAULT_QUICK_MAX_LINES)
    reason = _enterprise_reason(signals, min_services)
    if reason:
        return "enterprise", f"enterprise: {reason}"
    reason = _not_quick_reason(signals, quick_max)
    if reason:
        return "bmad-method", f"bmad-method: {reason}"
    return (
        "quick-flow",
        f"quick-flow: S1 <= 1, no S2 to S6 signal, S7 <= {quick_max}",
    )


def _parse_label(label: str) -> str:
    name = label[len("scale:") :] if label.startswith("scale:") else ""
    if name not in SCALES:
        raise InputError(f"label must be scale:<{'|'.join(SCALES)}>, got {label!r}")
    return name


def _check_changes(changes: Any) -> None:
    if not isinstance(changes, dict):
        raise InputError("changes must be a JSON object")
    if changes.get("contract_change") not in CONTRACT_CHANGES:
        raise InputError(
            f"contract_change must be one of {', '.join(CONTRACT_CHANGES)}"
        )
    files = changes.get("files")
    if not isinstance(files, list):
        raise InputError("files must be a list")
    for entry in files:
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("path"), str)
            and isinstance(entry.get("lines"), int)
            and not isinstance(entry["lines"], bool)
            and entry["lines"] >= 0
        ):
            raise InputError(
                "each file needs a string path and a non-negative integer lines"
            )


def compute(
    changes: dict,
    cfg: dict,
    label: str | None = None,
    protected: list[str] | None = None,
) -> dict:
    """Return the scale decision; ``cfg`` is the profile ``scale`` map."""
    _check_changes(changes)
    signals = _signals(changes, cfg, list(protected or []))
    scale, reason = _decide(signals, cfg)
    notes: list[str] = []
    ignored = False
    if label is not None:
        wanted = _parse_label(label)
        if SCALES.index(wanted) > SCALES.index(scale):
            reason = (
                f"{wanted}: label {label} raised {scale} ({reason.split(': ', 1)[1]})"
            )
            scale = wanted
        elif wanted != scale:
            ignored = True
            notes.append(f"label {label} would lower {scale} and was ignored")
    return {
        "signals": signals,
        "scale": scale,
        "reason": reason,
        "label": label,
        "label_ignored": ignored,
        "degrade_notes": notes,
    }


def _protected_entries(path: Path, explicit: bool = False) -> list[str]:
    """The ``files`` entries of ``protected-config.toml``.

    The default path may be absent (no entries). A path named with ``--protected``
    must exist, be readable and hold a ``files`` array of basic or literal quoted
    strings: anything else would read as an empty list and drop S5.
    """
    if not path.is_file():
        if explicit:
            raise InputError(f"cannot read protected config {path}: no such file")
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        reason = getattr(exc, "strerror", None) or str(exc)
        raise InputError(f"cannot read protected config {path}: {reason}") from exc
    match = re.search(r"^files\s*=\s*\[(.*?)\]", text, re.S | re.M)
    if match is None:
        if explicit:
            raise InputError(f"protected config {path} has no files array")
        return []
    return [a or b for a, b in re.findall(r'"([^"]+)"|\'([^\']+)\'', match.group(1))]


def _read_json(path: Path, what: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "strerror", None) or str(exc)
        raise InputError(f"cannot read {what} {path}: {reason}") from exc


def _contains_text(node: Any, text: str) -> bool:
    if isinstance(node, str):
        return node == text
    if isinstance(node, dict):
        return any(_contains_text(v, text) for v in node.values())
    if isinstance(node, list):
        return any(_contains_text(v, text) for v in node)
    return False


def _required_files(scale: str, has_migration: bool) -> list[str]:
    files = list(QUICK_FILES)
    if has_migration:
        files.append("migration-plan.md")
    if scale != "quick-flow":
        files.extend(BMAD_FILES)
    if scale == "enterprise":
        files.extend(ENTERPRISE_FILES)
    return files


def _migration_required(directory: Path, missing: list[str]) -> bool:
    decision = directory / "scale-decision.json"
    if not decision.is_file():
        return False
    try:
        data = json.loads(decision.read_text(encoding="utf-8"))
        flag = data["signals"]["S2"]
        if not isinstance(flag, bool):
            raise TypeError("signals.S2 must be a boolean")
        return flag
    except (OSError, ValueError, KeyError, TypeError):
        missing.append("scale-decision.json: not a scale decision with signals.S2")
        return False


def _heading_findings(prd: Path) -> list[str]:
    text = prd.read_text(encoding="utf-8")
    return [
        f"prd.md heading: {heading}"
        for heading in PRD_HEADINGS
        if not re.search(rf"^#{{1,6}}\s+{re.escape(heading)}\b", text, re.MULTILINE)
    ]


def _enterprise_findings(base: Path, ledger: str | Path | None) -> list[str]:
    missing: list[str] = []
    readiness = base / "implementation-readiness.md"
    if readiness.is_file() and not VERDICT_LINE.search(
        readiness.read_text(encoding="utf-8")
    ):
        missing.append("implementation-readiness.md line: Verdict:")
    if ledger is not None and not _contains_text(
        _read_json(Path(ledger), "ledger"), SAFETY_REVIEWER
    ):
        missing.append(f"ledger entry: {SAFETY_REVIEWER} pass")
    return missing


def bundle_check(
    scale: str, directory: str | Path, ledger: str | Path | None = None
) -> list[str]:
    """Return what a planning bundle is missing for its scale; empty when complete."""
    base = Path(directory)
    missing: list[str] = []
    has_migration = _migration_required(base, missing)
    missing.extend(
        name
        for name in _required_files(scale, has_migration)
        if not (base / name).is_file()
    )
    if (base / "prd.md").is_file():
        missing.extend(_heading_findings(base / "prd.md"))
    if scale == "enterprise":
        missing.extend(_enterprise_findings(base, ledger))
    return missing


def _run_select(args: argparse.Namespace) -> int:
    changes = _read_json(Path(args.changes), "changes")
    try:
        profile = validate_profile.load_profile(args.profile, args.repo)
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}")
        return 1
    protected = _protected_entries(
        Path(args.protected or Path(args.repo) / PROTECTED_PATH),
        explicit=bool(args.protected),
    )
    result = compute(changes, profile["scale"], args.label, protected)
    print(json.dumps(result, indent=2, sort_keys=False))
    return 0


LEDGER_NOTE = (
    f"degrade_notes: enterprise: {SAFETY_REVIEWER} pass not checked, no --ledger"
)


def _run_bundle(args: argparse.Namespace) -> int:
    missing = bundle_check(args.scale, args.dir, args.ledger)
    for item in missing:
        print(f"MISSING: {item}")
    if missing:
        return 1
    if args.scale == "enterprise" and args.ledger is None:
        print(LEDGER_NOTE)
    print("COMPLETE")
    return 0


def _selected_ids(selection: Any) -> list[str]:
    items = selection.get("components") if isinstance(selection, dict) else None
    if not isinstance(items, list) or not all(
        isinstance(item, dict) and isinstance(item.get("id"), str) for item in items
    ):
        raise InputError("selection must hold components, each with an id")
    return sorted({item["id"] for item in items})


def _node_count(sizes: dict[str, Any]) -> int | None:
    """The main node count of the sizes, or None when no sizing input names one."""
    if "main_nodes" in sizes:
        main = sizes["main_nodes"]
        if isinstance(main, bool) or not isinstance(main, int):
            raise InputError("sizes: main_nodes must be an integer")
        if main < 0:
            raise InputError("sizes: main_nodes must not be negative")
        return main
    if "nodes" in sizes:
        nodes = sizes["nodes"]
        if not isinstance(nodes, list):
            raise InputError("sizes: nodes must be a list")
        return len(nodes)
    return None


def _cost_row(profile: Any, sizes: dict[str, Any]) -> dict[str, Any]:
    """The cost check row: the priced run with a profile, the node count without."""
    count = _node_count(sizes)
    if profile is None:
        if count is None:
            return {
                "kind": "cost",
                "name": "node-count",
                "outcome": "not run",
                "reason": "no sizing input",
                "findings": [],
            }
        over = count > cost_check.MAX_MAIN_NODES
        findings = [cost_check.THREE_NODE_FINDING.format(n=count)] if over else []
        return {"kind": "cost", "name": "node-count", "findings": findings}
    priced = dict(sizes)
    if count is not None:
        priced["main_nodes"] = count
    try:
        result = cost_check.money(profile, priced)
    except cost_check.InputError as error:
        raise InputError(f"cost check: {error}") from error
    return {
        "kind": "cost",
        "name": "money",
        "total_usd_incl_vat": result["total_usd_incl_vat"],
        "cap_usd_incl_vat": result["cap_usd_incl_vat"],
        "findings": result["findings"],
    }


def _names_of(row: dict[str, Any], cid: str, key: str) -> list[str]:
    names = row.get(key)
    if not component_catalog._is_list_of_str(names):
        raise InputError(f"catalog: {cid} {key} must be a list of strings")
    return names


def _needed_checks(
    ids: list[str], rows: list[dict[str, Any]]
) -> dict[tuple[str, str], list[str]]:
    """Map each (kind, name) proof or drill to the selected components that need it."""
    by_id = {row["id"]: row for row in rows}
    unknown = [cid for cid in ids if cid not in by_id]
    if unknown:
        raise InputError(f"unknown component id: {', '.join(unknown)}")
    needed: dict[tuple[str, str], list[str]] = {}
    for cid in ids:
        for kind, key in (("proof", "proof"), ("drill", "drills")):
            for name in _names_of(by_id[cid], cid, key):
                needed.setdefault((kind, name), []).append(cid)
    return needed


def platform_list(
    selection: Any,
    rows: list[dict[str, Any]],
    profile: Any = None,
    sizes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One list of the proofs, drills and cost check of a catalog selection."""
    ids = _selected_ids(selection)
    needed = _needed_checks(ids, rows)
    checks: list[dict[str, Any]] = [
        {"kind": kind, "name": name, "components": owners}
        for (kind, name), owners in sorted(needed.items())
    ]
    cost = _cost_row(profile, sizes or {})
    checks.append(cost)
    return {
        "command": "platform",
        "components": ids,
        "checks": checks,
        "findings": list(cost["findings"]),
        "ok": not cost["findings"],
    }


def _read_yaml(path: str, what: str) -> Any:
    try:
        return miniyaml.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, miniyaml.YamlError) as exc:
        raise InputError(f"cannot read {what} {path}: {exc}") from exc


def _sizes_mapping(args: argparse.Namespace) -> dict[str, Any]:
    if args.sizes is None:
        return {}
    sizes = _read_yaml(args.sizes, "sizes")
    if not isinstance(sizes, dict):
        raise InputError("sizes must be a mapping")
    return sizes


def _run_platform(args: argparse.Namespace) -> int:
    selection = _read_json(Path(args.selection), "selection")
    try:
        rows = component_catalog._components(args.catalog)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise InputError(f"cannot read catalog {args.catalog}: {exc}") from exc
    profile = _read_yaml(args.profile, "profile") if args.profile else None
    if args.profile and not isinstance(profile, dict):
        raise InputError("profile must be a mapping")
    result = platform_list(selection, rows, profile, _sizes_mapping(args))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


def _platform_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scale_select.py platform")
    parser.add_argument("--selection", required=True, help="component_catalog select")
    parser.add_argument("--catalog", default=str(component_catalog.CATALOG))
    parser.add_argument("--profile", help="profile with the cost block")
    parser.add_argument("--sizes", help="sizes file (main_nodes or nodes)")
    return parser


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Delivery-scale selection.")
    parser.add_argument("--changes", required=True, help="planned change list (JSON)")
    parser.add_argument(
        "--profile", help="profile file (default .claude/devops-sdlc.yml)"
    )
    parser.add_argument("--repo", default=".", help="repository root")
    parser.add_argument("--label", help="issue label scale:<name>")
    parser.add_argument(
        "--protected",
        help="protected-config.toml (default <repo>/protected-config.toml)",
    )
    return parser


def _bundle_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scale_select.py bundle-check")
    parser.add_argument("--scale", required=True, choices=SCALES)
    parser.add_argument("--dir", required=True, help="planning bundle directory")
    parser.add_argument(
        "--ledger", help="ledger file for the rollout-safety-reviewer pass"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if args[:1] == ["bundle-check"]:
            return _run_bundle(_bundle_parser().parse_args(args[1:]))
        if args[:1] == ["platform"]:
            return _run_platform(_platform_parser().parse_args(args[1:]))
        return _run_select(_parser().parse_args(args))
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
