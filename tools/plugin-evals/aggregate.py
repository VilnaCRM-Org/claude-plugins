#!/usr/bin/env python3
"""Summarize the records: pass@3, pass^3, trigger rates, lift and cost.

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


def _score(entry: dict) -> float | None:
    clean = _record.judged(_record.latest(entry)["attempts"])
    return _mean([float(a.get("score", 0.0)) for a in clean])


def case_row(name: str, group: str, entry: dict, accepted: dict | None) -> dict:
    result = _record.latest(entry)
    clean = _record.judged(result["attempts"])
    first = [bool(a.get("passed")) for a in clean[: _record.RUNS]]
    score = _score(entry)
    before = _score(accepted) if accepted else None
    change = None if score is None or before is None else score - before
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
        "change": change,
        "cost_usd": result.get("cost_usd") or 0.0,
        "errors": len(result["attempts"]) - len(_record.clean(result["attempts"])),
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


def summarize(plugin: Plugin, record: dict, baseline: dict | None = None) -> dict:
    cases = plugin.cases()
    groups = {c.name: c.group for c in cases}
    accepted = (baseline or _record.empty_record())["cases"]
    rows = [
        case_row(name, groups[name], entry, accepted.get(name))
        for name, entry in sorted(record["cases"].items())
        if name in groups
    ]
    outdated = check_record.outdated(plugin, record)
    quiet = check_record.outdated(plugin, record, "quiet")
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
        "false_trigger_rate": None if quiet else false_trigger_rate(rows),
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
        "| Case | Layer | Passed | pass^3 | Lift | Baseline | Cost | Errors |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {r['case']} | {r['group']} | {r['passes']}/{r['runs']} "
        f"| {'yes' if r['pass_all_3'] else 'no'} | {_percent(r['lift'], True)} "
        f"| {_percent(r['change'], True)} | ${r['cost_usd']:.2f} | {r['errors']} |"
        for r in summary["rows"]
    ]
    return "\n".join(lines) + "\n"


def _trigger_names(root: pathlib.Path, plugin: Plugin, commit: str) -> set[str]:
    """Trigger cases, other than quiet, as they were at ``commit``."""
    prefix = (plugin.evals / "trigger").relative_to(root).as_posix() + "/"
    listed = select_cases.git(root, "ls-tree", "-r", "--name-only", commit, prefix)
    names = {
        pathlib.PurePosixPath(p).parent.name
        for p in listed.splitlines()
        if p.endswith(("/prompt.md", "/case.yaml"))
    }
    return {n for n in names if not n.startswith("quiet-")}


def _refusals(
    root: pathlib.Path, plugin: Plugin, commit: str, record: dict
) -> list[str]:
    """Why the record at ``commit`` cannot become the baseline."""
    entries = record["cases"]
    found = [
        f"not conclusive: {name}"
        for name, entry in sorted(entries.items())
        if len(_record.clean(_record.latest(entry)["attempts"])) < _record.RUNS
    ]
    current = _record.descriptions_digest(
        select_cases.descriptions_at(root, plugin, commit)
    )
    for name in sorted(_trigger_names(root, plugin, commit)):
        if name not in entries:
            found.append(f"not measured: {name}")
        elif _record.latest(entries[name]).get("descriptions_hash") != current:
            found.append(f"measured under older descriptions: {name}")
    return found


def accept_baseline(root: pathlib.Path, plugin: Plugin, ref: str) -> pathlib.Path:
    """Copy the record on ``ref``. A refusal leaves the old baseline alone."""
    if ref.startswith("-"):
        raise EvalError(f"not a git ref: {ref}")
    commit = ref
    record = check_record.record_at(root, plugin, commit)
    if record is None:
        raise EvalError(f"{plugin.name}: no record on {ref}")
    refused = _refusals(root, plugin, commit, record)
    if refused:
        raise EvalError(f"{plugin.name}: {'; '.join(refused)}")
    target = root / check_record.BASELINES / f"{plugin.name}.json"
    _record.write(target, record)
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
            stored = root / check_record.BASELINES / f"{plugin.name}.json"
            found.append(summarize(plugin, record, _record.load(stored)))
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
