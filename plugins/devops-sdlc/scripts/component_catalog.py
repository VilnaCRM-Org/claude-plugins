#!/usr/bin/env python3
"""Read and validate the infrastructure component catalog (Story 8.5, ADR-47).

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

``component_catalog.py show C-nn`` prints the catalog fields of one component, no
procedure text. ``component_catalog.py guide-rows`` prints one decision-guide triage
row for each owning skill with its component ids, from the catalog and the skill
folders, never from a literal count.

Exit codes: 0 valid, 1 invalid (a finding, an unknown id), 2 usage or unreadable
input. The module is stdlib only, takes an argument vector and runs no command.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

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


def _is_list_of_str(value: Any, *, allow_empty: bool = True) -> bool:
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
    tentative = entry.get("tentative_globs")
    if tentative is None:
        return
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
        f"{cid}: kind {kind} is not listed by any crd family"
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
    unknown = sorted(set(data) - set(TOP_KEYS))
    out.extend(f"catalog: unknown key {key}" for key in unknown)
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
    layers = {c.get("layer") for c in components if isinstance(c, dict)} & set(LAYERS)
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
    for skill in sorted(owned):
        text = _skill_description(Path(args.skills_dir), skill)
        ids = ", ".join(sorted(owned[skill]))
        print(f"- [{skill}]({skill}/SKILL.md) — {text} Components: {ids}.")
    return 0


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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
