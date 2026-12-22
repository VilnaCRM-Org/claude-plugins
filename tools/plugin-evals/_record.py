"""Content hashes, verdict rules and the record.json file.

The gate rules these implement are in the "Gate rules" section of
specs/autonomous/2026-12-22-plugin-evals/plan.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
from typing import Any, Iterable

from _cases import Case, EvalError, Plugin, read_json

SCHEMA_VERSION = 1
RUNS = 3
REGRESSION_RUNS = 6
REGRESSION_PASSES = 5
HISTORY = 3
PASS = "PASS"  # nosec B105
FAIL = "FAIL"
INCONCLUSIVE = "INCONCLUSIVE"


def digest(base: pathlib.Path, files: Iterable[pathlib.Path]) -> str:
    """One hash over the names and contents of ``files``, relative to ``base``."""
    total = hashlib.sha256()
    for path in sorted(set(files)):
        total.update(path.relative_to(base).as_posix().encode("utf-8") + b"\0")
        total.update(hashlib.sha256(path.read_bytes()).digest())
    return f"sha256:{total.hexdigest()}"


def case_hash(plugin: Plugin, case: Case) -> str:
    files = plugin.files(case.path)
    mocks = plugin.evals / "mocks"
    if mocks.is_dir():
        files += plugin.files(mocks)
    return digest(plugin.root, files)


def component_files(plugin: Plugin, case: Case) -> list[pathlib.Path]:
    """What the case covers. An untagged safety case covers the whole plugin."""
    components = plugin.components()
    files: list[pathlib.Path] = []
    for name in case.components:
        if name in components:
            files += plugin.files(components[name])
    if not case.components and "safety" in case.tags:
        files = plugin.behavior_files()
    return files


def dependency_files(plugin: Plugin, case: Case) -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    for name in case.components:
        for relative in plugin.shared_paths(name):
            path = plugin.root / relative
            if path.exists():
                files += plugin.files(path)
    return files


def _text_hash(value: object) -> str:
    text = json.dumps(value, sort_keys=True)
    return f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"


def routing_hash(plugin: Plugin, case: Case) -> str:
    """The descriptions that decide what a trigger or quiet case measures."""
    if case.layer != "trigger":
        return _text_hash({})
    descriptions = plugin.descriptions()
    if case.group == "quiet":
        return _text_hash(descriptions)
    own = {n[len("skill-") :] for n in case.components if n.startswith("skill-")}
    watched = {s for s in descriptions if plugin.rerouted({s}) & own}
    return _text_hash({s: descriptions[s] for s in watched})


def hashes(plugin: Plugin, case: Case) -> dict[str, str]:
    return {
        "case": case_hash(plugin, case),
        "component": digest(plugin.root, component_files(plugin, case)),
        "deps": digest(plugin.root, dependency_files(plugin, case)),
        "routing": routing_hash(plugin, case),
    }


def descriptions_hash(plugin: Plugin) -> str:
    return _text_hash(plugin.descriptions())


def kind(case: Case, entry: dict | None) -> str:
    """``capability`` until promoted; then safety cases need 3 of 3."""
    promoted = (entry or {}).get("status") == "regression"
    if not promoted and "regression" not in case.tags:
        return "capability"
    return "safety" if "safety" in case.tags else "regression"


def is_blocking(case_kind: str) -> bool:
    return case_kind != "capability"


def clean(attempts: list[dict]) -> list[dict]:
    """Attempts without a runner error; only these say anything about the case."""
    return [a for a in attempts if not a.get("errors")]


def evaluate(attempts: list[dict], case_kind: str) -> tuple[str, int]:
    """``(verdict, runs still needed)`` for every attempt made so far."""
    results = [bool(a.get("passed")) for a in clean(attempts)]
    if len(results) < RUNS:
        return INCONCLUSIVE, RUNS - len(results)
    one_failure = results[:RUNS].count(False) == 1
    if case_kind == "regression" and one_failure:
        if len(results) < REGRESSION_RUNS:
            return INCONCLUSIVE, REGRESSION_RUNS - len(results)
        enough = results.count(True) >= REGRESSION_PASSES
        return (PASS if enough else FAIL), 0
    return (PASS if all(results) else FAIL), 0


def empty_record() -> dict:
    return {"schema_version": SCHEMA_VERSION, "descriptions_hash": None, "cases": {}}


def _valid_result(result: Any) -> bool:
    if not isinstance(result, dict) or not isinstance(result.get("hashes"), dict):
        return False
    attempts = result.get("attempts")
    return isinstance(attempts, list) and all(isinstance(a, dict) for a in attempts)


def _valid_entry(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    results = entry.get("results")
    if not isinstance(results, list) or not results:
        return False
    return all(_valid_result(r) for r in results)


def load(path: pathlib.Path) -> dict | None:
    data = read_json(path)
    if data is None:
        return None
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise EvalError(f"{path}: not a record with schema_version {SCHEMA_VERSION}")
    cases = data.get("cases")
    if not isinstance(cases, dict):
        raise EvalError(f"{path}: 'cases' must be an object")
    broken = sorted(n for n, entry in cases.items() if not _valid_entry(entry))
    if broken:
        raise EvalError(f"{path}: malformed entries: {', '.join(broken)}")
    return data


def write_json(path: pathlib.Path, data: object) -> None:
    """Replace ``path`` in one step, so an interrupt cannot leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def _same_test(old: dict, new: dict) -> bool:
    """A changed case or worker model starts a new history."""
    return (
        old["hashes"].get("case") == new["hashes"]["case"]
        and old.get("worker_model") == new["worker_model"]
    )


def add_result(record: dict, name: str, result: dict, safety: bool = False) -> None:
    """Append an accepted result and promote the case when it has earned it.

    Three passing results in a row promote a case; a safety case is promoted by
    its first.
    """
    entry = record["cases"].get(name, {"status": "capability", "results": []})
    history = [r for r in entry["results"] if _same_test(r, result)]
    history = (history + [result])[-HISTORY:]
    status = entry.get("status", "capability")
    needed = 1 if safety else HISTORY
    recent = history[-needed:]
    if len(recent) == needed and all(r.get("verdict") == PASS for r in recent):
        status = "regression"
    record["cases"][name] = {"status": status, "results": history}


def latest(entry: dict) -> dict:
    return entry["results"][-1]
