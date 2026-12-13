#!/usr/bin/env python3
"""Cost cap and capacity check at the worst case (FR-46, NFR-30, ADR-55).

``cost_check.py money --profile FILE [--sizes FILE]`` prices the planned servers
from the profile ``cost`` block: ``cap_usd_incl_vat``, ``vat_percent``,
``scenario`` and ``price_table`` (``server_price_eur``, ``second_region_fee_eur``,
``usd_per_eur``). A price table value may be one number or a list of numbers;
the check takes the highest one, so it never prices at a displayed price; the
profile validator accepts the same list form. The plan comes from the ``--sizes``
file (the profile schema has no ``sizes`` key, so a profile never carries one), or
is the current plan: ``main_nodes: 3`` and ``rehearsal_nodes: 1``, plus an optional
``extras_eur`` list of added monthly EUR amounts before VAT. The total is::

    (main * price + rehearsal * (price + fee) + extras) * rate * (1 + vat / 100)

rounded half up to the cent. It is printed as one JSON object with the findings.

``cost_check.py capacity --profile FILE --sizes FILE`` (``--sizes`` is required)
reads ``sizes.nodes``,
a list of ``{name, memory_gb, cpu, memory_requests_gb, cpu_requests, disk_gb,
disk_used_gb}``. With the largest node down, memory requests above 60 percent
and CPU requests above 70 percent of the remaining capacity fail; a node whose
disk use is above 70 percent fails. Exactly at a limit passes.

The script reads only the files named by its arguments, writes only to standard
output and starts no process.

Exit codes: 0 within the limits, 1 a finding, 2 a usage error or a missing or
unreadable figure.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["capacity", "main", "money"]

MAX_MAIN_NODES = 3
MEMORY_LIMIT_PERCENT = Decimal(60)
CPU_LIMIT_PERCENT = Decimal(70)
DISK_LIMIT_PERCENT = Decimal(70)
HUNDRED = Decimal(100)
CENT = Decimal("0.01")
DEFAULT_SIZES = {"main_nodes": MAX_MAIN_NODES, "rehearsal_nodes": 1}
NODE_FIELDS = (
    "memory_gb",
    "cpu",
    "memory_requests_gb",
    "cpu_requests",
    "disk_gb",
    "disk_used_gb",
)
THREE_NODE_FINDING = "sizes.main_nodes: {n} main nodes, the limit is three (FR-46)"


class InputError(ValueError):
    """A missing or unreadable figure (exit 2)."""


def _read(path: str) -> Any:
    try:
        return miniyaml.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, miniyaml.YamlError) as exc:
        raise InputError(f"{path}: cannot read ({exc})") from exc


def _mapping(node: Any, key: str) -> dict[str, Any]:
    if not isinstance(node, dict):
        raise InputError(f"{key}: missing or not a mapping")
    return node


def _number(value: Any, key: str, *, positive: bool = True) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{key}: missing or not a number")
    number = Decimal(str(value))
    if not number.is_finite():
        raise InputError(f"{key}: must be a finite number")
    if number < 0 or (positive and number == 0):
        raise InputError(f"{key}: must be {'positive' if positive else 'not negative'}")
    return number


def _worst(value: Any, key: str, *, positive: bool = True) -> Decimal:
    """The highest number of a table value that is one number or a list."""
    if isinstance(value, list) and value:
        return max(_number(item, key, positive=positive) for item in value)
    return _number(value, key, positive=positive)


def _count(value: Any, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise InputError(f"{key}: missing or not a whole number")
    return value


def _sizes(path: str | None) -> dict[str, Any]:
    if path is not None:
        return _mapping(_read(path), "sizes")
    return dict(DEFAULT_SIZES)


def _extras(sizes: dict[str, Any]) -> Decimal:
    items = sizes.get("extras_eur", [])
    if not isinstance(items, list):
        raise InputError("sizes.extras_eur: not a list")
    return sum(
        (_number(i, "sizes.extras_eur", positive=False) for i in items), Decimal(0)
    )


def _cost_figures(cost: dict[str, Any]) -> dict[str, Decimal]:
    table = _mapping(cost.get("price_table"), "cost.price_table")
    return {
        "cap": _number(cost.get("cap_usd_incl_vat"), "cost.cap_usd_incl_vat"),
        "vat": _number(cost.get("vat_percent"), "cost.vat_percent"),
        "price": _worst(
            table.get("server_price_eur"), "cost.price_table.server_price_eur"
        ),
        "fee": _worst(
            table.get("second_region_fee_eur"),
            "cost.price_table.second_region_fee_eur",
            positive=False,
        ),
        "rate": _worst(table.get("usd_per_eur"), "cost.price_table.usd_per_eur"),
    }


def _money_findings(
    cost: dict[str, Any], fig: dict[str, Decimal], main: int, total: Decimal
) -> list[str]:
    findings = []
    if cost.get("scenario") != "worst":
        findings.append("cost.scenario: must be worst, a displayed price is refused")
    if fig["cap"] > validate_profile.COST_CAP_USD:
        findings.append(
            "cost.cap_usd_incl_vat: looser than the cap "
            f"({validate_profile.COST_CAP_USD})"
        )
    if fig["vat"] < validate_profile.MIN_VAT_PERCENT:
        findings.append(
            f"cost.vat_percent: below {validate_profile.MIN_VAT_PERCENT}, "
            "lower loosens the cap"
        )
    if main > MAX_MAIN_NODES:
        findings.append(f"{THREE_NODE_FINDING.format(n=main)}, the cost is {total} USD")
    if total > fig["cap"]:
        findings.append(
            f"cost: {total} USD including VAT is above the cap of {fig['cap']} USD"
        )
    return findings


def money(profile: dict[str, Any], sizes: dict[str, Any]) -> dict[str, Any]:
    """Price the plan at the worst case; raise ``InputError`` on a missing value."""
    cost = _mapping(profile.get("cost"), "cost")
    if "scenario" not in cost:
        raise InputError("cost.scenario: missing")
    fig = _cost_figures(cost)
    main = _count(sizes.get("main_nodes", MAX_MAIN_NODES), "sizes.main_nodes")
    rehearsal = _count(sizes.get("rehearsal_nodes", 1), "sizes.rehearsal_nodes")
    eur = main * fig["price"] + rehearsal * (fig["price"] + fig["fee"]) + _extras(sizes)
    total = (eur * fig["rate"] * (1 + fig["vat"] / HUNDRED)).quantize(
        CENT, ROUND_HALF_UP
    )
    findings = _money_findings(cost, fig, main, total)
    return {
        "command": "money",
        "scenario": cost["scenario"],
        "total_usd_incl_vat": str(total),
        "cap_usd_incl_vat": str(fig["cap"]),
        "findings": findings,
        "ok": not findings,
    }


def _node_figures(node: Any, index: int) -> dict[str, Any]:
    key = f"sizes.nodes[{index}]"
    fields = _mapping(node, key)
    figures: dict[str, Any] = {"name": str(fields.get("name", f"node-{index}"))}
    for field in NODE_FIELDS:
        figures[field] = _number(
            fields.get(field),
            f"{key}.{field}",
            positive=field in {"memory_gb", "cpu", "disk_gb"},
        )
    return figures


def _percent(requests: Decimal, available: Decimal) -> Decimal:
    return (requests * HUNDRED / available).quantize(CENT, ROUND_CEILING)


def _over(used: Decimal, total: Decimal, limit: Decimal) -> bool:
    return used * HUNDRED > limit * total


def _capacity_findings(nodes: list[dict[str, Any]]) -> tuple[list[str], dict[str, str]]:
    findings = []
    figures = {}
    for label, request, size, limit in (
        ("memory", "memory_requests_gb", "memory_gb", MEMORY_LIMIT_PERCENT),
        ("cpu", "cpu_requests", "cpu", CPU_LIMIT_PERCENT),
    ):
        used = sum((n[request] for n in nodes), Decimal(0))
        left = sum((n[size] for n in nodes), Decimal(0)) - max(n[size] for n in nodes)
        figures[label] = f"{_percent(used, left)}"
        if _over(used, left, limit):
            findings.append(
                f"{label} requests: {figures[label]} percent of the capacity "
                f"with one node down, the limit is {limit} percent"
            )
    for node in nodes:
        percent = _percent(node["disk_used_gb"], node["disk_gb"])
        figures[f"disk:{node['name']}"] = f"{percent}"
        if _over(node["disk_used_gb"], node["disk_gb"], DISK_LIMIT_PERCENT):
            findings.append(
                f"disk {node['name']}: {percent} percent used, "
                f"the limit is {DISK_LIMIT_PERCENT} percent"
            )
    return findings, figures


def capacity(sizes: dict[str, Any]) -> dict[str, Any]:
    """Apply the one-node-down rule of FR-46 to the node figures."""
    raw = sizes.get("nodes")
    if not isinstance(raw, list) or len(raw) < 2:
        raise InputError("sizes.nodes: at least two nodes are needed for one node down")
    nodes = [_node_figures(node, i) for i, node in enumerate(raw)]
    findings, figures = _capacity_findings(nodes)
    if len(nodes) > MAX_MAIN_NODES:
        findings.append(THREE_NODE_FINDING.format(n=len(nodes)))
    return {
        "command": "capacity",
        "nodes": len(nodes),
        "percent": figures,
        "findings": findings,
        "ok": not findings,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cost_check.py", description="Cost cap and capacity check"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("money", "capacity"):
        one = sub.add_parser(name)
        one.add_argument("--profile", required=True)
        one.add_argument("--sizes", required=name == "capacity")
    return parser


def _run(args: argparse.Namespace) -> dict[str, Any]:
    profile = _mapping(_read(args.profile), "profile")
    sizes = _sizes(args.sizes)
    return money(profile, sizes) if args.command == "money" else capacity(sizes)


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    try:
        result = _run(args)
    except InputError as exc:
        print(f"cost_check.py: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
