#!/usr/bin/env python3
"""Read, validate and select from the infrastructure component catalog (ADR-47).

``component_catalog.py validate [CATALOG] [--catalog PATH] [--manifest PATH]
[--skills-dir DIR] [--require-skills] [--layout FILE] [--org-export FILE]`` checks
``contract/component-catalog.yml`` against the schema of ADR-47 and prints
``VALID: <n> components, <m> layers``. The catalog is read with the restricted YAML
reader of the plugin (``miniyaml``), so no parser and no dependency is added.

The top-level keys are ``catalog_version`` (1), ``crd_families`` (a list of
``name`` / optional ``group`` / ``kinds`` mappings), ``non_component_globs`` and
``components``, one entry for each of C-01 to C-37. An entry holds exactly the keys
of ``ENTRY_KEYS``. A need of ``needs`` is the string ``Y``, the string ``H`` or the
mapping ``{value: "-", reason: TEXT}``; every ``H`` need names an owner from
``APPLY_OWNERS`` in ``apply_owner`` (the agent never applies, ADR-49). A proof or drill
name must belong to the closed set ``PROOFS`` plus the drill names of the profile
schema. No field may hold a version-shaped literal (NFR-24): pins live in
``platform/versions.yaml``, never here.

Optional inputs widen the check: ``--manifest`` is the component manifest whose skill
additions form the roster of owning skills (default ``tests/component_manifest.json``),
``--require-skills`` also demands the skill folder under ``--skills-dir``,
``--layout`` is a file of repository paths, one per line, that every component glob
must match at least once, and ``--org-export`` is a file of org plan ids (whitespace
or comma separated) that every id cited in ``org`` must be listed in (NFR-22).

An optional ``degrade_notes`` list holds the decisions that the catalog records instead
of resolving them (the Perses kinds of the G2 families, Story 8.14).

``component_catalog.py schemas --schema-dir DIR [--catalog PATH] FILE...`` is the
offline schema check of G2 (Story 8.14, FR-61). It reads the manifests of the files.
For each document whose group and kind belong to a ``crd_families`` entry it needs the
file ``DIR/<group>/<kind in lower case>_<version>.json``, the layout that
``kubeconform`` reads with ``-schema-location``, never a download. A document with no
such file prints ``not run (unsupported input): KIND apiVersion has no schema in DIR``
and the run exits 1 (the gate escalates, never passes); a clean run prints
``SCHEMAS: <n> documents covered``. An input with no covered document, or a document of
a non-built-in group that no family lists, prints the same ``not run`` line and exits 1;
an empty or malformed ``crd_families`` list exits 2.

``component_catalog.py show C-nn`` prints the catalog fields of one component, no
procedure text. ``component_catalog.py guide-rows`` prints one decision-guide triage
row for each owning skill with its component ids, from the catalog and the skill
folders, never from a literal count.

``component_catalog.py select (--diff BASE..HEAD | --changes FILE) [--hints IDS]
[--independent IDS] [--phase P] [--profile FILE] [--decisions PATHS] [--root DIR]
[--base-versions FILE --head-versions FILE]`` maps changed paths to components and
prints sorted JSON (Story 8.7, FR-67): per component its owning skill, applicable
needs, apply owners, proofs, drills, human steps, ``after_spike`` entry and
``blocked_by_spike``, plus the changed add-on pins and the ``unowned`` paths (no
component, not on the allow list, which is ``non_component_globs`` plus the profile
``components.non_component_globs``). A deleted file keeps its base-ref path, so it
selects the component it belonged to; a changed ``platform/versions.yaml`` key that a
component lists in ``addons`` selects that component plus C-17. Hints add components,
the diff wins when both name one, and an unknown id exits 2. A component in state
``after-spike`` is ``blocked_by_spike`` (the maintainer owns the decision) until a
decision record file named for the spike, listed in ``components.decisions`` or
``--decisions``, holds a ``Status: accepted`` line; a component named in
``--independent`` does not depend on the choice and is never blocked.

``component_catalog.py budget --selection FILE [--profile FILE] [--max-minutes N]``
sums the QA budget of the selected proofs (``FIXED_MINUTES`` and the per-add-on,
per-proof and per-drill rows) and compares it with ``quality.max_qa_minutes`` (150 by
default); it exits 1 over the cap with the instruction to split the pull request.

Exit codes: 0 valid, 1 invalid (a finding, an unknown id, an unowned path, a budget over
the cap), 2 usage or unreadable input, an unknown hint id included. The module is stdlib
only and takes an argument vector; only ``select --diff`` runs a command, ``git diff``.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess  # nosec B404
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple, TypeGuard

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
from validate_profile import DRILL_NAMES  # noqa: E402

__all__ = ["glob_regex", "main", "validate_catalog"]

PLUGIN = Path(__file__).resolve().parents[1]
CATALOG = PLUGIN / "contract" / "component-catalog.yml"
MANIFEST = PLUGIN / "tests" / "component_manifest.json"
SKILLS = PLUGIN / "skills"

CATALOG_VERSION = 1
COMPONENT_COUNT = 37
LAYERS = tuple(f"L{n}" for n in range(1, 9))
DELIVERY = ("PU", "CI", "WF", "HM", "AD", "UC", "LC", "SC", "RB")
PHASES = ("P0", "P1", "P2", "P3", "P4")
STATES = ("defined", "after-spike", "deferred")
DATA_STATES = ("none", "rebuilt-from-git", "backed-up", "accepted-loss")
APPLY_OWNERS = ("ci", "argo-cd", "org-app", "human", "local")
NEEDS = tuple(f"N{n}" for n in range(1, 11))
ORG_KEYS = ("fr", "adr", "epic", "story")
TOP_KEYS = ("catalog_version", "crd_families", "non_component_globs", "components")
OPTIONAL_TOP_KEYS = ("degrade_notes",)
SCHEMA_DIR = PLUGIN / "tests" / "fixtures" / "crd-schemas"
ENTRY_KEYS = (
    "id",
    "name",
    "layer",
    "delivery",
    "phase",
    "owner_repo",
    "version_source",
    "org",
    "globs",
    "kinds",
    "addons",
    "owning_skill",
    "needs",
    "apply_owner",
    "proof",
    "drills",
    "state",
    "data_state",
    "after_spike",
    "human_steps",
)
OPTIONAL_KEYS = ("tentative_globs",)
PROOFS = frozenset(
    {f"G{n}" for n in range(1, 9)}
    | {"G7-pulumi", "G7-host", "R1", "R2", "R3", "R4", "RS", "R5", "R5-cluster"}
    | {"R6", "R7", "DE"}
    | set(DRILL_NAMES)
)
_ID = re.compile(r"C-[0-9]{2}")
_VERSION = re.compile(r"(?<![\w.])v?[0-9]+\.[0-9]+(?:\.[0-9]+)?")
_BAD_GLOB_CHARS = "[]{}\\"
_FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)
FALLBACK_DESCRIPTION = "Use when a change touches the files of the components below."


class Env(NamedTuple):
    """Optional context of one ``validate`` run."""

    roster: frozenset[str]
    skills_dir: Path
    require_skills: bool
    layout: tuple[str, ...] | None
    org_ids: frozenset[str] | None
    kinds: frozenset[str]
    non_component: tuple[re.Pattern[str], ...]
    non_component_literals: tuple[str, ...]


def glob_regex(glob: str) -> re.Pattern[str]:
    """Compile a repository glob: ``**`` crosses folders, ``*`` and ``?`` do not."""
    if not glob or glob.startswith("/") or ".." in glob.split("/"):
        raise ValueError("a glob must be a non-empty relative path without '..'")
    if any(char in glob for char in _BAD_GLOB_CHARS):
        raise ValueError("a glob may not use [ ] { } or a backslash")
    out, pos = "", 0
    while pos < len(glob):
        if glob.startswith("**/", pos):
            out, pos = out + "(?:.*/)?", pos + 3
        elif glob.startswith("**", pos):
            out, pos = out + ".*", pos + 2
        else:
            char = glob[pos]
            out += {"*": "[^/]*", "?": "[^/]"}.get(char, re.escape(char))
            pos += 1
    return re.compile(out)


def _strings(value: Any) -> Iterator[str]:
    """Yield every string and float of a nested value as text."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _strings(key)
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)
    elif isinstance(value, float):
        yield repr(value)
    elif isinstance(value, str):
        yield value


def _is_list_of_str(value: Any, *, allow_empty: bool = True) -> TypeGuard[list[str]]:
    ok = isinstance(value, list) and all(isinstance(i, str) and i for i in value)
    return bool(ok and (allow_empty or value))


def _check_enum_list(
    cid: str, entry: dict[str, Any], key: str, allowed: tuple[str, ...], out: list[str]
) -> None:
    value = entry[key]
    if not _is_list_of_str(value) or not value:
        out.append(f"{cid}: {key} must be a non-empty list")
        return
    for item in value:
        if item not in allowed:
            out.append(f"{cid}: {key} entry {item!r} is not one of {list(allowed)}")


def _check_text(cid: str, entry: dict[str, Any], key: str, out: list[str]) -> None:
    if not isinstance(entry[key], str) or not entry[key].strip():
        out.append(f"{cid}: {key} must be a non-empty string")


def _check_choice(
    cid: str, entry: dict[str, Any], key: str, allowed: tuple[str, ...], out: list[str]
) -> None:
    if entry[key] not in allowed:
        out.append(f"{cid}: {key} must be one of {list(allowed)}")


def _check_org(cid: str, entry: dict[str, Any], env: Env, out: list[str]) -> None:
    org = entry["org"]
    if not isinstance(org, dict) or sorted(org) != sorted(ORG_KEYS):
        out.append(f"{cid}: org must be a mapping of exactly {list(ORG_KEYS)}")
        return
    for key in ORG_KEYS:
        if not _is_list_of_str(org[key]):
            out.append(f"{cid}: org.{key} must be a list of ids")
        elif env.org_ids is not None:
            out.extend(
                f"{cid}: org id {item} is not in the org plan export"
                for item in org[key]
                if item not in env.org_ids
            )


def _check_globs(cid: str, entry: dict[str, Any], env: Env, out: list[str]) -> None:
    globs = entry["globs"]
    if not _is_list_of_str(globs, allow_empty=False):
        out.append(f"{cid}: globs must be a non-empty list of globs")
        return
    for glob in globs:
        try:
            pattern = glob_regex(glob)
        except ValueError as error:
            out.append(f"{cid}: glob {glob!r}: {error}")
            continue
        _check_glob_reach(cid, glob, pattern, env, out)
    _check_tentative(cid, entry, out)


def _check_tentative(cid: str, entry: dict[str, Any], out: list[str]) -> None:
    """``tentative_globs`` lists best-reading globs (R-27), each one of ``globs``."""
    if "tentative_globs" not in entry:
        return
    tentative = entry["tentative_globs"]
    if not _is_list_of_str(tentative, allow_empty=False):
        out.append(f"{cid}: tentative_globs must be a non-empty list of globs")
        return
    out.extend(
        f"{cid}: tentative glob {glob!r} is not one of globs"
        for glob in tentative
        if glob not in entry["globs"]
    )


def _check_glob_reach(
    cid: str, glob: str, pattern: re.Pattern[str], env: Env, out: list[str]
) -> None:
    if env.layout is not None and not any(pattern.fullmatch(p) for p in env.layout):
        out.append(f"{cid}: glob {glob!r} matches nothing in the layout")
    paths = (*(env.layout or ()), *env.non_component_literals)
    for path in paths:
        if pattern.fullmatch(path) and any(
            n.fullmatch(path) for n in env.non_component
        ):
            out.append(f"{cid}: glob {glob!r} matches the non-component path {path!r}")
            return


def _check_kinds(cid: str, entry: dict[str, Any], env: Env, out: list[str]) -> None:
    if not _is_list_of_str(entry["kinds"]):
        out.append(f"{cid}: kinds must be a list of kinds")
        return
    out.extend(
        f"{cid}: kind {kind} is not listed by any crd family: no schema"
        for kind in entry["kinds"]
        if kind not in env.kinds
    )
    if not _is_list_of_str(entry["addons"]):
        out.append(f"{cid}: addons must be a list of versions.yaml keys")


def _check_skill(cid: str, entry: dict[str, Any], env: Env, out: list[str]) -> None:
    skill = entry["owning_skill"]
    if not isinstance(skill, str) or not skill:
        out.append(f"{cid}: owning_skill must be one skill folder name")
    elif skill not in env.roster:
        out.append(f"{cid}: owning_skill {skill} is not in the manifest roster")
    elif env.require_skills and not (env.skills_dir / skill).is_dir():
        out.append(f"{cid}: owning_skill folder {skill} is missing")


def _check_proofs(cid: str, entry: dict[str, Any], out: list[str]) -> None:
    proof = entry["proof"]
    if not _is_list_of_str(proof, allow_empty=False):
        out.append(f"{cid}: proof must be a non-empty list")
    else:
        for name in proof:
            out.extend(_unknown_proofs(cid, "proof", name))
    drills = entry["drills"]
    if not _is_list_of_str(drills):
        out.append(f"{cid}: drills must be a list of drill names")
        return
    for name in drills:
        if name not in DRILL_NAMES:
            out.append(f"{cid}: drill {name!r} is not a drill of the profile")


def _unknown_proofs(cid: str, key: str, name: str) -> list[str]:
    """Findings for each token of a proof name outside the closed set."""
    tokens = name.split()
    if not tokens:
        return [f"{cid}: {key} entry is empty"]
    return [
        f"{cid}: {key} {token!r} is not in the closed proof set"
        for token in tokens
        if token not in PROOFS
    ]


def _need_problem(value: Any) -> str | None:
    """Explain why one need value is invalid, or return None."""
    if value in ("Y", "H"):
        return None
    if isinstance(value, dict) and value.get("value") == "-":
        reason = value.get("reason")
        ok = set(value) == {"value", "reason"} and isinstance(reason, str)
        return None if ok and reason.strip() else "a '-' need needs a reason"
    return "must be Y, H or a mapping of value '-' and a reason"


def _check_needs(cid: str, entry: dict[str, Any], out: list[str]) -> None:
    needs = entry["needs"]
    if not isinstance(needs, dict) or sorted(needs) != sorted(NEEDS):
        out.append(f"{cid}: needs must be a mapping of exactly {list(NEEDS)}")
        return
    for need in NEEDS:
        problem = _need_problem(needs[need])
        if problem:
            out.append(f"{cid}: needs.{need} {problem}")
    _check_owners(cid, needs, entry["apply_owner"], out)


def _check_owners(cid: str, needs: dict[str, Any], owners: Any, out: list[str]) -> None:
    if not isinstance(owners, dict):
        out.append(f"{cid}: apply_owner must be a mapping of need to owner")
        return
    for need in NEEDS:
        if needs[need] == "H" and need not in owners:
            out.append(f"{cid}: needs.{need} is H without an apply_owner")
    for need, owner in owners.items():
        if need not in NEEDS or needs.get(need) != "H":
            out.append(f"{cid}: apply_owner.{need} is not for an H need")
        elif owner not in APPLY_OWNERS:
            out.append(f"{cid}: apply_owner.{need} {owner!r} is not an apply owner")


def _check_steps(cid: str, entry: dict[str, Any], out: list[str]) -> None:
    steps = entry["human_steps"]
    if not isinstance(steps, list):
        out.append(f"{cid}: human_steps must be a list")
        return
    for step in steps:
        ok = isinstance(step, dict) and sorted(step) == ["id", "owner"]
        if not ok or not step["id"] or step["owner"] not in APPLY_OWNERS:
            out.append(f"{cid}: human_steps entry needs an id and an apply owner")


def _check_spike(cid: str, entry: dict[str, Any], out: list[str]) -> None:
    spike = entry["after_spike"]
    if spike is not None and not isinstance(spike, str):
        out.append(f"{cid}: after_spike must be a decision record id or empty")
    elif entry["state"] == "after-spike" and not spike:
        out.append(f"{cid}: state after-spike needs an after_spike decision record id")


def _check_keys(cid: str, entry: dict[str, Any], out: list[str]) -> bool:
    """Check the key set and the id shape; True when every key is there."""
    extra = sorted(set(entry) - set(ENTRY_KEYS) - set(OPTIONAL_KEYS))
    missing = [key for key in ENTRY_KEYS if key not in entry]
    out.extend(f"{cid}: unknown key {key}" for key in extra)
    out.extend(f"{cid}: missing key {key}" for key in missing)
    if cid.startswith("entry"):
        out.append(f"{cid}: id must look like C-01")
    return not missing


def _check_entry(index: int, entry: Any, env: Env, out: list[str]) -> str | None:
    """Check one entry; return its id when it has one."""
    if not isinstance(entry, dict):
        out.append(f"entry {index}: must be a mapping")
        return None
    raw = entry.get("id")
    cid = raw if isinstance(raw, str) and _ID.fullmatch(raw) else f"entry {index}"
    if _check_keys(cid, entry, out):
        _check_fields(cid, entry, env, out)
    out.extend(
        f"{cid}: version-shaped literal {text!r}"
        for text in _strings(entry)
        if _VERSION.search(text)
    )
    return None if cid.startswith("entry") else cid


def _check_fields(cid: str, entry: dict[str, Any], env: Env, out: list[str]) -> None:
    for key in ("name", "owner_repo", "version_source"):
        _check_text(cid, entry, key, out)
    _check_choice(cid, entry, "layer", LAYERS, out)
    _check_choice(cid, entry, "state", STATES, out)
    _check_choice(cid, entry, "data_state", DATA_STATES, out)
    _check_enum_list(cid, entry, "delivery", DELIVERY, out)
    _check_enum_list(cid, entry, "phase", PHASES, out)
    _check_org(cid, entry, env, out)
    _check_globs(cid, entry, env, out)
    _check_kinds(cid, entry, env, out)
    _check_skill(cid, entry, env, out)
    _check_proofs(cid, entry, out)
    _check_needs(cid, entry, out)
    _check_steps(cid, entry, out)
    _check_spike(cid, entry, out)


def _check_ids(ids: list[str], out: list[str]) -> None:
    wanted = [f"C-{n:02d}" for n in range(1, COMPONENT_COUNT + 1)]
    out.extend(
        f"{cid}: duplicate id" for cid in sorted({i for i in ids if ids.count(i) > 1})
    )
    out.extend(f"{cid}: missing component" for cid in wanted if cid not in ids)
    out.extend(f"{cid}: extra component" for cid in sorted(set(ids) - set(wanted)))


def _family_kinds(families: Any, out: list[str]) -> frozenset[str]:
    """Check ``crd_families`` and return every kind that a family lists."""
    kinds: set[str] = set()
    if not isinstance(families, list):
        out.append("crd_families: must be a list")
        return frozenset()
    for index, family in enumerate(families):
        ok = isinstance(family, dict) and {"name", "kinds"} <= set(family)
        ok = ok and set(family) <= {"name", "group", "kinds"}
        if not ok or not _is_list_of_str(family["kinds"]) or not family["name"]:
            out.append(
                f"crd_families[{index}]: needs name, kinds and an optional group"
            )
        else:
            kinds.update(family["kinds"])
    return frozenset(kinds)


def _non_component(globs: Any, out: list[str]) -> tuple[re.Pattern[str], ...]:
    if not _is_list_of_str(globs):
        out.append("non_component_globs: must be a list of globs")
        return ()
    patterns: list[re.Pattern[str]] = []
    for glob in globs:
        try:
            patterns.append(glob_regex(glob))
        except ValueError as error:
            out.append(f"non_component_globs: {glob!r}: {error}")
    return tuple(patterns)


def _literals(globs: Any) -> tuple[str, ...]:
    if not isinstance(globs, list):
        return ()
    return tuple(g for g in globs if isinstance(g, str))


def _check_top(data: dict[str, Any], out: list[str]) -> None:
    unknown = sorted(set(data) - set(TOP_KEYS) - set(OPTIONAL_TOP_KEYS))
    out.extend(f"catalog: unknown key {key}" for key in unknown)
    if "degrade_notes" in data and not (
        _is_list_of_str(data["degrade_notes"])
        and all(note.strip() for note in data["degrade_notes"])
    ):
        out.append("catalog: degrade_notes must be a list of non-empty notes")
    out.extend(f"catalog: missing key {key}" for key in TOP_KEYS if key not in data)
    if data.get("catalog_version") != CATALOG_VERSION:
        out.append(f"catalog: catalog_version must be {CATALOG_VERSION}")


def validate_catalog(data: Any, env: Env) -> tuple[list[str], int, int]:
    """Return the findings, the component count and the layer count."""
    out: list[str] = []
    if not isinstance(data, dict):
        return ["catalog: must be a mapping"], 0, 0
    _check_top(data, out)
    components = data.get("components")
    if not isinstance(components, list):
        return [*out, "catalog: components must be a list"], 0, 0
    env = env._replace(
        kinds=_family_kinds(data.get("crd_families"), out),
        non_component=_non_component(data.get("non_component_globs"), out),
        non_component_literals=_literals(data.get("non_component_globs")),
    )
    ids = [_check_entry(i, entry, env, out) for i, entry in enumerate(components)]
    _check_ids([cid for cid in ids if cid], out)
    layers = {
        c["layer"]
        for c in components
        if isinstance(c, dict) and isinstance(c.get("layer"), str)
    } & set(LAYERS)
    return out, len(components), len(layers)


def _read_text(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def _roster(manifest: str) -> frozenset[str]:
    data = json.loads(_read_text(manifest))
    names = {
        item["path"].split("/")[1]
        for item in data["additions"]
        if item["kind"] == "skill"
    }
    return frozenset(names)


def _lines(path: str) -> tuple[str, ...]:
    rows = (line.strip() for line in _read_text(path).splitlines())
    return tuple(row for row in rows if row and not row.startswith("#"))


def _org_ids(path: str) -> frozenset[str]:
    return frozenset(t for t in re.split(r"[\s,]+", "\n".join(_lines(path))) if t)


def _load_catalog(path: str) -> Any:
    return miniyaml.loads(_read_text(path))


def _usage_error(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


def _env(args: argparse.Namespace) -> Env:
    return Env(
        roster=_roster(args.manifest),
        skills_dir=Path(args.skills_dir),
        require_skills=args.require_skills,
        layout=_lines(args.layout) if args.layout else None,
        org_ids=_org_ids(args.org_export) if args.org_export else None,
        kinds=frozenset(),
        non_component=(),
        non_component_literals=(),
    )


def _cmd_validate(args: argparse.Namespace) -> int:
    if args.path is not None:
        if args.catalog != str(CATALOG) and args.catalog != args.path:
            return _usage_error("give the catalog once, as a path or as --catalog")
        args.catalog = args.path
    try:
        env = _env(args)
        text = _read_text(args.catalog)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        return _usage_error(f"cannot read an input: {error}")
    try:
        data = miniyaml.loads(text)
    except miniyaml.YamlError as error:
        print(f"INVALID: catalog: {error}", file=sys.stderr)
        return 1
    findings, count, layers = validate_catalog(data, env)
    if findings:
        print("\n".join(findings), file=sys.stderr)
        print(f"INVALID: {len(findings)} findings", file=sys.stderr)
        return 1
    print(f"VALID: {count} components, {layers} layers")
    return 0


def _family_groups(path: str) -> dict[str, set[str]]:
    """Return the kinds of each group that a ``crd_families`` entry lists."""
    families = _load_catalog(path)["crd_families"]
    problems: list[str] = []
    if not _family_kinds(families, problems) or problems:
        raise ValueError(
            "crd_families must be a non-empty list of valid families"
            + (f": {problems[0]}" if problems else "")
        )
    groups: dict[str, set[str]] = {}
    for family in families:
        groups.setdefault(family.get("group", ""), set()).update(family["kinds"])
    return groups


BUILTIN_K8S_GROUPS = frozenset(
    {
        "admissionregistration.k8s.io",
        "apiextensions.k8s.io",
        "apiregistration.k8s.io",
        "authentication.k8s.io",
        "authorization.k8s.io",
        "certificates.k8s.io",
        "coordination.k8s.io",
        "discovery.k8s.io",
        "events.k8s.io",
        "flowcontrol.apiserver.k8s.io",
        "internal.apiserver.k8s.io",
        "networking.k8s.io",
        "node.k8s.io",
        "rbac.authorization.k8s.io",
        "resource.k8s.io",
        "scheduling.k8s.io",
        "storage.k8s.io",
        "storagemigration.k8s.io",
    }
)


def _is_core_group(group: str) -> bool:
    """Return True for a built-in API group, which no CRD schema is needed for."""
    return "." not in group or group in BUILTIN_K8S_GROUPS


def _schema_gaps(
    docs: list[Any], groups: dict[str, set[str]], schema_dir: Path
) -> tuple[list[str], int]:
    """Return the ``not run`` lines of documents with no schema file, and the count."""
    gaps: list[str] = []
    covered = 0
    for doc in docs:
        api = doc.get("apiVersion") if isinstance(doc, dict) else None
        kind = doc.get("kind") if isinstance(doc, dict) else None
        group, _, version = str(api).rpartition("/")
        if not isinstance(kind, str):
            continue
        if kind not in groups.get(group, ()):
            if not _is_core_group(group):
                gaps.append(
                    f"not run (unsupported input): {kind} {api} "
                    "belongs to no crd_families entry"
                )
            continue
        if (schema_dir / group / f"{kind.lower()}_{version}.json").is_file():
            covered += 1
        else:
            gaps.append(
                f"not run (unsupported input): {kind} {api} "
                f"has no schema in {schema_dir}"
            )
    return gaps, covered


def _cmd_schemas(args: argparse.Namespace) -> int:
    try:
        groups = _family_groups(args.catalog)
        docs = [
            doc for path in args.files for doc in miniyaml.loads_all(_read_text(path))
        ]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return _usage_error(f"cannot read an input: {error}")
    gaps, covered = _schema_gaps(docs, groups, Path(args.schema_dir))
    if not gaps and not covered:
        gaps.append(
            "not run (unsupported input): no document of a crd_families kind "
            "in the input"
        )
    if gaps:
        print("\n".join(gaps), file=sys.stderr)
        return 1
    print(f"SCHEMAS: {covered} documents covered")
    return 0


def _components(path: str) -> list[dict[str, Any]]:
    data = _load_catalog(path)
    rows = data["components"]
    if not all(
        isinstance(row, dict) and isinstance(row.get("id"), str) for row in rows
    ):
        raise TypeError("components must be mappings with an id")
    return rows


def _cmd_show(args: argparse.Namespace) -> int:
    try:
        rows = _components(args.catalog)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return _usage_error(f"cannot read the catalog: {error}")
    for row in rows:
        if row["id"] == args.component:
            print(miniyaml.dumps(row), end="")
            return 0
    print(f"unknown component {args.component}", file=sys.stderr)
    return 1


def _skill_description(skills_dir: Path, skill: str) -> str:
    """Read the frontmatter description of a skill, or the fallback sentence."""
    try:
        match = _FRONT.match(_read_text(skills_dir / skill / "SKILL.md"))
        head = miniyaml.loads(match.group(1)) if match else {}
        text = head["description"]
    except (OSError, ValueError, KeyError, TypeError):
        return FALLBACK_DESCRIPTION
    return text if isinstance(text, str) and text.strip() else FALLBACK_DESCRIPTION


def _cmd_guide_rows(args: argparse.Namespace) -> int:
    try:
        rows = _components(args.catalog)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return _usage_error(f"cannot read the catalog: {error}")
    owned: dict[str, list[str]] = {}
    for row in rows:
        owned.setdefault(str(row.get("owning_skill")), []).append(row["id"])
    skills_dir = Path(args.skills_dir)
    missing = sorted(s for s in owned if not (skills_dir / s).is_dir())
    if missing:
        return _usage_error(
            f"owning skill folder missing under --skills-dir: {missing}"
        )
    for skill in sorted(owned):
        text = _skill_description(skills_dir, skill)
        ids = ", ".join(sorted(owned[skill]))
        print(f"- [{skill}]({skill}/SKILL.md) — {text} Components: {ids}.")
    return 0


# --- select and budget (Story 8.7) ---------------------------------------------------

VERSIONS_PATH = "platform/versions.yaml"
PINS_COMPONENT = "C-17"
MAINTAINER = "maintainer"
DEFAULT_MAX_QA_MINUTES = 150
GATE_GROUP_MINUTES = 15
R5_MINUTES = 25
R6_MINUTES = 25
DRILL_EVIDENCE_MINUTES = 2
FIXED_MINUTES = {
    "G1-G8": GATE_GROUP_MINUTES,
    "R1": 20,
    "R2": 15,
    "RS": 15,
    "R3": 30,
    "R4": 5,
    "R7": 12,
    "R5-cluster": 40,
}
WORST_CASE_MINUTES = (
    sum(FIXED_MINUTES.values()) + R5_MINUTES + R6_MINUTES + DRILL_EVIDENCE_MINUTES
)
GIT_TIMEOUT_SECONDS = 60
_GATE = re.compile(r"G[1-8](?:-[a-z]+)?")
_RANGE_SIDE = r"[\w/~^@{}](?:[\w/~^@{}-]|\.(?!\.))*"
_RANGE = re.compile(rf"({_RANGE_SIDE})\.\.({_RANGE_SIDE})")
_ACCEPTED = re.compile(r"^\s*Status:\s*accepted\s*$", re.I | re.M)


class Profile(NamedTuple):
    """The parts of the project profile that ``select`` and ``budget`` read."""

    decisions: tuple[str, ...]
    allow: tuple[str, ...]
    max_minutes: int | None


class Selectable(NamedTuple):
    """The catalog rows with their compiled globs and the allow list."""

    rows: list[dict[str, Any]]
    patterns: list[list[re.Pattern[str]]]
    allow: list[re.Pattern[str]]
    index: dict[str, int]


def _mapping(data: Any, key: str) -> dict[str, Any]:
    node = data.get(key, {})
    if not isinstance(node, dict):
        raise TypeError(f"{key} must be a mapping")
    return node


def _text_list(node: dict[str, Any], key: str) -> tuple[str, ...]:
    value = node.get(key, [])
    if not _is_list_of_str(value):
        raise TypeError(f"{key} must be a list of text entries")
    return tuple(value)


def _read_profile(path: str | None) -> Profile:
    if path is None:
        return Profile((), (), None)
    data = miniyaml.loads(_read_text(path))
    if not isinstance(data, dict):
        raise TypeError("the profile must be a mapping")
    components = _mapping(data, "components")
    minutes = _mapping(data, "quality").get("max_qa_minutes")
    if minutes is not None and (
        isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 1
    ):
        raise TypeError("quality.max_qa_minutes must be a positive integer")
    return Profile(
        _text_list(components, "decisions"),
        _text_list(components, "non_component_globs"),
        minutes,
    )


def _selectable(catalog: str, extra_allow: tuple[str, ...]) -> Selectable:
    data = _load_catalog(catalog)
    rows = _components(catalog)
    patterns = [[glob_regex(glob) for glob in row["globs"]] for row in rows]
    allow = [
        glob_regex(g) for g in (*_literals(data["non_component_globs"]), *extra_allow)
    ]
    index = {row["id"]: i for i, row in enumerate(rows)}
    return Selectable(rows, patterns, allow, index)


def _split(text: str | None) -> list[str]:
    return [item.strip() for item in (text or "").split(",") if item.strip()]


def _ids(text: str | None, known: dict[str, int] | set[str], label: str) -> list[str]:
    """Split a comma separated id list; an id outside the catalog is a usage error."""
    ids = _split(text)
    unknown = sorted(set(ids) - set(known))
    if unknown:
        raise ValueError(f"unknown component in {label}: {', '.join(unknown)}")
    return ids


def _git_run(root: str, args: list[str]) -> subprocess.CompletedProcess[bytes]:
    git = shutil.which("git")
    if git is None:
        raise OSError("git is not installed")
    return subprocess.run(  # nosec B603
        [git, "-C", root, *args],
        capture_output=True,
        check=False,
        timeout=GIT_TIMEOUT_SECONDS,
    )


def _diff_sides(spec: str) -> tuple[str, str]:
    match = _RANGE.fullmatch(spec)
    if match is None:
        raise ValueError("--diff must look like BASE..HEAD")
    return match.group(1), match.group(2)


def _diff_paths(root: str, base: str, head: str) -> list[str]:
    """List the changed paths; a rename is a delete plus an add, so no path is lost."""
    done = _git_run(
        root, ["diff", "--name-only", "-z", "--no-renames", f"{base}..{head}", "--"]
    )
    if done.returncode != 0:
        raise ValueError(
            f"git diff failed: {done.stderr.decode(errors='replace').strip()}"
        )
    return sorted(p for p in done.stdout.decode().split("\0") if p)


def _git_versions(root: str, rev: str) -> str:
    """Read ``platform/versions.yaml`` at a ref; a missing file reads as empty."""
    done = _git_run(root, ["show", f"{rev}:{VERSIONS_PATH}"])
    return done.stdout.decode() if done.returncode == 0 else ""


def _leaves(
    node: Any, prefix: tuple[str, ...]
) -> Iterator[tuple[tuple[str, ...], Any]]:
    if isinstance(node, dict):
        for key, child in node.items():
            yield from _leaves(child, (*prefix, str(key)))
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from _leaves(child, (*prefix, str(index)))
    else:
        yield prefix, node


def _pin_map(text: str) -> dict[tuple[str, ...], Any]:
    return {key: value for key, value in _leaves(miniyaml.loads(text), ()) if key}


def _pin_changes(base: str, head: str) -> list[tuple[str, ...]]:
    """Return the key paths of ``versions.yaml`` that differ, added or removed."""
    old, new = _pin_map(base), _pin_map(head)
    missing = object()
    return sorted(
        key
        for key in old.keys() | new.keys()
        if old.get(key, missing) != new.get(key, missing)
    )


class Hit(NamedTuple):
    """Why one component is selected."""

    paths: set[str]
    pins: set[str]
    hinted: bool


def _owners(box: Selectable, path: str) -> list[int]:
    return [
        i for i, pats in enumerate(box.patterns) if any(p.fullmatch(path) for p in pats)
    ]


def _classify(
    box: Selectable, paths: list[str]
) -> tuple[dict[int, set[str]], list[str]]:
    """Map each owned path to its components; return the paths no one owns."""
    owned: dict[int, set[str]] = {}
    unowned: list[str] = []
    for path in paths:
        owners = _owners(box, path)
        for index in owners:
            owned.setdefault(index, set()).add(path)
        if not owners and not any(p.fullmatch(path) for p in box.allow):
            unowned.append(path)
    return owned, sorted(unowned)


def _pin_keys(base: str, head: str) -> set[str]:
    """Top-level keys of ``versions.yaml`` that changed (the add-on names)."""
    return {key[0] for key in _pin_changes(base, head)}


def _pin_hits(box: Selectable, keys: set[str]) -> dict[int, set[str]]:
    """Components of the changed pins, plus the owner of the pin file."""
    if not keys:
        return {}
    hits = {
        i: keys & set(row["addons"])
        for i, row in enumerate(box.rows)
        if keys & set(row["addons"])
    }
    hits.setdefault(box.index[PINS_COMPONENT], set())
    return hits


def _records_accepted(root: Path, records: list[str], spike: str) -> bool:
    """Return whether a decision record file named for the spike says it is accepted."""
    named = re.compile(rf"{re.escape(spike)}(?:[-_ .].*)?")
    for rel in records:
        path = (root / rel).resolve()
        if not named.fullmatch(Path(rel).name) or not path.is_relative_to(
            root.resolve()
        ):
            continue
        try:
            if _ACCEPTED.search(path.read_text(encoding="utf-8")):
                return True
        except (OSError, UnicodeDecodeError):
            continue
    return False


def _blocked(
    row: dict[str, Any], root: Path, records: list[str], independent: list[str]
) -> dict[str, str] | None:
    spike = row["after_spike"]
    if row["state"] != "after-spike" or not spike or row["id"] in independent:
        return None
    if _records_accepted(root, records, spike):
        return None
    return {"owner": MAINTAINER, "spike": spike}


def _applicable(needs: dict[str, Any]) -> dict[str, str]:
    return {need: value for need, value in sorted(needs.items()) if value in ("Y", "H")}


def _describe(
    row: dict[str, Any], hit: Hit, blocked: dict[str, str] | None
) -> dict[str, Any]:
    steps = sorted(row["human_steps"], key=lambda step: (step["id"], step["owner"]))
    return {
        "id": row["id"],
        "name": row["name"],
        "owning_skill": row["owning_skill"],
        "source": "hint" if hit.hinted else "diff",
        "paths": sorted(hit.paths),
        "pins": sorted(hit.pins),
        "addons": sorted(row["addons"]),
        "needs": _applicable(row["needs"]),
        "apply_owners": dict(sorted(row["apply_owner"].items())),
        "proof": sorted(row["proof"]),
        "drills": sorted(row["drills"]),
        "human_steps": steps,
        "state": row["state"],
        "after_spike": row["after_spike"] or "",
        "blocked_by_spike": blocked,
    }


def _merge_hits(
    owned: dict[int, set[str]], pinned: dict[int, set[str]], hints: list[int]
) -> dict[int, Hit]:
    hits = {i: Hit(set(p), set(), False) for i, p in owned.items()}
    for index, pins in pinned.items():
        old = hits.get(index, Hit(set(), set(), False))
        hits[index] = Hit(old.paths, old.pins | pins, False)
    for index in hints:
        hits.setdefault(index, Hit(set(), set(), True))
    return hits


def _phase_active(row: dict[str, Any], phase: str) -> bool:
    return min(PHASES.index(p) for p in row["phase"]) <= PHASES.index(phase)


def _build_selection(
    box: Selectable,
    hits: dict[int, Hit],
    args: argparse.Namespace,
    records: list[str],
) -> list[dict[str, Any]]:
    root = Path(args.root)
    independent = _ids(args.independent, box.index, "--independent")
    out = []
    for index in sorted(hits, key=lambda i: box.rows[i]["id"]):
        row = box.rows[index]
        item = _describe(row, hits[index], _blocked(row, root, records, independent))
        if args.phase:
            item["phase_active"] = _phase_active(row, args.phase)
        out.append(item)
    return out


def _pin_texts(args: argparse.Namespace, paths: list[str]) -> tuple[str, str] | None:
    """Return the base and head ``versions.yaml`` texts when the change carries them."""
    if args.diff:
        if VERSIONS_PATH not in paths:
            return None
        base, head = _diff_sides(args.diff)
        return _git_versions(args.root, base), _git_versions(args.root, head)
    if bool(args.base_versions) != bool(args.head_versions):
        raise ValueError("give --base-versions and --head-versions together")
    if args.base_versions:
        return _read_text(args.base_versions), _read_text(args.head_versions)
    if VERSIONS_PATH in paths:
        raise ValueError(
            f"{VERSIONS_PATH} is in the changes: "
            "give --base-versions and --head-versions"
        )
    return None


def _changed_list(args: argparse.Namespace) -> list[str]:
    if args.diff:
        return _diff_paths(args.root, *_diff_sides(args.diff))
    return sorted(set(_lines(args.changes)))


def _run_select(args: argparse.Namespace) -> dict[str, Any]:
    if args.phase and args.phase not in PHASES:
        raise ValueError(f"--phase must be one of {list(PHASES)}")
    profile = _read_profile(args.profile)
    box = _selectable(args.catalog, profile.allow)
    hints = _ids(args.hints, box.index, "--hints")
    paths = _changed_list(args)
    owned, unowned = _classify(box, paths)
    texts = _pin_texts(args, paths)
    keys = _pin_keys(*texts) if texts else set()
    pinned = _pin_hits(box, keys)
    owned_keys = {addon for row in box.rows for addon in row["addons"]}
    hits = _merge_hits(owned, pinned, [box.index[h] for h in hints])
    records = [*profile.decisions, *_split(args.decisions)]
    components = _build_selection(box, hits, args, records)
    return {
        "components": components,
        "hints": sorted(set(hints)),
        "note": "" if components else "no component",
        "phase": args.phase or "",
        "pins_changed": sorted(keys),
        "unowned": unowned,
        "unowned_pins": sorted(keys - owned_keys),
    }


def _cmd_select(args: argparse.Namespace) -> int:
    try:
        result = _run_select(args)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as error:
        return _usage_error(f"cannot select: {error}")
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["unowned"]:
        print(f"unowned paths: {', '.join(result['unowned'])}", file=sys.stderr)
        return 1
    return 0


class Tally(NamedTuple):
    """What the selected proofs ask for: once-only rows, add-ons, drills, R6 count."""

    fixed: set[str]
    addons: set[str]
    drills: set[str]
    r6: int


def _touched_addons(item: dict[str, Any]) -> set[str]:
    """Add-ons one selected component makes R5 run for (one add-on per change, FR-45).

    The changed pins decide when the change carries any; a component picked by a path
    or a hint counts once. The pin file's owner adds none when only that file changed.
    """
    pins = set(item.get("pins") or [])
    paths = set(item.get("paths") or [])
    if pins:
        return pins
    pin_file_only = paths <= {VERSIONS_PATH} and (paths or item.get("source") == "diff")
    if item["id"] == PINS_COMPONENT and pin_file_only:
        return set()
    return {item["id"]}


def _tally(components: list[dict[str, Any]]) -> Tally:
    fixed: set[str] = set()
    addons: set[str] = set()
    drills: set[str] = set()
    r6 = 0
    for item in components:
        for entry in item["proof"]:
            tokens = set(entry.split())
            fixed |= tokens & FIXED_MINUTES.keys()
            fixed |= {"G1-G8"} if any(_GATE.fullmatch(t) for t in tokens) else set()
            drills |= {entry} if "DE" in tokens else set()
            addons |= _touched_addons(item) if "R5" in tokens else set()
            r6 += "R6" in tokens
    return Tally(fixed, addons, drills, r6)


def _proof_minutes(components: list[dict[str, Any]]) -> dict[str, int]:
    """Sum the QA minutes of the selected proofs, keyed by proof."""
    tally = _tally(components)
    table = {key: FIXED_MINUTES[key] for key in tally.fixed}
    table["R5"] = R5_MINUTES * len(tally.addons)
    table["R6"] = R6_MINUTES * tally.r6
    table["DE"] = DRILL_EVIDENCE_MINUTES * len(tally.drills)
    return {key: minutes for key, minutes in sorted(table.items()) if minutes}


def _selected_components(data: Any) -> list[dict[str, Any]]:
    components = data["components"]
    ok = isinstance(components, list) and all(
        isinstance(item, dict)
        and isinstance(item.get("id"), str)
        and _is_list_of_str(item.get("proof"))
        and _is_list_of_str(item.get("addons", []))
        for item in components
    )
    if not ok:
        raise TypeError("components must be mappings with an id and a proof list")
    return [{"addons": [], **item} for item in components]


def _run_budget(args: argparse.Namespace) -> dict[str, Any]:
    components = _selected_components(json.loads(_read_text(args.selection)))
    limit = args.max_minutes
    if limit is None:
        limit = _read_profile(args.profile).max_minutes or DEFAULT_MAX_QA_MINUTES
    by_proof = _proof_minutes(components)
    total = sum(by_proof.values())
    return {
        "breakdown": by_proof,
        "max_minutes": limit,
        "minutes": total,
        "within": total <= limit,
    }


def _cmd_budget(args: argparse.Namespace) -> int:
    try:
        result = _run_budget(args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return _usage_error(f"cannot read the selection: {error}")
    if not result["within"]:
        result["instruction"] = "split the pull request so each part fits the QA budget"
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["within"]:
        print(
            f"over the cap of {result['max_minutes']} minutes: split the pull request",
            file=sys.stderr,
        )
        return 1
    return 0


def _positive_int(text: str) -> int:
    """An argparse type: an integer of 1 or more (a usage error, exit 2, otherwise)."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an integer") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _add_select_parsers(commands: Any) -> None:
    select = commands.add_parser("select", help="map a change to components")
    source = select.add_mutually_exclusive_group(required=True)
    source.add_argument("--diff", help="a git range BASE..HEAD")
    source.add_argument("--changes", help="file of changed paths, one per line")
    select.add_argument("--catalog", default=str(CATALOG))
    select.add_argument("--hints", help="comma separated component ids to add")
    select.add_argument(
        "--independent", help="ids of components the choice never touches"
    )
    select.add_argument("--phase", help="phase marker P0 to P4")
    select.add_argument("--profile", help="the project profile")
    select.add_argument("--decisions", help="comma separated decision record paths")
    select.add_argument("--root", default=".", help="the repository root")
    select.add_argument("--base-versions", help="base platform/versions.yaml")
    select.add_argument("--head-versions", help="head platform/versions.yaml")
    select.set_defaults(func=_cmd_select)
    budget = commands.add_parser("budget", help="sum the QA minutes of a selection")
    budget.add_argument("--selection", required=True, help="the select output")
    budget.add_argument("--profile", help="the project profile")
    budget.add_argument(
        "--max-minutes", type=_positive_int, help="the cap, default the profile"
    )
    budget.set_defaults(func=_cmd_budget)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="The infrastructure component catalog."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="validate the catalog")
    check.add_argument("path", nargs="?", help="the catalog, same as --catalog")
    check.add_argument("--catalog", default=str(CATALOG))
    check.add_argument("--manifest", default=str(MANIFEST))
    check.add_argument("--skills-dir", default=str(SKILLS))
    check.add_argument("--require-skills", action="store_true")
    check.add_argument("--layout", help="file of repository paths, one per line")
    check.add_argument("--org-export", help="file of org plan ids")
    check.set_defaults(func=_cmd_validate)
    show = commands.add_parser("show", help="print the fields of one component")
    show.add_argument("component", help="a component id such as C-08")
    show.add_argument("--catalog", default=str(CATALOG))
    show.set_defaults(func=_cmd_show)
    rows = commands.add_parser("guide-rows", help="print the decision guide rows")
    rows.add_argument("--catalog", default=str(CATALOG))
    rows.add_argument("--skills-dir", default=str(SKILLS))
    rows.set_defaults(func=_cmd_guide_rows)
    schemas = commands.add_parser("schemas", help="check manifests for CRD schemas")
    schemas.add_argument("files", nargs="+", help="rendered manifest files")
    schemas.add_argument("--schema-dir", default=str(SCHEMA_DIR))
    schemas.add_argument("--catalog", default=str(CATALOG))
    schemas.set_defaults(func=_cmd_schemas)
    _add_select_parsers(commands)
    return parser


# Public names of the helpers that the other scripts of the plugin share.
components = _components
diff_sides = _diff_sides
diff_paths = _diff_paths
lines = _lines
selectable = _selectable
classify = _classify


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
