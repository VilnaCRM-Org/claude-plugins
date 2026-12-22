#!/usr/bin/env python3
"""Check that record.json is current and passing. Makes no model call.

Fails when a component changed since the base has a stale entry, when a
blocking case is not passing, when a changed component has no entry in a layer
that coverage reports complete, when the trigger rate fell below the baseline,
or when a result uses another model or CLI than the baseline. Everything else
is a warning. The record is self-reported: this proves it is current, not that
it is honest.
"""

from __future__ import annotations

import argparse
import dataclasses
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import _coverage_rules as rules  # noqa: E402
import _record  # noqa: E402
import select_cases  # noqa: E402
from _cases import Case, EvalError, Plugin, load_plugins  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASELINES = pathlib.Path("tools/plugin-evals/baselines")
_VERSIONS = ("worker_model", "judge_model", "cli_version")


@dataclasses.dataclass
class Report:
    failures: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)
    full_pass_needed: bool = False


def outdated_triggers(plugin: Plugin, record: dict) -> list[str]:
    """Trigger entries measured under other skill descriptions than today's."""
    names = {c.name for c in plugin.cases() if c.group == "trigger"}
    current = _record.descriptions_hash(plugin)
    return sorted(
        name
        for name, entry in record["cases"].items()
        if name in names and _record.latest(entry).get("descriptions_hash") != current
    )


def unmeasured_triggers(plugin: Plugin, record: dict) -> list[str]:
    """Trigger cases without any result."""
    names = {c.name for c in plugin.cases() if c.group == "trigger"}
    return sorted(names - set(record["cases"]))


def trigger_rate(record: dict, cases: list[Case]) -> float | None:
    """Share of clean runs that passed, over trigger cases other than quiet."""
    names = {c.name for c in cases if c.group == "trigger"}
    attempts = []
    for name, entry in record["cases"].items():
        if name in names:
            attempts += _record.clean(_record.latest(entry)["attempts"])
    if not attempts:
        return None
    return sum(bool(a.get("passed")) for a in attempts) / len(attempts)


def _check_case(
    plugin: Plugin, case: Case, entry: dict, changed: bool, report: Report
) -> None:
    label = f"{plugin.name}: {case.name}"
    result = _record.latest(entry)
    stale = result["hashes"] != _record.hashes(plugin, case)
    if stale and changed:
        report.failures.append(f"{label}: stale result, run the case again")
    elif stale:
        report.warnings.append(f"{label}: stale result")
    case_kind = _record.kind(case, entry)
    verdict, _ = _record.evaluate(result["attempts"], case_kind)
    if verdict != _record.PASS and _record.is_blocking(case_kind):
        report.failures.append(f"{label}: blocking {case_kind} case is {verdict}")
    elif verdict == _record.INCONCLUSIVE:
        report.failures.append(f"{label}: recorded without a conclusive result")


def _check_missing(
    plugin: Plugin, case: Case, complete: set[str], changed: bool, report: Report
) -> None:
    if not changed:
        return
    text = f"{plugin.name}: {case.name}: changed, but has no result"
    target = report.failures if case.group in complete else report.warnings
    target.append(text)


def _check_trigger_rate(
    plugin: Plugin, record: dict, baseline: dict, report: Report
) -> None:
    if outdated_triggers(plugin, record) or unmeasured_triggers(plugin, record):
        return
    cases = plugin.cases()
    now, before = trigger_rate(record, cases), trigger_rate(baseline, cases)
    if now is not None and before is not None and now < before - 1e-9:
        report.failures.append(
            f"{plugin.name}: trigger rate {now:.0%} is below the baseline {before:.0%}"
        )


def _check_baseline(
    plugin: Plugin, record: dict, baseline: dict, report: Report
) -> None:
    _check_trigger_rate(plugin, record, baseline, report)
    for name, entry in record["cases"].items():
        accepted = baseline["cases"].get(name)
        if not accepted:
            continue
        new, old = _record.latest(entry), _record.latest(accepted)
        if any(new.get(k) != old.get(k) for k in _VERSIONS):
            report.failures.append(
                f"{plugin.name}: {name}: model or CLI differs from the baseline; "
                "accept a new baseline in its own pull request"
            )


def check_plugin(
    root: pathlib.Path, plugin: Plugin, commit: str, files: list[str], report: Report
) -> None:
    cases = plugin.cases()
    record = _record.load(plugin.record_path) or _record.empty_record()
    changed = select_cases.plugin_changes(root, plugin, files)
    described = select_cases.changed_descriptions(root, plugin, commit)
    gaps = rules.missing(plugin)
    complete = {group for group, missing in gaps.items() if not missing}
    for case in cases:
        affected = select_cases.is_affected(plugin, case, changed, described)
        entry = record["cases"].get(case.name)
        if entry:
            _check_case(plugin, case, entry, affected, report)
        else:
            _check_missing(plugin, case, complete, affected, report)
    _check_extras(root, plugin, record, cases, report)


def _check_extras(
    root: pathlib.Path,
    plugin: Plugin,
    record: dict,
    cases: list[Case],
    report: Report,
) -> None:
    for name in sorted(set(record["cases"]) - {c.name for c in cases}):
        report.warnings.append(f"{plugin.name}: {name}: recorded, but no such case")
    baseline = _record.load(root / BASELINES / f"{plugin.name}.json")
    _check_full_pass(plugin, record, baseline is not None, report)
    if baseline:
        _check_baseline(plugin, record, baseline, report)


def _check_full_pass(plugin: Plugin, record: dict, gated: bool, report: Report) -> None:
    """Say when the trigger-rate gate cannot be computed; that is not a pass."""
    outdated = len(outdated_triggers(plugin, record))
    unmeasured = len(unmeasured_triggers(plugin, record)) if gated else 0
    if outdated or unmeasured:
        report.full_pass_needed = True
        report.warnings.append(
            f"{plugin.name}: trigger-rate gate: full pass needed ({outdated} trigger "
            f"result(s) under older descriptions, {unmeasured} not measured)"
        )


def check(root: pathlib.Path, base: str) -> Report:
    report = Report()
    plugins = [p for p in load_plugins(root) if p.cases()]
    if not plugins:
        return report
    commit = select_cases.merge_base(root, base)
    files = select_cases.changed_files(root, commit)
    for plugin in plugins:
        check_plugin(root, plugin, commit, files, report)
    return report


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    parser.add_argument("--base", default=select_cases.BASE)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    try:
        report = check(args.root.resolve(), args.base)
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for warning in report.warnings:
        print(f"WARNING: {warning}")
    for failure in report.failures:
        print(f"ERROR: {failure}", file=sys.stderr)
    if not report.failures:
        note = " (trigger-rate gate: full pass needed)"
        print(f"eval record: OK{note if report.full_pass_needed else ''}")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
