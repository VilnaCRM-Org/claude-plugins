#!/usr/bin/env python3
"""Summarize record.json: pass@3, pass^3, trigger rates, lift and cost.

With --accept-baseline, copy the record as it is on main to
tools/plugin-evals/baselines/<plugin>.json. Do that in its own pull request.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import _record  # noqa: E402
import check_record  # noqa: E402
import select_cases  # noqa: E402
from _cases import EvalError, Plugin, load_plugins  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def case_row(name: str, group: str, entry: dict) -> dict:
    result = _record.latest(entry)
    clean = _record.clean(result["attempts"])
    first = [bool(a.get("passed")) for a in clean[: _record.RUNS]]
    score = _mean([float(a.get("score", 0.0)) for a in clean])
    without = result.get("without_score")
    lift = None if without is None or score is None else score - without
    return {
        "case": name,
        "group": group,
        "status": entry.get("status", "capability"),
        "passes": sum(bool(a.get("passed")) for a in clean),
        "runs": len(clean),
        "pass_at_3": any(first),
        "pass_all_3": len(first) == _record.RUNS and all(first),
        "score": score,
        "lift": lift,
        "cost_usd": result.get("cost_usd") or 0.0,
        "errors": len(result["attempts"]) - len(clean),
    }


def false_trigger_rate(rows: list[dict]) -> float | None:
    quiet = [r for r in rows if r["group"] == "quiet"]
    runs = sum(r["runs"] for r in quiet)
    return (runs - sum(r["passes"] for r in quiet)) / runs if runs else None


def _current_rate(record: dict, cases: list, pending: list[str]) -> float | None:
    """No rate until every trigger case is measured under today's descriptions."""
    return None if pending else check_record.trigger_rate(record, cases)


def _mean_lift(rows: list[dict]) -> float | None:
    return _mean([r["lift"] for r in rows if r["lift"] is not None])


def summarize(plugin: Plugin, record: dict) -> dict:
    cases = plugin.cases()
    groups = {c.name: c.group for c in cases}
    rows = [
        case_row(name, groups[name], entry)
        for name, entry in sorted(record["cases"].items())
        if name in groups
    ]
    outdated = check_record.outdated_triggers(plugin, record)
    pending = outdated + check_record.unmeasured_triggers(plugin, record)
    return {
        "plugin": plugin.name,
        "cases": len(rows),
        "not_measured": sorted(set(groups) - {r["case"] for r in rows}),
        "pass_at_3": _mean([float(r["pass_at_3"]) for r in rows]),
        "pass_all_3": _mean([float(r["pass_all_3"]) for r in rows]),
        "trigger_rate": _current_rate(record, cases, pending),
        "full_pass_needed": bool(pending),
        "outdated_triggers": outdated,
        "false_trigger_rate": false_trigger_rate(rows),
        "mean_lift": _mean_lift(rows),
        "cost_usd": round(sum(r["cost_usd"] for r in rows), 4),
        "rows": rows,
    }


def _percent(value: float | None, signed: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value:+.0%}" if signed else f"{value:.0%}"


def render(summary: dict) -> str:
    gate = " Trigger-rate gate: full pass needed."
    lines = [
        f"## {summary['plugin']}",
        "",
        f"Cases measured: {summary['cases']}, "
        f"not measured: {len(summary['not_measured'])}. "
        f"pass@3 {_percent(summary['pass_at_3'])}, "
        f"pass^3 {_percent(summary['pass_all_3'])}, "
        f"trigger rate {_percent(summary['trigger_rate'])}, "
        f"false triggers {_percent(summary['false_trigger_rate'])}, "
        f"mean lift {_percent(summary['mean_lift'], True)}, "
        f"cost ${summary['cost_usd']:.2f}. "
        f"Trigger results under older descriptions: "
        f"{len(summary['outdated_triggers'])}."
        f"{gate if summary['full_pass_needed'] else ''}",
        "",
        "| Case | Layer | Passed | pass^3 | Lift | Cost | Errors |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {r['case']} | {r['group']} | {r['passes']}/{r['runs']} "
        f"| {'yes' if r['pass_all_3'] else 'no'} | {_percent(r['lift'], True)} "
        f"| ${r['cost_usd']:.2f} | {r['errors']} |"
        for r in summary["rows"]
    ]
    return "\n".join(lines) + "\n"


def _record_on(root: pathlib.Path, plugin: Plugin, ref: str) -> str:
    relative = plugin.record_path.relative_to(root).as_posix()
    return select_cases.git(root, "show", f"{ref}:{relative}")


def accept_baseline(root: pathlib.Path, plugin: Plugin, ref: str) -> pathlib.Path:
    """Copy the record on ``ref`` once every entry in it is conclusive."""
    try:
        record = json.loads(_record_on(root, plugin, ref))
    except ValueError as exc:
        raise EvalError(f"{plugin.name}: the record on {ref} is not JSON") from exc
    target = root / check_record.BASELINES / f"{plugin.name}.json"
    _record.write_json(target, record)
    accepted = _record.load(target) or _record.empty_record()
    entries = accepted["cases"]
    open_cases = sorted(
        name
        for name, entry in entries.items()
        if len(_record.clean(_record.latest(entry)["attempts"])) < _record.RUNS
    )
    if open_cases:
        target.unlink()
        raise EvalError(f"{plugin.name}: not conclusive: {', '.join(open_cases)}")
    return target


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    parser.add_argument("--plugin", action="append")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--accept-baseline", action="store_true")
    parser.add_argument("--ref", default=select_cases.BASE)
    args = parser.parse_args(argv)
    if args.accept_baseline and not args.plugin:
        parser.error("--accept-baseline needs --plugin")
    return args


def _summaries(root: pathlib.Path, names: list[str] | None) -> list[dict]:
    found = []
    for plugin in load_plugins(root, names):
        record = _record.load(plugin.record_path)
        if record:
            found.append(summarize(plugin, record))
    return found


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    root = args.root.resolve()
    try:
        if args.accept_baseline:
            for plugin in load_plugins(root, args.plugin):
                print(f"baseline written: {accept_baseline(root, plugin, args.ref)}")
            return 0
        summaries = _summaries(root, args.plugin)
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(summaries, indent=2))
    else:
        print("\n".join(render(s) for s in summaries) or "no records yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
