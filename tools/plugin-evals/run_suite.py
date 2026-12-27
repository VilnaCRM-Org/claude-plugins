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
from collections.abc import Callable
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import _coverage_rules as rules  # noqa: E402
import _merge  # noqa: E402
import _procs  # noqa: E402
import _record  # noqa: E402
import _runner  # noqa: E402
import _trust  # noqa: E402
import select_cases  # noqa: E402
from _cases import (  # noqa: E402
    LAYERS,
    Case,
    EvalError,
    Plugin,
    load_plugins,
    read_object,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
# 12 covers a run of every trigger case that a new description can move.
BUDGETS = {"changed": 12.0, "core": 12.0}
FULL_FLOOR = 5.0
# A layer's cap follows its estimate, so above this it asks first.
LAYER_ASKS_ABOVE = 12.0
NAMES_ASKED = 5
# Measured list-price averages per run from the committed records, for sonnet
# with haiku as judge; an outcome run has both arms. The command, agent and
# end-to-end figures average the latest recorded result of each case.
RUN_COST = {
    "trigger": 0.10,
    "commands": 0.14,
    "agents": 0.20,
    "outcome": 0.15,
    "safety": 0.12,
    "e2e": 0.24,
}
FULL_COMMAND_COST = 0.23
FULL_REVIEW_COST = 1.54
# No recorded price counts for more per run; the dearest measured is $3.09.
MAX_RUN_PRICE = 5.0
# A baseline arm asked for on a case of another layer.
COST_WITHOUT = 0.05
ERROR_RETRIES = 2
TIMEOUT_RETRIES = 1
# After this many cases without a readable result, the cause is not the case.
BROKEN_CASES = 3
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
    # Whether this run keeps the --rerun marker, and whether it retries a case
    # that had timed out too often.
    marked: bool = False
    retry_timeouts: bool = False
    stopped: str | None = None
    # A case is neither recorded nor out of timeout retries: still to be run.
    unsettled: bool = False
    broken: int = 0
    # What each case cost in this call.
    case_spent: dict[str, float] = dataclasses.field(default_factory=dict)
    # Guards the budget and the progress file, which all processes share.
    lock: threading.Lock = dataclasses.field(default_factory=threading.Lock)
    halt: threading.Event = dataclasses.field(default_factory=threading.Event)

    @property
    def results(self) -> pathlib.Path:
        return self.plugin.evals / "results"

    @property
    def progress_path(self) -> pathlib.Path:
        return self.results / "progress.json"

    def alone(self, case: Case) -> bool:
        """Whether this case is all that the call has paid for."""
        return self.budget.spent - self.case_spent.get(case.name, 0.0) <= 1e-9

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
    error: str | None = None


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
            timeouts=0,
        )
        progress[case.name] = state
    return state


def _save(suite: Suite, progress: dict) -> None:
    """Exploratory runs leave the saved progress alone."""
    if suite.exploratory:
        return
    started = {
        n: s
        for n, s in progress.items()
        if s["attempts"] or s["without"] or s.get("timeouts")
    }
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
        alone = suite.alone(case)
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
        spent = suite.case_spent.get(case.name, 0.0) + chunk.cost_usd
        suite.case_spent[case.name] = spent
        state["cost_usd"] += chunk.cost_usd
        state["timeouts"] = state.get("timeouts", 0) + chunk.timed_out
        finished = [a for a in chunk.attempts if not (chunk.partial and a["errors"])]
        state["attempts"] += finished
        state["without"] += chunk.without_scores
        _save(suite, progress)
        alone = suite.alone(case)
    if chunk.partial:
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
    failed_rounds = 0
    verdict, needed = _verdict(suite, case, state, kind)
    # Timeouts are counted over every call: the case would time out again.
    while (
        needed
        and failed_rounds <= ERROR_RETRIES
        and state.get("timeouts", 0) <= TIMEOUT_RETRIES
    ):
        chunk, output = _take(suite, case, state, min(needed, suite.runs), progress)
        outcome.failed_graders = sorted(
            {*outcome.failed_graders, *chunk.failed_graders}
        )
        outcome.report = output
        if chunk.usage_limit:
            raise Stop("the plan's usage limit is reached")
        failed_rounds += chunk.errored or not chunk.attempts
        verdict, needed = _verdict(suite, case, state, kind)
        if suite.exploratory or not chunk.attempts:
            break
    outcome.verdict = verdict
    return outcome


def _unfinished(suite: Suite, case: Case, progress: dict) -> Outcome:
    state = _state(suite, case, progress)
    kind = _record.kind(case, (suite.record or {}).get("cases", {}).get(case.name))
    verdict, _ = _verdict(suite, case, state, kind)
    return Outcome(case, verdict, kind, state)


def _guarded(suite: Suite, case: Case, progress: dict) -> Outcome:
    """Run a case. A stop ends the suite; a case without a readable result does
    so only when others have none either."""
    try:
        return run_one(suite, case, progress)
    except Stop as stop:
        with suite.lock:
            if str(stop) != HALTED:
                suite.stopped = suite.stopped or str(stop)
        suite.halt.set()
        return _unfinished(suite, case, progress)
    except EvalError as exc:
        with suite.lock:
            suite.broken += 1
            if suite.broken >= BROKEN_CASES:
                suite.stopped = suite.stopped or "several cases have no result"
                suite.halt.set()
        outcome = _unfinished(suite, case, progress)
        outcome.error = str(exc)
        return outcome
    except BaseException:
        suite.halt.set()
        raise


def run_cases(suite: Suite, cases: list[Case], progress: dict) -> list[Outcome]:
    """Run the cases, ``suite.jobs`` at a time, and report them in order."""
    with concurrent.futures.ThreadPoolExecutor(suite.jobs) as pool:
        try:
            futures = [pool.submit(_guarded, suite, c, progress) for c in cases]
            concurrent.futures.wait(futures)
        except BaseException:
            # End the children first, or leaving the pool waits for them.
            suite.halt.set()
            _procs.stop_children()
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
        name = outcome.case.name
        _record.add_result(record, name, result, safety, outcome.kind)
    names = {c.name for c in suite.plugin.cases()}
    record["cases"] = {n: e for n, e in record["cases"].items() if n in names}
    _record.write(suite.plugin.record_path, record)


def _report(suite: Suite, outcome: Outcome) -> None:
    if outcome.error:
        print(f"ERROR: {outcome.error}", file=sys.stderr)
        return
    judged = _record.judged(outcome.state["attempts"])
    passes = sum(bool(a["passed"]) for a in judged)
    errors = _record.case_errors(outcome.state["attempts"])
    note = f", {errors} run(s) with errors" if errors else ""
    if suite.exploratory:
        verdict = f"exploratory: {passes}/{len(judged)} passed{note}"
    else:
        verdict = (
            f"{outcome.verdict} ({passes}/{len(judged)} passed, {outcome.kind}{note})"
        )
    print(f"  {outcome.case.name}: {verdict}")
    if outcome.state.get("timeouts", 0) > TIMEOUT_RETRIES:
        print(
            "    timed out repeatedly; change the case, or try again with --plugin "
            f"{suite.plugin.name} --case {outcome.case.name} --rerun"
        )
    if outcome.verdict != _record.PASS and outcome.report:
        if outcome.failed_graders:
            print(f"    failed graders: {', '.join(outcome.failed_graders)}")
        print(f"    report: {outcome.report}")


def _exit_code(outcomes: list[Outcome], unfinished: list) -> int:
    failing = [
        o.case.name
        for o in outcomes
        if o.verdict == _record.FAIL and _record.is_blocking(o.kind)
    ]
    if failing:
        print(
            f"  blocking case(s) failed: {', '.join(failing)}. Read the report, fix "
            "the plugin and run the same command again."
        )
    if failing or any(o.error for o in outcomes):
        return 1
    return STOPPED if unfinished else 0


def _marker_path(plugin: Plugin) -> pathlib.Path:
    """What an unfinished --rerun has already repeated."""
    return plugin.evals / "results" / "rerun.json"


def _update_marker(plugin: Plugin, stamp: str, done: set, drop: set) -> None:
    path = _marker_path(plugin)
    marker = read_object(path)
    names = (set(marker.get("done", [])) | done) - drop
    if names:
        _record.write_json(
            path, {"started": marker.get("started", stamp), "done": sorted(names)}
        )
    else:
        path.unlink(missing_ok=True)


def _record_done(suite: Suite, done: list[Outcome], progress: dict) -> None:
    """Record the conclusive cases and forget their saved attempts."""
    if not done:
        return
    write_record(suite, done)
    for outcome in done:
        progress.pop(outcome.case.name, None)
    _save(suite, progress)
    if suite.marked:
        names = {o.case.name for o in done}
        _update_marker(suite.plugin, suite.stamp, names, set())
    print(f"  recorded {len(done)} case(s) in {suite.plugin.record_path}")


def run_plugin(suite: Suite, cases: list[Case]) -> int:
    progress = {} if suite.exploratory else read_object(suite.progress_path)
    if suite.retry_timeouts:
        for case in cases:
            progress.get(case.name, {}).pop("timeouts", None)
    print(f"{suite.plugin.name}: {len(cases)} case(s)")
    outcomes = run_cases(suite, cases, progress)
    for outcome in outcomes:
        _report(suite, outcome)
    if suite.exploratory:
        print(f"  --runs {suite.runs} is exploratory: nothing is recorded")
        return 1 if any(o.error for o in outcomes) else 0
    return _keep_outcomes(suite, outcomes, progress)


def _keep_outcomes(suite: Suite, outcomes: list[Outcome], progress: dict) -> int:
    done, unfinished = [], []
    for outcome in outcomes:
        if outcome.verdict == _record.INCONCLUSIVE:
            unfinished.append(outcome.case.name)
        else:
            done.append(outcome)
    suite.unsettled = any(
        o.verdict == _record.INCONCLUSIVE
        and o.state.get("timeouts", 0) <= TIMEOUT_RETRIES
        for o in outcomes
    )
    _record_done(suite, done, progress)
    if unfinished:
        print(f"  not recorded, inconclusive: {', '.join(unfinished)}")
    return _exit_code(outcomes, unfinished)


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


def _fails(case: Case, entry: dict) -> bool:
    """A blocking case whose recorded result is not a pass."""
    case_kind = _record.kind(case, entry)
    verdict, _ = _record.evaluate(_record.latest(entry)["attempts"], case_kind)
    return verdict != _record.PASS and _record.is_blocking(case_kind)


def _split(
    plugin: Plugin,
    cases: list[Case],
    settings: _runner.Settings,
    rerun: bool,
    marked: bool,
) -> tuple[list[Case], list[Case]]:
    """``(to run, skipped)``. A rerun skips only what it has already repeated."""
    record = _record.load(plugin.record_path)
    marker = read_object(_marker_path(plugin)) if marked else {}
    repeated = set(marker.get("done", []))
    skipped = [
        c
        for c in cases
        if (not rerun or c.name in repeated)
        and _is_current(plugin, settings, c, record)
    ]
    return [c for c in cases if c not in skipped], skipped


def pending(
    selected: list, settings: _runner.Settings, rerun: bool, marked: bool
) -> tuple[list, list[str]]:
    """The selection without what is done, and the blocking cases among the
    skipped ones that fail."""
    left, failing, count = [], [], 0
    for plugin, cases in selected:
        kept, skipped = _split(plugin, cases, settings, rerun, marked)
        count += len(skipped)
        if kept:
            left.append((plugin, kept))
        entries = (_record.load(plugin.record_path) or _record.empty_record())["cases"]
        failing += [
            f"{plugin.name}: {c.name}" for c in skipped if _fails(c, entries[c.name])
        ]
    if count and rerun:
        print(f"skipped {count} case(s) already repeated by the unfinished --rerun")
    elif count:
        print(f"skipped {count} case(s) with a current result; --rerun repeats them")
    return left, failing


def _recorded_price(settings: _runner.Settings, case: Case, entry: dict) -> float:
    """What a run cost in the latest result, made as this one would be; else 0."""
    result = _record.latest(entry)
    wanted = {
        "ablation": settings.ablation_for(case),
        "worker_model": settings.model,
        "judge_model": settings.judge_model,
    }
    # Runs stopped by a usage limit cost next to nothing.
    attempts = len(_record.clean(result["attempts"]))
    if any(result.get(k) != v for k, v in wanted.items()) or not attempts:
        return 0.0
    return min(result.get("cost_usd", 0) / attempts, MAX_RUN_PRICE)


def _layer_price(case: Case) -> float:
    if case.name.endswith("review--full"):
        return FULL_REVIEW_COST
    if case.name.endswith("--full"):
        return FULL_COMMAND_COST
    return RUN_COST[case.layer]


def _price(settings: _runner.Settings, case: Case, entry: dict | None) -> float:
    """What one run costs: as in the case's latest recorded result, else the
    average of its layer."""
    own = _recorded_price(settings, case, entry) if entry else 0.0
    if own:
        return own
    baseline = settings.ablation_for(case) == "with-without"
    extra = COST_WITHOUT if baseline and case.layer != "outcome" else 0.0
    return _layer_price(case) + extra


def _missing_runs(state: dict | None, ablation: str, runs: int) -> int:
    missing = runs - (len(_record.clean(state["attempts"])) if state else 0)
    if ablation == "with-without":
        # The CLI runs both arms: the arm that lacks more sets the count.
        without = len(state["without"]) if state else 0
        missing = max(missing, runs - without)
    return max(missing, 0)


def estimate(selected: list, settings: _runner.Settings, runs: int) -> float:
    total = 0.0
    for plugin, cases in selected:
        progress = {}
        if runs == _record.RUNS:
            progress = read_object(plugin.evals / "results" / "progress.json")
        entries = (_record.load(plugin.record_path) or _record.empty_record())["cases"]
        for case in cases:
            state = _saved(progress, case, _fingerprint(plugin, settings, case))
            price = _price(settings, case, entries.get(case.name))
            missing = _missing_runs(state, settings.ablation_for(case), runs)
            total += missing * price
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
    what.add_argument("--layer", choices=LAYERS, help="every case of one layer")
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
    if (args.core or args.full or args.case or args.layer) and not args.plugin:
        parser.error("--core, --full, --case and --layer need --plugin")
    return args


def _mode(args: argparse.Namespace) -> str:
    """The selection mode of a call that names no case and no layer."""
    return next(n for n in ("changed", "core", "full") if getattr(args, n))


def _filtered(plugins: list[Plugin], wanted: Callable[[Case], bool]) -> list:
    selected = []
    for plugin in plugins:
        cases = [c for c in plugin.cases() if wanted(c)]
        if cases:
            selected.append((plugin, cases))
    return selected


def _named(plugins: list[Plugin], names: list[str]) -> list:
    selected = _filtered(plugins, lambda c: c.name in names)
    found = {c.name for _, cases in selected for c in cases}
    unknown = sorted(set(names) - found)
    if unknown:
        known = sorted(c.name for p in plugins for c in p.cases())
        raise EvalError(
            f"unknown case: {', '.join(unknown)}; the plugin has: {', '.join(known)}"
        )
    return selected


def _selection(args: argparse.Namespace, root: pathlib.Path) -> list:
    if args.layer:
        plugins = load_plugins(root, args.plugin)
        return _filtered(plugins, lambda c: c.layer == args.layer)
    if args.case:
        return _named(load_plugins(root, args.plugin), args.case)
    return select_cases.select_all(root, _mode(args), args.base, args.plugin)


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
        complaints = rules.errors(plugin)
        loaded = _runner.validate(claude, plugin, env)
        complaints += [f"{plugin.name}: {c}" for c in loaded]
        for complaint in complaints:
            print(f"ERROR: {complaint}", file=sys.stderr)
        status = 1 if complaints else status
        if not complaints:
            print(f"{plugin.name}: {len(plugin.cases())} case(s) load")
    return status


def _check_cases(selected: list, judge: str) -> None:
    """Before anything is paid: the coverage rules, and no model grading
    itself under the judge of this call."""
    errors = []
    for plugin, cases in selected:
        errors += rules.errors(plugin)
        for case in cases:
            errors += [
                f"{plugin.name}: {case.name}: {e}"
                for e in rules.judge_errors(case, plugin, judge)
            ]
    if errors:
        raise EvalError("\n".join(dict.fromkeys(errors)))


def _cap(args: argparse.Namespace, total: float) -> float:
    # Room for repeats: an estimate is not a measurement. A layer can be as dear
    # as a plugin's whole trigger set, and one full command case can pass $4.
    if args.full or args.layer or args.case:
        return max(total * 1.5, FULL_FLOOR)
    return BUDGETS[_mode(args)]


def _confirm(args: argparse.Namespace, selected: list, total: float) -> float:
    """The cap for this call; --full and a dear --layer ask first."""
    cap = args.max_cost_usd if args.max_cost_usd is not None else _cap(args, total)
    print(f"estimate: ${total:.2f} at list price, cap ${cap:.2f}")
    if total > cap:
        print("WARNING: the estimate is above the cap; the run will stop early")
    _ask(args, total)
    return cap


def _ask(args: argparse.Namespace, total: float) -> None:
    dear = (args.layer or args.case) and total > LAYER_ASKS_ABOVE
    if args.yes or not (args.full or dear):
        return
    if args.full:
        what = "the full suite"
    elif args.layer:
        what = f"every {args.layer} case"
    elif len(args.case) > NAMES_ASKED:
        what = f"{len(args.case)} cases"
    else:
        what = ", ".join(args.case)
    if input(f"Run {what}? [y/N] ").strip().lower() != "y":
        raise EvalError("not confirmed")


def _prepare(args: argparse.Namespace, selected: list) -> _runner.Settings:
    base_env = _runner.child_env(os.environ)
    claude = _runner.find_claude(base_env)
    version = _runner.cli_version(claude, base_env)
    tmpdir = _runner.workspace_tmpdir(os.environ)
    settings = _runner.Settings(
        claude, args.model, args.judge_model, version, args.ablation, tmpdir
    )
    if rules.family(settings.model) == rules.family(settings.judge_model):
        raise EvalError("the judge must be a different model from the worker")
    _check_cases(selected, settings.judge_model)
    _runner.check_login(claude, base_env)
    _runner.check_sandbox([c for _, cases in selected for c in cases])
    _runner.check_yq(selected, base_env)
    return settings


def _cost_line(spent: float, interrupted: bool) -> str:
    note = "; interrupted processes may not be counted" if interrupted else ""
    return f"cost of this call: ${spent:.2f}{note}"


def _run_all(
    args: argparse.Namespace, selected: list, settings: _runner.Settings
) -> tuple[int, bool]:
    """``(status, whether nothing is left to run)``."""
    budget = Budget(_confirm(args, selected, estimate(selected, settings, args.runs)))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    status = 0
    settled = True
    interrupted = False
    try:
        for plugin, cases in selected:
            with _runner.stubs(plugin) as stub_dir:
                env = _runner.child_env(os.environ, stub_dir, settings.tmpdir)
                record = _record.load(plugin.record_path)
                suite = Suite(plugin, settings, budget, env, args.runs, stamp, record)
                suite.jobs = args.jobs
                suite.marked = args.rerun and not args.case
                suite.retry_timeouts = args.rerun and bool(args.case)
                status = max(status, run_plugin(suite, cases), key=_severity)
                settled = settled and not suite.unsettled
            if suite.stopped:
                print(
                    f"stopped: {suite.stopped}. Run the same command again to resume."
                )
                return max(status, STOPPED, key=_severity), False
    except KeyboardInterrupt:
        interrupted = True
        raise
    finally:
        print(_cost_line(budget.spent, interrupted))
    return status, settled


def _finish_rerun(selected: list) -> None:
    """Forget the marker once nothing of the selection is left to run: a case
    that only times out must not keep the others from being repeated."""
    for plugin, cases in selected:
        _update_marker(plugin, "", set(), {c.name for c in cases})


def _standing_failures(args: argparse.Namespace, root: pathlib.Path) -> list[str]:
    """Blocking cases the branch affects whose current result is not a pass;
    ``--changed`` does not select them, and they are not done."""
    commit = select_cases.merge_base(root, args.base)
    files = select_cases.changed_files(root, commit)
    failing = []
    for plugin in load_plugins(root, args.plugin):
        found = select_cases.changes(root, plugin, commit, files)
        entries = (_record.load(plugin.record_path) or _record.empty_record())["cases"]
        failing += [
            f"{plugin.name}: {case.name}"
            for case in plugin.cases()
            if case.name in entries
            and found.affects(plugin, case)
            and not _record.is_stale(plugin, case, entries[case.name])
            and _fails(case, entries[case.name])
        ]
    return failing


def _report_failing(failing: list[str], status: int) -> int:
    if not failing:
        return status
    print(
        "ERROR: blocking case(s) fail with their current result: "
        f"{', '.join(dict.fromkeys(failing))}. Fix the plugin, or repeat with "
        "--case and --rerun.",
        file=sys.stderr,
    )
    return max(status, 1, key=_severity)


def _check_merged(root: pathlib.Path) -> None:
    """Nothing is paid for while the plugins still hold both sides of a merge."""
    if select_cases.git(root, "ls-files", "-u", "--", "plugins/"):
        raise EvalError("plugins/ has unmerged files; finish the merge first")


def _run_pending(
    args: argparse.Namespace, selected: list, settings: _runner.Settings
) -> tuple[int, list[str]]:
    """Run what the selection still lacks: ``(status, failing cases skipped)``."""
    if args.runs < _record.RUNS:
        return _run_all(args, selected, settings)[0], []
    marked = args.rerun and not args.case
    left, failing = pending(selected, settings, args.rerun, marked)
    status, settled = 0, True
    if left:
        status, settled = _run_all(args, left, settings)
    else:
        print("no cases to run")
    if settled and marked:
        _finish_rerun(selected)
    return status, failing


def _run(args: argparse.Namespace, root: pathlib.Path) -> int:
    _check_merged(root)
    for plugin in load_plugins(root, args.plugin):
        _merge.resolve(root, plugin)
    selected = _selection(args, root)
    standing = _standing_failures(args, root) if args.changed else []
    if not selected:
        print("no cases to run")
        return _report_failing(standing, 0)
    _trust.check(root, args.base, args.trust_branch)
    with contextlib.ExitStack() as locks:
        for plugin, _ in selected:
            locks.enter_context(_runner.plugin_lock(plugin))
        status, failing = _run_pending(args, selected, _prepare(args, selected))
        return _report_failing(standing + failing, status)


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
    _procs.allow_children()
    before = {s: signal.signal(s, _terminate) for s in SIGNALS}
    try:
        return _validate(args, root) if args.validate else _run(args, root)
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        if args.runs < _record.RUNS:
            print("interrupted: an exploratory run saves nothing")
        else:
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
