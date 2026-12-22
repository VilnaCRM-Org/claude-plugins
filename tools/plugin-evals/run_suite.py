#!/usr/bin/env python3
"""Run eval cases under your Claude subscription and record the results.

One case runs per ``claude plugin eval`` process, a few at a time (--jobs).
Progress is saved after each, so a usage limit, the budget or Ctrl-C loses at
most the cases in flight: run the same command again to resume. Every
conclusive case is recorded; a case whose recorded result is current is
skipped unless --rerun.

Exit codes: 0 done, 1 a blocking case failed or the suite could not start,
3 stopped early or a case stayed inconclusive.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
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
import _trust  # noqa: E402
import select_cases  # noqa: E402
from _cases import Case, EvalError, Plugin, load_plugins, read_object  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
BUDGETS = {"changed": 10.0, "core": 10.0, "case": 5.0}
# Measured list-price averages per run (plan: Usage), judge included.
COST_WITH = 0.12
COST_WITHOUT = 0.05
ERROR_RETRIES = 2
TIMEOUT_RETRIES = 1
JOBS = 3
STOPPED = 3
HALTED = "another case stopped the suite"
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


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
    stopped: str | None = None
    # Guards the budget and the progress file, which all processes share.
    lock: threading.Lock = dataclasses.field(default_factory=threading.Lock)
    halt: threading.Event = dataclasses.field(default_factory=threading.Event)

    @property
    def results(self) -> pathlib.Path:
        return self.plugin.evals / "results"

    @property
    def progress_path(self) -> pathlib.Path:
        return self.results / "progress.json"

    @property
    def exploratory(self) -> bool:
        return self.runs < _record.RUNS


@dataclasses.dataclass
class Outcome:
    case: Case
    verdict: str
    kind: str
    state: dict
    failed_graders: list[str] = dataclasses.field(default_factory=list)
    report: pathlib.Path | None = None


def _fingerprint(plugin: Plugin, settings: _runner.Settings, case: Case) -> dict:
    return {
        "hashes": _record.hashes(plugin, case),
        "worker_model": settings.model,
        "judge_model": settings.judge_model,
        "cli_version": settings.cli_version,
        "ablation": settings.ablation_for(case),
    }


def _saved(progress: dict, case: Case, fingerprint: dict) -> dict | None:
    state = progress.get(case.name)
    if not state or state.get("fingerprint") != fingerprint:
        return None
    return state


def _state(suite: Suite, case: Case, progress: dict) -> dict[str, Any]:
    """Saved attempts, unless the case, the component or a model changed."""
    fingerprint = _fingerprint(suite.plugin, suite.settings, case)
    state = _saved(progress, case, fingerprint)
    if not state:
        state = dict[str, Any](
            fingerprint=fingerprint,
            # The descriptions the attempts are made under, not those on resume.
            descriptions_hash=_record.descriptions_hash(suite.plugin),
            attempts=[],
            without=[],
            cost_usd=0.0,
        )
        progress[case.name] = state
    return state


def _save(suite: Suite, progress: dict) -> None:
    """Exploratory runs leave the saved progress alone."""
    if suite.exploratory:
        return
    started = {n: s for n, s in progress.items() if s["attempts"] or s["without"]}
    if started:
        _record.write_json(suite.progress_path, started)
    else:
        suite.progress_path.unlink(missing_ok=True)


def _cap_message(suite: Suite, case: Case, alone: bool) -> str:
    if alone:
        return (
            f"{case.name} alone does not fit the cap of ${suite.budget.limit:.2f}; "
            "raise it with --max-cost-usd"
        )
    return (
        f"the budget of ${suite.budget.limit:.2f} is spent; "
        "--max-cost-usd sets another cap"
    )


def _take(
    suite: Suite, case: Case, state: dict, needed: int, progress: dict
) -> tuple[_runner.Chunk, pathlib.Path]:
    """Run one process and keep what it reported, also from a partial run."""
    with suite.lock:
        left = suite.budget.left
        alone = suite.budget.spent - state["cost_usd"] <= 0
    if suite.halt.is_set():
        raise Stop(HALTED)
    if left <= 0:
        raise Stop(_cap_message(suite, case, alone))
    output = suite.results / f"{suite.stamp}-{case.name}-{len(state['attempts'])}"
    chunk = _runner.run_case(
        suite.plugin, case, suite.settings, needed, left, output, suite.env
    )
    with suite.lock:
        suite.budget.spent += chunk.cost_usd
        state["cost_usd"] += chunk.cost_usd
        finished = [a for a in chunk.attempts if not (chunk.partial and a["errors"])]
        state["attempts"] += finished
        state["without"] += chunk.without_scores
        _save(suite, progress)
    if chunk.partial:
        alone = suite.budget.spent - state["cost_usd"] <= 1e-9
        reason = f"{case.name}: the run is partial ({chunk.partial})"
        if "cost" in chunk.partial:
            reason = _cap_message(suite, case, alone)
        raise Stop(reason)
    return chunk, output


def _verdict(suite: Suite, case: Case, state: dict, kind: str) -> tuple[str, int]:
    """With two arms, both need RUNS clean runs before a verdict counts."""
    verdict, needed = _record.evaluate(state["attempts"], kind)
    if state["fingerprint"]["ablation"] == "with-without":
        short = _record.RUNS - len(state["without"])
        if short > 0:
            return _record.INCONCLUSIVE, max(needed, short)
    return verdict, needed


def run_one(suite: Suite, case: Case, progress: dict) -> Outcome:
    """Run a case until it is conclusive, repeating runs that hit an error."""
    with suite.lock:
        state = _state(suite, case, progress)
    kind = _record.kind(case, (suite.record or {}).get("cases", {}).get(case.name))
    outcome = Outcome(case, _record.INCONCLUSIVE, kind, state)
    failed_rounds = timeouts = 0
    verdict, needed = _verdict(suite, case, state, kind)
    while needed and failed_rounds <= ERROR_RETRIES and timeouts <= TIMEOUT_RETRIES:
        chunk, output = _take(suite, case, state, min(needed, suite.runs), progress)
        outcome.failed_graders = sorted(
            {*outcome.failed_graders, *chunk.failed_graders}
        )
        outcome.report = output
        if chunk.usage_limit:
            raise Stop("the plan's usage limit is reached")
        failed_rounds += chunk.errored or not chunk.attempts
        timeouts += chunk.timed_out
        verdict, needed = _verdict(suite, case, state, kind)
        if suite.exploratory or not chunk.attempts:
            break
    outcome.verdict = verdict
    return outcome


def _guarded(suite: Suite, case: Case, progress: dict) -> Outcome:
    """Run a case; whatever goes wrong, let no further process start."""
    try:
        return run_one(suite, case, progress)
    except Stop as stop:
        with suite.lock:
            if str(stop) != HALTED:
                suite.stopped = suite.stopped or str(stop)
        suite.halt.set()
        state = _state(suite, case, progress)
        kind = _record.kind(case, (suite.record or {}).get("cases", {}).get(case.name))
        verdict, _ = _verdict(suite, case, state, kind)
        return Outcome(case, verdict, kind, state)
    except BaseException:
        suite.halt.set()
        raise


def run_cases(suite: Suite, cases: list[Case], progress: dict) -> list[Outcome]:
    """Run the cases, ``suite.jobs`` at a time, and report them in order."""
    with concurrent.futures.ThreadPoolExecutor(suite.jobs) as pool:
        futures = [pool.submit(_guarded, suite, c, progress) for c in cases]
        try:
            concurrent.futures.wait(futures)
        except BaseException:
            # End the children first, or leaving the pool waits for them.
            suite.halt.set()
            _runner.stop_children()
            raise
    return [f.result() for f in futures]


def _result(suite: Suite, outcome: Outcome) -> dict:
    state = outcome.state
    without = state["without"]
    return {
        "recorded_at": suite.stamp,
        **state["fingerprint"],
        "descriptions_hash": state["descriptions_hash"],
        "attempts": state["attempts"],
        "without_score": sum(without) / len(without) if without else None,
        "cost_usd": round(state["cost_usd"], 4),
    }


def write_record(suite: Suite, outcomes: list[Outcome]) -> None:
    record = suite.record or _record.empty_record()
    for outcome in outcomes:
        result = _result(suite, outcome)
        safety = "safety" in outcome.case.tags
        _record.add_result(record, outcome.case.name, result, safety)
    names = {c.name for c in suite.plugin.cases()}
    record["cases"] = {n: e for n, e in record["cases"].items() if n in names}
    _record.write(suite.plugin.record_path, record)


def _report(outcome: Outcome) -> None:
    clean = _record.clean(outcome.state["attempts"])
    passes = sum(bool(a["passed"]) for a in clean)
    errors = len(outcome.state["attempts"]) - len(clean)
    note = f", {errors} run(s) with errors" if errors else ""
    print(
        f"  {outcome.case.name}: {outcome.verdict} "
        f"({passes}/{len(clean)} passed, {outcome.kind}{note})"
    )
    if outcome.verdict != _record.PASS and outcome.report:
        if outcome.failed_graders:
            print(f"    failed graders: {', '.join(outcome.failed_graders)}")
        print(f"    report: {outcome.report}")


def _exit_code(outcomes: list[Outcome], unfinished: list) -> int:
    blocking = any(
        o.verdict == _record.FAIL and _record.is_blocking(o.kind) for o in outcomes
    )
    if blocking:
        return 1
    return STOPPED if unfinished else 0


def _record_done(suite: Suite, done: list[Outcome], progress: dict) -> None:
    """Record the conclusive cases and forget their saved attempts."""
    if not done:
        return
    write_record(suite, done)
    for outcome in done:
        progress.pop(outcome.case.name, None)
    _save(suite, progress)
    print(f"  recorded {len(done)} case(s) in {suite.plugin.record_path}")


def run_plugin(suite: Suite, cases: list[Case]) -> int:
    progress = {} if suite.exploratory else read_object(suite.progress_path)
    print(f"{suite.plugin.name}: {len(cases)} case(s)")
    outcomes = run_cases(suite, cases, progress)
    for outcome in outcomes:
        _report(outcome)
    if suite.exploratory:
        print(f"  --runs {suite.runs} is exploratory: nothing is recorded")
        return 0
    done = [o for o in outcomes if o.verdict != _record.INCONCLUSIVE]
    unfinished = [o.case.name for o in outcomes if o.verdict == _record.INCONCLUSIVE]
    _record_done(suite, done, progress)
    if unfinished:
        print(f"  not recorded, inconclusive: {', '.join(unfinished)}")
    return _exit_code(done, unfinished)


def _is_current(
    plugin: Plugin, settings: _runner.Settings, case: Case, record: dict | None
) -> bool:
    """Whether the latest recorded result already answers this run."""
    entry = (record or _record.empty_record())["cases"].get(case.name)
    if not entry:
        return False
    result = _record.latest(entry)
    wanted = _fingerprint(plugin, settings, case)
    if any(result.get(k) != v for k, v in wanted.items()):
        return False
    if case.group != "trigger":
        return True
    return result.get("descriptions_hash") == _record.descriptions_hash(plugin)


def pending(selected: list, settings: _runner.Settings, rerun: bool) -> list:
    """The selection without what is already recorded."""
    if rerun:
        return selected
    left, skipped = [], 0
    for plugin, cases in selected:
        record = _record.load(plugin.record_path)
        kept = [c for c in cases if not _is_current(plugin, settings, c, record)]
        skipped += len(cases) - len(kept)
        if kept:
            left.append((plugin, kept))
    if skipped:
        print(f"skipped {skipped} case(s) with a current result; --rerun repeats them")
    return left


def _is_unpriced(case: Case) -> bool:
    return case.layer in ("agents", "e2e") or case.name.endswith("--full")


def estimate(selected: list, settings: _runner.Settings, runs: int) -> float:
    total = 0.0
    for plugin, cases in selected:
        progress = {}
        if runs == _record.RUNS:
            progress = read_object(plugin.evals / "results" / "progress.json")
        for case in cases:
            state = _saved(progress, case, _fingerprint(plugin, settings, case))
            done = len(_record.clean(state["attempts"])) if state else 0
            two_arms = settings.ablation_for(case) == "with-without"
            price = COST_WITH + (COST_WITHOUT if two_arms else 0.0)
            total += max(runs - done, 0) * price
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
    parser.add_argument("--rerun", action="store_true", help="also current results")
    parser.add_argument(
        "--trust-branch",
        action="store_true",
        help="you have read the diff of a branch with commits by others",
    )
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
    plugins = load_plugins(root, args.plugin)
    for plugin in plugins:
        cases = [c for c in plugin.cases() if c.name in args.case]
        found |= {c.name for c in cases}
        if cases:
            selected.append((plugin, cases))
    unknown = sorted(set(args.case) - found)
    if unknown:
        known = sorted(c.name for p in plugins for c in p.cases())
        raise EvalError(
            f"unknown case: {', '.join(unknown)}; the plugin has: {', '.join(known)}"
        )
    return selected


def _validate(args: argparse.Namespace, root: pathlib.Path) -> int:
    env = _runner.child_env(os.environ)
    status = 0
    claude = None
    for plugin in load_plugins(root, args.plugin):
        if not plugin.cases():
            print(f"{plugin.name}: no cases")
            continue
        if not claude:
            claude = _runner.find_claude(env)
            _runner.cli_version(claude, env)
            _runner.check_load_check(claude, env)
        complaints = rules.errors(plugin) + _runner.validate(claude, plugin, env)
        for complaint in complaints:
            print(f"ERROR: {plugin.name}: {complaint}", file=sys.stderr)
        status = 1 if complaints else status
        if not complaints:
            print(f"{plugin.name}: {len(plugin.cases())} case(s) load")
    return status


def _check_cases(selected: list, judge: str) -> None:
    """Refuse cases that would give the shell a network or let a model grade
    itself."""
    errors = []
    for plugin, cases in selected:
        errors += rules.manifest_errors(plugin)
        for case in cases:
            found = rules.grant_errors(case) + rules.judge_errors(case, plugin, judge)
            errors += [f"{plugin.name}: {case.name}: {e}" for e in found]
    if errors:
        raise EvalError("\n".join(errors))


def _confirm(args: argparse.Namespace, selected: list, total: float) -> float:
    """The cap for this call; --full asks before it spends the estimate."""
    cap = args.max_cost_usd
    if cap is None:
        # A full run gets room for repeats: an estimate is not a measurement.
        cap = total * 1.5 if args.full else BUDGETS[_mode(args)]
    print(f"estimate: ${total:.2f} at list price, cap ${cap:.2f}")
    if any(_is_unpriced(c) for _, cases in selected for c in cases):
        print("  agent, full command and end-to-end prices are not measured yet")
    if total > cap:
        print("WARNING: the estimate is above the cap; the run will stop early")
    if args.full and not args.yes:
        if input("Run the full suite? [y/N] ").strip().lower() != "y":
            raise EvalError("not confirmed")
    return cap


def _prepare(args: argparse.Namespace, selected: list) -> _runner.Settings:
    base_env = _runner.child_env(os.environ)
    claude = _runner.find_claude(base_env)
    version = _runner.cli_version(claude, base_env)
    settings = _runner.Settings(
        claude, args.model, args.judge_model, version, args.ablation
    )
    if rules.family(settings.model) == rules.family(settings.judge_model):
        raise EvalError("the judge must be a different model from the worker")
    _check_cases(selected, settings.judge_model)
    _runner.check_login(claude, base_env)
    _runner.check_sandbox([c for _, cases in selected for c in cases])
    _runner.check_yq(selected, base_env)
    return settings


def _run_all(
    args: argparse.Namespace, selected: list, settings: _runner.Settings
) -> int:
    budget = Budget(_confirm(args, selected, estimate(selected, settings, args.runs)))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    status = 0
    try:
        for plugin, cases in selected:
            with _runner.stubs(plugin) as stub_dir:
                env = _runner.child_env(os.environ, stub_dir)
                record = _record.load(plugin.record_path)
                suite = Suite(plugin, settings, budget, env, args.runs, stamp, record)
                suite.jobs = args.jobs
                status = max(status, run_plugin(suite, cases), key=_severity)
            if suite.stopped:
                print(
                    f"stopped: {suite.stopped}. Run the same command again to resume."
                )
                return max(status, STOPPED, key=_severity)
    finally:
        print(f"cost of this call: ${budget.spent:.2f}")
    return status


def _run(args: argparse.Namespace, root: pathlib.Path) -> int:
    selected = _selection(args, root)
    if not selected:
        print("no cases to run")
        return 0
    _trust.check(root, args.base, args.trust_branch)
    with contextlib.ExitStack() as locks:
        for plugin, _ in selected:
            locks.enter_context(_runner.plugin_lock(plugin))
        settings = _prepare(args, selected)
        left = selected
        if args.runs == _record.RUNS:
            left = pending(selected, settings, args.rerun)
        if not left:
            print("no cases to run")
            return 0
        return _run_all(args, left, settings)


def _severity(status: int) -> int:
    return {0: 0, STOPPED: 1, 1: 2}[status]


def _terminate(signum: int, _frame: object) -> None:
    # A second signal must not interrupt the cleanup.
    for other in SIGNALS:
        signal.signal(other, signal.SIG_IGN)
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    root = args.root.resolve()
    before = {s: signal.signal(s, _terminate) for s in SIGNALS}
    try:
        return _validate(args, root) if args.validate else _run(args, root)
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print(
            "interrupted: finished attempts are saved. "
            "Run the same command again to resume."
        )
        return STOPPED
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


if __name__ == "__main__":
    sys.exit(main())
