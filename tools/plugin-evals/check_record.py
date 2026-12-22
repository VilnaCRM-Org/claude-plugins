#!/usr/bin/env python3
"""Check that the recorded results are current and passing. Makes no model call.

Fails when a component changed since the base has a stale entry, when a
blocking case is not passing, when a changed component has no entry in a layer
that coverage reports complete, when a record or a promoted case of the base
was dropped, when the trigger rate fell below the baseline, or when a result
uses another model than the baseline. Everything else is a warning. A record is
self-reported: this proves it is current, not that it is honest.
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
RUN_SUITE = "python3 tools/plugin-evals/run_suite.py"
_MODELS = ("worker_model", "judge_model")


@dataclasses.dataclass
class Report:
    failures: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)
    full_pass_needed: bool = False
    # Plugins with a result to produce; True when it needs --core.
    to_run: dict[str, bool] = dataclasses.field(default_factory=dict)

    def rerun(self, plugin: Plugin, case: Case) -> None:
        before = self.to_run.get(plugin.name, False)
        self.to_run[plugin.name] = before or case.whole_plugin


def outdated(plugin: Plugin, record: dict, group: str = "trigger") -> list[str]:
    """Entries of a group measured under other skill descriptions than today's."""
    names = {c.name for c in plugin.cases() if c.group == group}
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
            attempts += _record.judged(_record.latest(entry)["attempts"])
    if not attempts:
        return None
    return sum(bool(a.get("passed")) for a in attempts) / len(attempts)


def _check_case(
    plugin: Plugin, case: Case, entry: dict, changed: bool, report: Report
) -> None:
    label = f"{plugin.name}: {case.name}"
    result = _record.latest(entry)
    if _record.is_stale(plugin, case, entry):
        # An end-to-end case covers everything and is run before a release.
        if changed and not (case.whole_plugin and case.layer == "e2e"):
            report.failures.append(f"{label}: stale result")
            report.rerun(plugin, case)
        else:
            report.warnings.append(f"{label}: stale result")
    case_kind = _record.kind(case, entry)
    verdict, _ = _record.evaluate(result["attempts"], case_kind)
    if result.get("ablation") == "with-without" and result.get("without_score") is None:
        verdict = _record.INCONCLUSIVE
    if verdict != _record.PASS and _record.is_blocking(case_kind):
        report.failures.append(
            f"{label}: blocking {case_kind} case is {verdict}; fix the plugin, then "
            f"{RUN_SUITE} --plugin {plugin.name} --case {case.name}"
        )
    elif verdict == _record.INCONCLUSIVE:
        report.failures.append(f"{label}: recorded without a conclusive result")


def _check_missing(
    plugin: Plugin, case: Case, complete: set[str], changed: bool, report: Report
) -> None:
    if not changed or (case.whole_plugin and case.layer == "e2e"):
        return
    text = f"{plugin.name}: {case.name}: changed, but has no result"
    if case.group in complete:
        report.failures.append(text)
        report.rerun(plugin, case)
    else:
        report.warnings.append(text)


def _check_trigger_rate(
    plugin: Plugin, record: dict, baseline: dict, report: Report
) -> None:
    if outdated(plugin, record) or unmeasured_triggers(plugin, record):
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
        label = f"{plugin.name}: {name}"
        if any(new.get(k) != old.get(k) for k in _MODELS):
            report.failures.append(
                f"{label}: model differs from the baseline; accept a new baseline "
                "in its own pull request: python3 tools/plugin-evals/aggregate.py "
                f"--accept-baseline --plugin {plugin.name} --ref HEAD"
            )
        elif new.get("cli_version") != old.get("cli_version"):
            report.warnings.append(f"{label}: CLI version differs from the baseline")


def _check_full_pass(plugin: Plugin, record: dict, gated: bool, report: Report) -> None:
    """Say when the trigger-rate gate cannot be computed; that is not a pass."""
    old = len(outdated(plugin, record))
    unmeasured = len(unmeasured_triggers(plugin, record)) if gated else 0
    if old or unmeasured:
        report.full_pass_needed = True
        report.warnings.append(
            f"{plugin.name}: trigger-rate gate: full pass needed ({old} trigger "
            f"result(s) under older descriptions, {unmeasured} not measured)"
        )


def record_at(root: pathlib.Path, plugin: Plugin, commit: str) -> dict | None:
    relative = plugin.record_path.relative_to(root).as_posix()
    text = select_cases.text_at(root, commit, relative)
    return None if text is None else _record.parse(text, f"{relative} at {commit}")


def _check_dropped(plugin: Plugin, record: dict, before: dict, report: Report) -> None:
    """A promoted case stays promoted while it exists."""
    existing = {c.name for c in plugin.cases()}
    for name, entry in before["cases"].items():
        if entry.get("status") != "regression" or name not in existing:
            continue
        if record["cases"].get(name, {}).get("status") != "regression":
            report.failures.append(
                f"{plugin.name}: {name}: a promoted case was dropped or demoted"
            )


def check_plugin(
    root: pathlib.Path, plugin: Plugin, commit: str, files: list[str], report: Report
) -> None:
    cases = plugin.cases()
    record = _record.load(plugin.record_path)
    before = record_at(root, plugin, commit)
    if record is None:
        if before:
            report.failures.append(f"{plugin.name}: the record was deleted")
        else:
            report.warnings.append(f"{plugin.name}: not measured yet")
        return
    if before:
        _check_dropped(plugin, record, before, report)
    found = select_cases.changes(root, plugin, commit, files)
    gaps = rules.missing(plugin)
    complete = {group for group, missing in gaps.items() if not missing}
    for case in cases:
        affected = found.affects(plugin, case)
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


def _is_measured(plugin: Plugin, case: Case, record: dict) -> bool:
    entry = record["cases"].get(case.name)
    if not entry or _record.is_stale(plugin, case, entry):
        return False
    result = _record.latest(entry)
    current = result.get("descriptions_hash") == _record.descriptions_hash(plugin)
    return current and len(_record.clean(result["attempts"])) >= _record.RUNS


def check_release(plugin: Plugin, report: Report) -> None:
    """A release needs every trigger and quiet case measured as it is now."""
    cases = [c for c in plugin.cases() if c.layer == "trigger"]
    if not cases:
        report.warnings.append(f"{plugin.name}: release: no trigger cases yet")
        return
    record = _record.load(plugin.record_path) or _record.empty_record()
    open_cases = [c.name for c in cases if not _is_measured(plugin, c, record)]
    if open_cases:
        report.failures.append(
            f"{plugin.name}: release needs a full trigger pass; "
            f"{len(open_cases)} of {len(cases)} case(s) not measured as they are now; "
            f"run {RUN_SUITE} --plugin {plugin.name} --layer trigger"
        )


def _is_checked(root: pathlib.Path, plugin: Plugin, commit: str) -> bool:
    """Cases, or a record now or at the base: deleting evals/ hides neither."""
    if plugin.cases() or plugin.record_path.is_file():
        return True
    relative = plugin.record_path.relative_to(root).as_posix()
    return select_cases.text_at(root, commit, relative) is not None


def _check_all(root: pathlib.Path, base: str, report: Report) -> None:
    plugins = load_plugins(root)
    try:
        commit = select_cases.merge_base(root, base)
    except EvalError:
        # Without the base, only a repository with nothing to check passes.
        if any(p.cases() or p.record_path.is_file() for p in plugins):
            raise
        return
    checked = [p for p in plugins if _is_checked(root, p, commit)]
    if checked:
        files = select_cases.changed_files(root, commit)
        for plugin in checked:
            check_plugin(root, plugin, commit, files, report)


def check(root: pathlib.Path, base: str, release: str | None = None) -> Report:
    report = Report()
    _check_all(root, base, report)
    if release:
        check_release(load_plugins(root, [release])[0], report)
    return report


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    parser.add_argument("--base", default=select_cases.BASE)
    parser.add_argument("--release", metavar="PLUGIN", help="require a full pass")
    return parser.parse_args(argv)


def _next_step(report: Report) -> str | None:
    """The one command that produces the missing results."""
    if not report.to_run:
        return None
    core = sorted(name for name, needs_core in report.to_run.items() if needs_core)
    if core:
        names = " ".join(f"--plugin {n}" for n in sorted(report.to_run))
        return f"{RUN_SUITE} {names} --core"
    return f"{RUN_SUITE} --changed"


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    try:
        report = check(args.root.resolve(), args.base, args.release)
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for warning in report.warnings:
        print(f"WARNING: {warning}")
    for failure in report.failures:
        print(f"ERROR: {failure}", file=sys.stderr)
    step = _next_step(report)
    if step:
        print(f"Run: {step}", file=sys.stderr)
    if not report.failures:
        note = " (trigger-rate gate: full pass needed)"
        print(f"eval record: OK{note if report.full_pass_needed else ''}")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())
