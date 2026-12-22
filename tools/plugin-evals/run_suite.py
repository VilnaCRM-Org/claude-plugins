#!/usr/bin/env python3
"""Run eval cases under your Claude subscription and update record.json.

One case runs per ``claude plugin eval`` process, a few at a time (--jobs).
Progress is saved after each, so a usage limit, the budget or Ctrl-C loses at
most the cases in flight: run the same command again to resume.
record.json changes only when every selected case of a plugin is conclusive.

Exit codes: 0 done, 1 a blocking case failed or the suite could not start,
3 stopped early or a case stayed inconclusive.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import os
import pathlib
import signal
import sys
import threading
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import _coverage_rules as rules  # noqa: E402
import _record  # noqa: E402
import _runner  # noqa: E402
import select_cases  # noqa: E402
from _cases import Case, EvalError, Plugin, load_plugins, read_object  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
BUDGETS = {"changed": 5.0, "core": 10.0, "case": 5.0}
# Measured list-price averages per run (plan: Usage), judge included.
COST_WITH = 0.12
COST_WITHOUT = 0.05
ERROR_RETRIES = 2
JOBS = 3
STOPPED = 3
HALTED = "another case stopped the suite"


class Stop(Exception):
    """The suite cannot go on; what is done has been saved."""


@dataclasses.dataclass
class Budget:
    limit: float
    spent: float = 0.0

    @property
    def left(self) -> float:
        return self.limit - self.spent


@dataclasses.dataclass
class Suite:
    plugin: Plugin
    settings: _runner.Settings
    budget: Budget
    env: dict
    runs: int
    stamp: str
    record: dict | None
    jobs: int = 1
    # Guards the budget and the progress file, which all processes share.
    lock: threading.Lock = dataclasses.field(default_factory=threading.Lock)
    halt: threading.Event = dataclasses.field(default_factory=threading.Event)

    @property
    def results(self) -> pathlib.Path:
        return self.plugin.evals / "results"

    @property
    def progress_path(self) -> pathlib.Path:
        return self.results / "progress.json"


@dataclasses.dataclass
class Outcome:
    case: Case
    verdict: str
    kind: str
    state: dict


def _fingerprint(suite: Suite, case: Case) -> dict:
    return {
        "hashes": _record.hashes(suite.plugin, case),
        "worker_model": suite.settings.model,
        "judge_model": suite.settings.judge_model,
        "cli_version": suite.settings.cli_version,
        "ablation": suite.settings.ablation_for(case),
    }


def _state(suite: Suite, case: Case, progress: dict) -> dict[str, Any]:
    """Saved attempts, unless the case, the component or a model changed."""
    fingerprint = _fingerprint(suite, case)
    state = progress.get(case.name)
    if not state or state.get("fingerprint") != fingerprint:
        state = dict[str, Any](
            fingerprint=fingerprint, attempts=[], without=[], cost_usd=0.0
        )
        progress[case.name] = state
    return state


def _take(suite: Suite, case: Case, state: dict, needed: int) -> _runner.Chunk:
    """Run one process and keep what it reported."""
    with suite.lock:
        left = suite.budget.left
    if suite.halt.is_set():
        raise Stop(HALTED)
    if left <= 0:
        raise Stop(f"the budget of ${suite.budget.limit:.2f} is spent")
    output = suite.results / f"{suite.stamp}-{case.name}-{len(state['attempts'])}"
    chunk = _runner.run_case(
        suite.plugin, case, suite.settings, needed, left, output, suite.env
    )
    with suite.lock:
        suite.budget.spent += chunk.cost_usd
        state["cost_usd"] += chunk.cost_usd
    if chunk.partial:
        raise Stop(f"{case.name}: the run is partial ({chunk.partial})")
    return chunk


def _keep(suite: Suite, state: dict, progress: dict, chunk: _runner.Chunk) -> None:
    with suite.lock:
        state["attempts"] += chunk.attempts
        state["without"] += chunk.without_scores
        _record.write_json(suite.progress_path, progress)


def run_one(suite: Suite, case: Case, progress: dict) -> Outcome:
    """Run a case until it is conclusive, repeating runs that hit an error."""
    with suite.lock:
        state = _state(suite, case, progress)
    kind = _record.kind(case, (suite.record or {}).get("cases", {}).get(case.name))
    failed_rounds = 0
    verdict, needed = _record.evaluate(state["attempts"], kind)
    while needed and failed_rounds <= ERROR_RETRIES:
        chunk = _take(suite, case, state, min(needed, suite.runs))
        _keep(suite, state, progress, chunk)
        if chunk.usage_limit:
            raise Stop("the plan's usage limit is reached")
        errored = len(_record.clean(chunk.attempts)) < len(chunk.attempts)
        failed_rounds += errored or not chunk.attempts
        verdict, needed = _record.evaluate(state["attempts"], kind)
        if suite.runs < _record.RUNS or not chunk.attempts:
            break
    return Outcome(case, verdict, kind, state)


def _guarded(suite: Suite, case: Case, progress: dict) -> Outcome:
    """Run a case; whatever goes wrong, let no further process start."""
    try:
        return run_one(suite, case, progress)
    except BaseException:
        suite.halt.set()
        raise


def _raise_first_reason(futures: list[concurrent.futures.Future]) -> None:
    """Re-raise why the suite stopped, not what stopped because of that."""
    reasons = []
    for future in futures:
        error = future.exception()
        if error is not None:
            reasons.append(error)
    reasons.sort(key=lambda e: str(e) == HALTED)
    for reason in reasons:
        raise reason


def run_cases(suite: Suite, cases: list[Case], progress: dict) -> list[Outcome]:
    """Run the cases, ``suite.jobs`` at a time, and report them in order."""
    with concurrent.futures.ThreadPoolExecutor(suite.jobs) as pool:
        futures = [pool.submit(_guarded, suite, c, progress) for c in cases]
        try:
            concurrent.futures.wait(futures)
        finally:
            suite.halt.set()
    _raise_first_reason(futures)
    suite.halt.clear()
    return [f.result() for f in futures]


def _result(suite: Suite, outcome: Outcome) -> dict:
    state = outcome.state
    fingerprint = state["fingerprint"]
    without = state["without"]
    clean = _record.clean(state["attempts"])
    return {
        "recorded_at": suite.stamp,
        "hashes": fingerprint["hashes"],
        "worker_model": fingerprint["worker_model"],
        "judge_model": fingerprint["judge_model"],
        "cli_version": fingerprint["cli_version"],
        "attempts": state["attempts"],
        "passes": sum(bool(a["passed"]) for a in clean),
        "runs": len(clean),
        "verdict": outcome.verdict,
        "without_score": sum(without) / len(without) if without else None,
        "cost_usd": round(state["cost_usd"], 4),
        "descriptions_hash": _record.descriptions_hash(suite.plugin),
    }


def write_record(suite: Suite, outcomes: list[Outcome]) -> None:
    record = suite.record or _record.empty_record()
    for outcome in outcomes:
        result = _result(suite, outcome)
        safety = "safety" in outcome.case.tags
        _record.add_result(record, outcome.case.name, result, safety)
    names = {c.name for c in suite.plugin.cases()}
    record["cases"] = {n: e for n, e in record["cases"].items() if n in names}
    record["descriptions_hash"] = _record.descriptions_hash(suite.plugin)
    _record.write_json(suite.plugin.record_path, record)


def _report(outcome: Outcome) -> None:
    clean = _record.clean(outcome.state["attempts"])
    passes = sum(bool(a["passed"]) for a in clean)
    errors = len(outcome.state["attempts"]) - len(clean)
    note = f", {errors} run(s) with errors" if errors else ""
    print(
        f"  {outcome.case.name}: {outcome.verdict} "
        f"({passes}/{len(clean)} passed, {outcome.kind}{note})"
    )


def run_plugin(suite: Suite, cases: list[Case]) -> int:
    progress = read_object(suite.progress_path)
    print(f"{suite.plugin.name}: {len(cases)} case(s)")
    outcomes = run_cases(suite, cases, progress)
    for outcome in outcomes:
        _report(outcome)
    if suite.runs < _record.RUNS:
        print(f"  --runs {suite.runs} is exploratory: record.json is unchanged")
        suite.progress_path.unlink(missing_ok=True)
        return 0
    unfinished = [o.case.name for o in outcomes if o.verdict == _record.INCONCLUSIVE]
    if unfinished:
        print(
            f"  inconclusive: {', '.join(unfinished)}; record.json is unchanged. "
            "Run the same command again."
        )
        return STOPPED
    write_record(suite, outcomes)
    suite.progress_path.unlink(missing_ok=True)
    print(f"  recorded in {suite.plugin.record_path}")
    failed = [o for o in outcomes if o.verdict == _record.FAIL]
    return 1 if any(_record.is_blocking(o.kind) for o in failed) else 0


def estimate(selected: list, settings: _runner.Settings, runs: int) -> float:
    total = 0.0
    for _, cases in selected:
        for case in cases:
            two_arms = settings.ablation_for(case) == "with-without"
            total += runs * (COST_WITH + (COST_WITHOUT if two_arms else 0.0))
    return total


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--changed", action="store_true", help="changed components")
    what.add_argument("--core", action="store_true", help="changed, safety, smoke")
    what.add_argument("--full", action="store_true", help="every case")
    what.add_argument("--case", action="append", help="one case by exact name")
    what.add_argument("--validate", action="store_true", help="free load check")
    parser.add_argument("--plugin", action="append")
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    parser.add_argument("--base", default=select_cases.BASE)
    parser.add_argument(
        "--model", default=os.environ.get("PLUGIN_EVAL_MODEL", "sonnet")
    )
    parser.add_argument(
        "--judge-model", default=os.environ.get("PLUGIN_EVAL_JUDGE_MODEL", "haiku")
    )
    parser.add_argument("--runs", type=int, choices=(1, 2, 3), default=_record.RUNS)
    parser.add_argument("--ablation", choices=("none", "with-without"))
    parser.add_argument("--max-cost-usd", type=float, help="cap for this call")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=JOBS)
    parser.add_argument("--yes", action="store_true", help="accept the estimate")
    args = parser.parse_args(argv)
    if (args.core or args.full or args.case) and not args.plugin:
        parser.error("--core, --full and --case need --plugin")
    return args


def _mode(args: argparse.Namespace) -> str:
    for name in ("changed", "core", "full"):
        if getattr(args, name):
            return name
    return "case"


def _selection(args: argparse.Namespace, root: pathlib.Path) -> list:
    if not args.case:
        return select_cases.select_all(root, _mode(args), args.base, args.plugin)
    selected = []
    found = set()
    for plugin in load_plugins(root, args.plugin):
        cases = [c for c in plugin.cases() if c.name in args.case]
        found |= {c.name for c in cases}
        if cases:
            selected.append((plugin, cases))
    unknown = sorted(set(args.case) - found)
    if unknown:
        raise EvalError(f"unknown case: {', '.join(unknown)}")
    return selected


def _load_errors(plugin: Plugin, env: dict) -> list[str]:
    """What the free load check misses, then what it reports itself."""
    claude = _runner.find_claude(env)
    _runner.cli_version(claude, env)
    return rules.errors(plugin) + _runner.validate(claude, plugin, env)


def _validate(args: argparse.Namespace, root: pathlib.Path) -> int:
    env = _runner.child_env(os.environ)
    status = 0
    for plugin in load_plugins(root, args.plugin):
        if not plugin.cases():
            print(f"{plugin.name}: no cases")
            continue
        complaints = _load_errors(plugin, env)
        for complaint in complaints:
            print(f"ERROR: {plugin.name}: {complaint}", file=sys.stderr)
        status = 1 if complaints else status
        if not complaints:
            print(f"{plugin.name}: {len(plugin.cases())} case(s) load")
    return status


def _confirm(args: argparse.Namespace, total: float) -> float:
    """The cap for this call; --full asks before it spends the estimate."""
    print(f"estimate: ${total:.2f} at list price")
    if args.full and not args.yes:
        if input("Run the full suite? [y/N] ").strip().lower() != "y":
            raise EvalError("not confirmed")
    if args.max_cost_usd is not None:
        return args.max_cost_usd
    # A full run gets room for repeats: an estimate is not a measurement.
    return total * 1.5 if args.full else BUDGETS[_mode(args)]


def _run(args: argparse.Namespace, root: pathlib.Path) -> int:
    selected = _selection(args, root)
    if not selected:
        print("no cases to run")
        return 0
    base_env = _runner.child_env(os.environ)
    claude = _runner.find_claude(base_env)
    version = _runner.cli_version(claude, base_env)
    settings = _runner.Settings(
        claude, args.model, args.judge_model, version, args.ablation
    )
    if settings.model == settings.judge_model:
        raise EvalError("the judge must be a different model from the worker")
    _runner.check_login(claude, base_env)
    _runner.check_sandbox([c for _, cases in selected for c in cases])
    _runner.check_yq(selected, base_env)
    budget = Budget(_confirm(args, estimate(selected, settings, args.runs)))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    status = 0
    try:
        for plugin, cases in selected:
            with _runner.stubs(plugin) as stub_dir:
                env = _runner.child_env(os.environ, stub_dir)
                record = _record.load(plugin.record_path)
                suite = Suite(plugin, settings, budget, env, args.runs, stamp, record)
                status = max(status, run_plugin(suite, cases), key=_severity)
    except Stop as stop:
        print(f"stopped: {stop}. Run the same command again to resume.")
        status = STOPPED
    finally:
        print(f"cost of this call: ${budget.spent:.2f}")
    return status


def _severity(status: int) -> int:
    return {0: 0, STOPPED: 1, 1: 2}[status]


def _terminate(signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    root = args.root.resolve()
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, _terminate)
    try:
        return _validate(args, root) if args.validate else _run(args, root)
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("interrupted: record.json is unchanged for unfinished plugins")
        return STOPPED


if __name__ == "__main__":
    sys.exit(main())
