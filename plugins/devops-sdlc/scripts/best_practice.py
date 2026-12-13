#!/usr/bin/env python3
"""Validate, select from and check the infrastructure best-practice catalog (ADR-58).

``best_practice.py validate [CATALOG] [--catalog PATH] [--previous PATH]`` checks
``contract/best-practices.yml`` against the schema of FR-76 and prints
``VALID: <n> rules, <m> areas``. A rule holds exactly the keys of ``RULE_KEYS`` (a
retired rule also holds ``reason``). The catalog is read with the restricted YAML reader
of the plugin (``miniyaml``). One finding is printed for each problem and starts with
the rule id: a duplicate id, an unknown owner, an unknown gate, a missing or incomplete
source, a rule with neither a gate nor a review check, a severity outside
``SEVERITIES`` (``critical`` included), a retired rule without a reason and a rule whose
printed row is over ``ROW_LIMIT`` bytes (NFR-36). With ``--previous`` (the catalog of
the previous release) a rule id that the earlier file holds and this one does not is a
finding too: a rule is never deleted.

``best_practice.py select (--components IDS | --diff BASE..HEAD | --changes FILE)``
prints one sorted line for each applicable rule (all lines together stay under
``SELECTION_BUDGET`` bytes, or the command fails): ``ID | severity | owner | check |
title | statement``. An ``applies_to`` entry is a component id (``C-08``), a layer
(``L3``) or a glob; ids and layers are matched against the components that own the
changed paths (``--catalog-components`` is the component catalog, ``--root`` the
repository), a glob against the changed paths, and with ``--components`` only ids and
layers count. A retired rule is never selected and a rule that matches nothing is not
selected, so a documentation-only diff prints nothing. The output of ``select`` is the
selection file of ``check``.

``best_practice.py show BP-ID`` prints one rule (retired rules included).

``best_practice.py check --verdicts FILE --selection FILE [--qa LEDGER]`` reads the
verdict table ``{verdicts: [{rule, reviewer, verdict, file, evidence, reason, finding,
covers, escalation}]}``. A verdict is ``pass``, ``fail``, ``not applicable`` or
``covered``. ``pass`` and ``fail`` carry ``evidence``, ``not applicable`` a ``reason``
that names the missing condition and ``covered`` the ``covers`` id of the finding the
owner raised (the ``finding`` field of an owner row); a ``covered`` row takes the
outcome of that finding. Findings are keyed by rule and file: of two rows with one key
the owner's row is kept. ``fr-nfr-reviewer`` may not record ``fail`` on a rule that
another reviewer owns. A selected rule with no verdict (a silent skip), a verdict for a
rule that was not selected and, when ``--qa`` (a ledger of ``qa_gates.py``) is given, a
``pass`` or ``fail`` that disagrees with the row of the gate in ``check.gate`` exit 1.
A ``fail`` of severity ``blocking`` blocks; one of severity ``major`` blocks unless its
row names an ``escalation`` that holds a maintainer reference, a ``@login`` or an
``owner/repo#N`` issue or pull request (any other text is no escalation and the fail
blocks); one of severity ``advisory`` is only reported. The last line printed is
``best-practices: N applicable, N pass, N not applicable, N blocking fail`` (FR-77).
The escalated and advisory rules are not counted on that line: each has a line of its
own before it, so the counts of the line cover the pass, not applicable and blocking
rules and the others are listed by name.

Exit codes: 0 ok, 1 invalid catalog, finding or blocking fail, 2 usage or unreadable
input. The module is stdlib only; only ``select --diff`` runs a command, ``git diff``.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import miniyaml  # noqa: E402

__all__ = ["main", "validate_catalog"]

PLUGIN = Path(__file__).resolve().parents[1]
CATALOG = PLUGIN / "contract" / "best-practices.yml"

CATALOG_VERSION = 1
AREAS = ("K8S", "HELM", "IAC", "CF", "GITOPS", "SEC", "DATA", "SRE")
SEVERITIES = ("blocking", "major", "advisory")
# A maintainer reference: a GitHub login or an owner/repo#N issue or pull request.
_MAINTAINER_REF = re.compile(
    r"(?<![\w@/#.-])(?:@[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
    r"|[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[0-9]+)(?![\w#-])"
)
STATUSES = ("active", "retired")
OWNERS = (
    "k8s-quality-reviewer",
    "security-reviewer",
    "rollout-safety-reviewer",
    "fr-nfr-reviewer",
)
VERDICTS = ("pass", "fail", "not applicable", "covered")
EXTRA_GATES = ("lint-deploy-diff", "cost-check")
_GATE_TOKEN = re.compile(r"G[1-8](?:-(?:pulumi|host))?|R[1-7S](?:-cluster)?")
KNOWN_GATES = frozenset(
    token for token in component_catalog.PROOFS if _GATE_TOKEN.fullmatch(token)
) | frozenset(EXTRA_GATES)
TOP_KEYS = ("catalog_version", "rules")
RULE_KEYS = (
    "id",
    "area",
    "title",
    "statement",
    "source",
    "severity",
    "applies_to",
    "check",
    "owner",
    "org_ref",
    "status",
)
OPTIONAL_KEYS = ("reason",)
SOURCE_KEYS = ("name", "version", "url")
ROW_LIMIT = 280
SELECTION_BUDGET = 20000
FR_NFR = "fr-nfr-reviewer"
_ID = re.compile(r"BP-([A-Z0-9]+)-[0-9]{2}")
_COMPONENT = re.compile(r"C-[0-9]{2}")
_LAYER = re.compile(r"L[1-8]")
_ROW_ID = re.compile(r"(BP-[A-Z0-9]+-[0-9]{2})(?:\s|$)")


class UsageError(Exception):
    """An unreadable or malformed input; the exit code is 2."""


# --- the catalog ------------------------------------------------------------------


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _row(rule: dict[str, Any]) -> str:
    """Return the printed row of a rule, the text that ``select`` prints."""
    check = rule["check"]
    kind = (
        f"gate:{check['gate']}"
        if check["kind"] == "gate"
        else f"review:{check['reviewer']}"
    )
    return (
        f"{rule['id']} | {rule['severity']} | {rule['owner']} | {kind} | "
        f"{rule['title']} | {rule['statement']}"
    )


def _check_source(rid: str, source: Any, out: list[str]) -> None:
    if not isinstance(source, dict) or set(source) != set(SOURCE_KEYS):
        out.append(f"{rid}: source must be a mapping of {', '.join(SOURCE_KEYS)}")
        return
    for key in SOURCE_KEYS:
        if not _text(source[key]):
            out.append(f"{rid}: source.{key} is missing")
    url = source["url"]
    if _text(url) and not url.startswith("https://"):
        out.append(f"{rid}: source.url must be an https URL")


def _check_applies(rid: str, applies: Any, out: list[str]) -> None:
    if not isinstance(applies, list) or not applies:
        out.append(f"{rid}: applies_to must be a non-empty list")
        return
    for entry in applies:
        if not _text(entry):
            out.append(f"{rid}: applies_to entries must be text")
        elif _kind_of(entry) == "glob":
            try:
                component_catalog.glob_regex(entry)
            except ValueError as error:
                out.append(f"{rid}: applies_to glob {entry!r}: {error}")


def _kind_of(entry: str) -> str:
    if _COMPONENT.fullmatch(entry):
        return "component"
    return "layer" if _LAYER.fullmatch(entry) else "glob"


def _check_gate(rid: str, check: dict[str, Any], out: list[str]) -> None:
    if set(check) != {"kind", "gate"}:
        out.append(f"{rid}: a gate check holds kind and gate only")
    elif not isinstance(check["gate"], str) or check["gate"] not in KNOWN_GATES:
        out.append(f"{rid}: unknown gate {check['gate']!r}")


def _check_review(rid: str, check: dict[str, Any], out: list[str]) -> None:
    if set(check) != {"kind", "reviewer", "evidence"}:
        out.append(f"{rid}: a review check holds kind, reviewer and evidence only")
        return
    if check["reviewer"] not in OWNERS:
        out.append(f"{rid}: unknown reviewer {check['reviewer']!r}")
    if not _text(check["evidence"]):
        out.append(f"{rid}: review check evidence is missing")


def _check_check(rid: str, check: Any, out: list[str]) -> None:
    kind = check.get("kind") if isinstance(check, dict) else None
    if kind == "gate":
        _check_gate(rid, check, out)
    elif kind == "review":
        _check_review(rid, check, out)
    else:
        out.append(f"{rid}: check must be a gate check or a review check")


def _check_status(rid: str, rule: dict[str, Any], out: list[str]) -> None:
    if rule["status"] not in STATUSES:
        out.append(f"{rid}: status must be one of {', '.join(STATUSES)}")
    elif rule["status"] == "retired" and not _text(rule.get("reason")):
        out.append(f"{rid}: a retired rule needs a reason")
    elif rule["status"] == "active" and "reason" in rule:
        out.append(f"{rid}: only a retired rule has a reason")


def _check_texts(rid: str, rule: dict[str, Any], out: list[str]) -> None:
    for key in ("title", "statement"):
        if not _text(rule[key]):
            out.append(f"{rid}: {key} is missing")
    if not isinstance(rule["org_ref"], str):
        out.append(f"{rid}: org_ref must be text, empty when no org id exists")
    if rule["severity"] not in SEVERITIES:
        out.append(f"{rid}: severity must be one of {', '.join(SEVERITIES)}")
    if rule["owner"] not in OWNERS:
        out.append(f"{rid}: unknown owner {rule['owner']!r}")


def _row_size(rid: str, rule: dict[str, Any], out: list[str]) -> None:
    try:
        size = len(_row(rule).encode("utf-8"))
    except (KeyError, TypeError):
        return
    if size > ROW_LIMIT:
        out.append(f"{rid}: printed row is {size} bytes, over {ROW_LIMIT}")


def _rule_id(index: int, rule: Any, out: list[str]) -> str | None:
    if not isinstance(rule, dict):
        out.append(f"rules[{index}]: must be a mapping")
        return None
    rid = rule.get("id")
    match = _ID.fullmatch(rid) if isinstance(rid, str) else None
    if match is None or match.group(1) not in AREAS:
        out.append(f"rules[{index}]: id must look like BP-<AREA>-nn, got {rid!r}")
        return None
    return rid


def _check_keys(rid: str, rule: dict[str, Any], out: list[str]) -> bool:
    missing = [k for k in RULE_KEYS if k not in rule]
    extra = [k for k in rule if k not in (*RULE_KEYS, *OPTIONAL_KEYS)]
    if missing:
        out.append(f"{rid}: missing keys {', '.join(missing)}")
    if extra:
        out.append(f"{rid}: unknown keys {', '.join(extra)}")
    return not missing


def _check_rule(index: int, rule: Any, out: list[str]) -> str | None:
    rid = _rule_id(index, rule, out)
    if rid is None:
        return None
    if _check_keys(rid, rule, out):
        if rule["area"] != rid.split("-")[1]:
            out.append(f"{rid}: area {rule['area']!r} differs from the id")
        _check_texts(rid, rule, out)
        _check_source(rid, rule["source"], out)
        _check_applies(rid, rule["applies_to"], out)
        _check_check(rid, rule["check"], out)
        _check_status(rid, rule, out)
        _row_size(rid, rule, out)
    return rid


def _check_ids(ids: list[str], out: list[str]) -> None:
    seen: set[str] = set()
    for rid in ids:
        if rid in seen:
            out.append(f"{rid}: duplicate id")
        seen.add(rid)


def validate_catalog(
    data: Any, previous: frozenset[str] = frozenset()
) -> tuple[list[str], int, int]:
    """Return ``(findings, rule count, area count)`` of one parsed catalog."""
    out: list[str] = []
    if not isinstance(data, dict) or set(data) != set(TOP_KEYS):
        return [f"catalog: top level keys must be {', '.join(TOP_KEYS)}"], 0, 0
    version = data["catalog_version"]
    if type(version) is not int or version != CATALOG_VERSION:
        out.append(f"catalog: catalog_version must be {CATALOG_VERSION}")
    rules = data["rules"]
    if not isinstance(rules, list):
        return [*out, "catalog: rules must be a list"], 0, 0
    ids = [r for i, rule in enumerate(rules) if (r := _check_rule(i, rule, out))]
    _check_ids(ids, out)
    out.extend(
        f"{rid}: deleted since the previous release"
        for rid in sorted(previous - set(ids))
    )
    areas = {rid.split("-")[1] for rid in ids}
    return out, len(ids), len(areas)


def _read_text(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def _load(path: str) -> Any:
    try:
        return miniyaml.loads(_read_text(path))
    except (OSError, ValueError) as error:
        raise UsageError(f"cannot read {path}: {error}") from error


def _rules_of(data: Any) -> list[dict[str, Any]]:
    """Return the rules of a catalog that passed ``validate_catalog``."""
    return data["rules"]


def _valid_rules(path: str) -> list[dict[str, Any]]:
    data = _load(path)
    findings, _, _ = validate_catalog(data)
    if findings:
        raise UsageError(
            "the catalog is invalid, run validate: " + "; ".join(findings[:3])
        )
    return _rules_of(data)


def _previous_ids(path: str | None) -> frozenset[str]:
    if path is None:
        return frozenset()
    data = _load(path)
    rules = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rules, list):
        raise UsageError(f"cannot read {path}: no rules list")
    return frozenset(
        r["id"] for r in rules if isinstance(r, dict) and isinstance(r.get("id"), str)
    )


def _cmd_validate(args: argparse.Namespace) -> int:
    path = args.path or args.catalog
    data = _load(path)
    findings, count, areas = validate_catalog(data, _previous_ids(args.previous))
    for finding in findings:
        print(finding, file=sys.stderr)
    if findings:
        return 1
    print(f"VALID: {count} rules, {areas} areas")
    return 0


# --- select and show --------------------------------------------------------------


def _applies(rule: dict[str, Any], tokens: set[str], paths: list[str]) -> bool:
    for entry in rule["applies_to"]:
        if _kind_of(entry) != "glob":
            if entry in tokens:
                return True
        elif any(component_catalog.glob_regex(entry).fullmatch(p) for p in paths):
            return True
    return False


def _component_tokens(path: str, ids: list[str]) -> set[str]:
    rows = {row["id"]: row for row in component_catalog.components(path)}
    unknown = sorted(set(ids) - set(rows))
    if unknown:
        raise UsageError(f"unknown component: {', '.join(unknown)}")
    return {t for i in ids for t in (i, rows[i]["layer"])}


def _changed_paths(args: argparse.Namespace) -> list[str]:
    if args.diff:
        try:
            base, head = component_catalog.diff_sides(args.diff)
            return component_catalog.diff_paths(args.root, base, head)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise UsageError(f"cannot read the diff: {error}") from error
    return sorted(set(component_catalog.lines(args.changes)))


def _diff_tokens(args: argparse.Namespace, paths: list[str]) -> set[str]:
    box = component_catalog.selectable(args.catalog_components, ())
    owned, _ = component_catalog.classify(box, paths)
    return {t for i in owned for t in (box.rows[i]["id"], box.rows[i]["layer"])}


def _select(args: argparse.Namespace) -> list[dict[str, Any]]:
    rules = [r for r in _valid_rules(args.catalog) if r["status"] == "active"]
    if args.components is not None:
        ids = [i.strip() for i in args.components.split(",") if i.strip()]
        tokens, paths = _component_tokens(args.catalog_components, ids), []
    else:
        paths = _changed_paths(args)
        tokens = _diff_tokens(args, paths)
    chosen = [r for r in rules if _applies(r, tokens, paths)]
    return sorted(chosen, key=lambda r: r["id"])


def check_selection_budget(rows: list[str]) -> None:
    """Refuse a selection of ``SELECTION_BUDGET`` bytes or more (NFR-36)."""
    size = sum(len(row.encode()) + 1 for row in rows)
    if size >= SELECTION_BUDGET:
        raise ValueError(f"selection is {size} bytes, not under {SELECTION_BUDGET}")


def _cmd_select(args: argparse.Namespace) -> int:
    try:
        rows = [_row(rule) for rule in _select(args)]
        check_selection_budget(rows)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UsageError(f"cannot select: {error}") from error
    for row in rows:
        print(row)
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    for rule in _valid_rules(args.catalog):
        if rule["id"] == args.rule:
            print(miniyaml.dumps(rule), end="")
            return 0
    print(f"unknown rule {args.rule}", file=sys.stderr)
    return 1


# --- check ------------------------------------------------------------------------


class Verdict(NamedTuple):
    """One row of the verdict table."""

    rule: str
    file: str
    reviewer: str
    verdict: str
    evidence: str
    reason: str
    finding: str
    covers: str
    escalation: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.rule, self.file)


def _field(row: dict[str, Any], key: str, where: str) -> str:
    value = row.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise UsageError(f"{where}: {key} must be text")
    return value.strip()


def _verdict_rows(path: str) -> list[Verdict]:
    data = _load(path)
    rows = data.get("verdicts") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise UsageError(f"{path}: expected a mapping with a verdicts list")
    out: list[Verdict] = []
    for index, row in enumerate(rows):
        where = f"verdicts[{index}]"
        if not isinstance(row, dict):
            raise UsageError(f"{where}: must be a mapping")
        out.append(
            Verdict(
                *(
                    _field(row, key, where)
                    for key in (
                        "rule",
                        "file",
                        "reviewer",
                        "verdict",
                        "evidence",
                        "reason",
                        "finding",
                        "covers",
                        "escalation",
                    )
                )
            )
        )
    return out


def _selected_ids(path: str) -> list[str]:
    ids: list[str] = []
    for line in component_catalog.lines(path):
        match = _ROW_ID.match(line)
        if match is None:
            raise UsageError(f"{path}: not a selection row: {line[:40]!r}")
        ids.append(match.group(1))
    return ids


def _qa_rows(path: str | None) -> dict[str, str] | None:
    if path is None:
        return None
    try:
        data = json.loads(_read_text(path))
        return {row["name"]: row["outcome"] for row in data["rows"]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UsageError(f"cannot read the QA ledger {path}: {error}") from error


def _row_problem(row: Verdict, rule: dict[str, Any] | None) -> str | None:
    if rule is None:
        return "a verdict for a rule that was not selected"
    if row.reviewer not in OWNERS:
        return f"reviewer {row.reviewer!r} is not a known reviewer"
    if row.verdict not in VERDICTS:
        return f"verdict {row.verdict!r} is not one of {', '.join(VERDICTS)}"
    if row.verdict == "fail" and row.reviewer == FR_NFR and rule["owner"] != FR_NFR:
        return f"fr-nfr-reviewer may not record fail, {rule['owner']} owns the rule"
    return _verdict_gap(row)


def _verdict_gap(row: Verdict) -> str | None:
    if row.verdict in ("pass", "fail") and not row.evidence:
        return f"a {row.verdict} verdict needs evidence"
    if row.verdict == "not applicable" and not row.reason:
        return "a not applicable verdict needs a reason"
    if row.verdict == "covered" and not row.covers:
        return "a covered verdict needs the owner finding id in covers"
    return None


_OUTCOME_RANK = {"fail": 3, "covered": 2, "pass": 1, "not applicable": 0}


def _dedupe(rows: list[Verdict], owners: dict[str, str]) -> list[Verdict]:
    """Keep one row for each rule and file, whatever the row order.

    The owner's row wins; among other reviewers the worst outcome wins
    (fail, then covered, then pass, then not applicable); a tie keeps the
    first row.
    """
    kept: dict[tuple[str, str], Verdict] = {}
    for row in rows:
        old = kept.get(row.key)
        if old is None or _precedence(row, owners) > _precedence(old, owners):
            kept[row.key] = row
    return list(kept.values())


def _precedence(row: Verdict, owners: dict[str, str]) -> tuple[bool, int]:
    return (row.reviewer == owners[row.rule], _OUTCOME_RANK.get(row.verdict, 0))


def _covered_outcome(
    row: Verdict, findings: dict[str, Verdict], owners: dict[str, str]
) -> tuple[Verdict | None, str | None]:
    """Return ``(the owner finding, problem)`` of a covered row."""
    found = findings.get(row.covers)
    if found is None:
        return None, f"covers {row.covers!r}, which is not a finding"
    if found.rule != row.rule or found.reviewer != owners[row.rule]:
        return None, f"covers {row.covers!r}, which is not the owner finding"
    if found.verdict not in ("pass", "fail", "not applicable"):
        return None, f"covers {row.covers!r}, which has no outcome of its own"
    return found, None


def _ledger_row(gate: str) -> str:
    """Name the ledger row of a gate: ``G7-pulumi`` and ``G7-host`` read row ``G7``."""
    return gate.split("-")[0] if gate.startswith("G") else gate


def _gate_problem(
    rule: dict[str, Any], states: list[tuple[Verdict, str]], qa: dict[str, str] | None
) -> str | None:
    if qa is None or rule["check"]["kind"] != "gate":
        return None
    gate = rule["check"]["gate"]
    seen = qa.get(_ledger_row(gate))
    for row, _ in states:
        if row.verdict == "pass" and seen != "passed":
            return f"pass disagrees with QA gate {gate}: {seen or 'no row'}"
        if row.verdict == "fail" and seen == "passed":
            return f"fail disagrees with QA gate {gate}: passed"
    return None


class Table(NamedTuple):
    """The inputs of one ``check`` run."""

    rules: dict[str, dict[str, Any]]
    selected: list[str]
    rows: list[Verdict]
    qa: dict[str, str] | None


def _row_findings(table: Table, out: list[str]) -> list[Verdict]:
    """Report the problems of single rows and return the rows that stay."""
    good: list[Verdict] = []
    for row in table.rows:
        rule = table.rules.get(row.rule) if row.rule in table.selected else None
        problem = _row_problem(row, rule)
        if problem:
            out.append(f"{row.rule or '?'}: {problem}")
        else:
            good.append(row)
    return good


Pairs = dict[str, list[tuple[Verdict, str]]]


def _resolve(rows: list[Verdict], table: Table, out: list[str]) -> Pairs:
    """Group the effective rows of each rule with their outcome."""
    owners = {rid: rule["owner"] for rid, rule in table.rules.items()}
    findings = {r.finding: r for r in rows if r.finding}
    per_rule: Pairs = {}
    for row in _dedupe(rows, owners):
        state = row.verdict
        if state == "covered":
            found, problem = _covered_outcome(row, findings, owners)
            if found is None:
                out.append(f"{row.rule}: {problem}")
                continue
            state = found.verdict
            row = row._replace(escalation=row.escalation or found.escalation)
        per_rule.setdefault(row.rule, []).append((row, state))
    return per_rule


def _standing(severity: str, pairs: list[tuple[Verdict, str]]) -> str:
    """Return the standing: pass, not applicable, blocking, escalated or advisory."""
    fails = [row for row, state in pairs if state == "fail"]
    if not fails:
        return "pass" if any(s == "pass" for _, s in pairs) else "not applicable"
    if severity == "advisory":
        return "advisory"
    if severity == "major" and all(
        _MAINTAINER_REF.search(row.escalation) for row in fails
    ):
        return "escalated"
    return "blocking"


def _table(args: argparse.Namespace) -> Table:
    rules = {r["id"]: r for r in _valid_rules(args.catalog)}
    selected = _selected_ids(args.selection)
    unknown = sorted(
        {s for s in selected if rules.get(s, {}).get("status") != "active"}
    )
    if unknown:
        raise UsageError(f"selection holds no active rule: {', '.join(unknown)}")
    return Table(
        rules, sorted(set(selected)), _verdict_rows(args.verdicts), _qa_rows(args.qa)
    )


def _run_check(table: Table) -> tuple[list[str], dict[str, list[str]]]:
    """Return the findings and the selected rule ids grouped by standing."""
    out: list[str] = []
    per_rule = _resolve(_row_findings(table, out), table, out)
    groups: dict[str, list[str]] = {
        k: [] for k in ("pass", "not applicable", "blocking", "escalated", "advisory")
    }
    for rid in table.selected:
        pairs = per_rule.get(rid)
        if pairs:
            groups[_standing(table.rules[rid]["severity"], pairs)].append(rid)
            problem = _gate_problem(table.rules[rid], pairs, table.qa)
            out.extend([f"{rid}: {problem}"] if problem else [])
        elif not any(r.rule == rid for r in table.rows):
            out.append(f"{rid}: no verdict for a selected rule (silent skip)")
    out.extend(f"{rid}: blocking fail" for rid in groups["blocking"])
    return out, groups


def _cmd_check(args: argparse.Namespace) -> int:
    table = _table(args)
    findings, groups = _run_check(table)
    for finding in findings:
        print(finding, file=sys.stderr)
    for rid in groups["escalated"]:
        print(f"{rid}: major fail with a maintainer escalation, listed only")
    for rid in groups["advisory"]:
        print(f"{rid}: advisory fail, reported only")
    print(
        f"best-practices: {len(table.selected)} applicable, "
        f"{len(groups['pass'])} pass, "
        f"{len(groups['not applicable'])} not applicable, "
        f"{len(groups['blocking'])} blocking fail"
    )
    return 1 if findings else 0


# --- command line -----------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The best-practice catalog.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="validate the catalog")
    check.add_argument("path", nargs="?", help="the catalog, same as --catalog")
    check.add_argument("--catalog", default=str(CATALOG))
    check.add_argument("--previous", help="the catalog of the previous release")
    check.set_defaults(func=_cmd_validate)
    select = commands.add_parser("select", help="print the rules that apply")
    source = select.add_mutually_exclusive_group(required=True)
    source.add_argument("--components", help="comma separated component ids")
    source.add_argument("--diff", help="a git range BASE..HEAD")
    source.add_argument("--changes", help="file of changed paths, one per line")
    select.add_argument("--catalog", default=str(CATALOG))
    select.add_argument("--catalog-components", default=str(component_catalog.CATALOG))
    select.add_argument("--root", default=".", help="the repository root")
    select.set_defaults(func=_cmd_select)
    show = commands.add_parser("show", help="print one rule")
    show.add_argument("rule", help="a rule id such as BP-K8S-01")
    show.add_argument("--catalog", default=str(CATALOG))
    show.set_defaults(func=_cmd_show)
    verdicts = commands.add_parser("check", help="check a verdict table")
    verdicts.add_argument("--verdicts", required=True, help="the verdict table")
    verdicts.add_argument("--selection", required=True, help="the select output")
    verdicts.add_argument("--catalog", default=str(CATALOG))
    verdicts.add_argument("--qa", help="a QA ledger of qa_gates.py")
    verdicts.set_defaults(func=_cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.func(args)
    except UsageError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
