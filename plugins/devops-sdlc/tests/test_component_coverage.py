"""Structural test: every component has one owning skill and a full section (Story 8.8).

The catalog ``contract/component-catalog.yml`` maps each component C-01 to C-37 to one
owning skill. This test keeps the skills and the catalog from drifting apart (FR-42,
FR-43) and checks the statement patterns of FR-47 to FR-52.

Section grammar (architecture, "Skill shell and section grammar")::

    ### C-nn <name>
    N1 (Y): files ...; rule ...; evidence ...
    N3 (-): <reason>
    N9 (Y): ...                       followed by the human-step table
    | Step | Owner role | Evidence |
    Apply owner: N1=ci, N6=human      ("none" when no need is H)
    Proof: G2, R5
    Data entry: data/C-nn.yml         optional

A need line is ``N<k> (Y):``, ``N<k> (H):`` or ``N<k> (-): <reason>``; its text runs to
the next need, ``Apply owner:``, ``Proof:`` or ``Data entry:`` line. An optional data
entry is a restricted-YAML mapping of ``N1`` to ``N10`` to text, relative to the skill
folder; the test appends it to the need line before it checks the statements.

Until Story 8.53 a skill of the roster that is not on disk is skipped by name and a
component whose section is not there yet is reported as pending by id, so each skill
story proves its own sections in its own V1. Story 8.53 set ``REQUIRE_ALL_SECTIONS``.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, NamedTuple

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(PLUGIN / "tests"))

import component_catalog  # noqa: E402
import component_state  # noqa: E402
import miniyaml  # noqa: E402
import secret_shapes  # noqa: E402

CATALOG = PLUGIN / "contract" / "component-catalog.yml"
MANIFEST = PLUGIN / "tests" / "component_manifest.json"
SKILLS = PLUGIN / "skills"

# Story 8.53 (the landing story) set this to True: all sixteen owning skills and a
# section for each of the 37 components must then be on disk.
REQUIRE_ALL_SECTIONS = True
# The sixteen skills that own components: ten new Epic 8 skills and six extended Epic 4
# skills (architecture, "Skill additions").
COMPONENT_SKILLS = (
    "alert-path",
    "cloudflare-edge",
    "cluster-operations",
    "contabo-hosting",
    "edge-gateway",
    "feature-flags",
    "gitops-platform",
    "gitops-promotion",
    "helm-chart-conventions",
    "k3s-cluster",
    "local-stack",
    "messaging-and-cache",
    "observability-stack",
    "postgres-platform",
    "progressive-delivery",
    "supply-chain",
)
NEEDS = tuple(range(1, 11))
ROLES = ("maintainer", "key custodian", "platform owner", "account holder")
GUIDE_MARKER = re.compile(
    r"every (?:skill )?verdict(?: recorded)?, no silent skips", re.I
)
GUIDE_ROW = re.compile(r"^- \[([a-z0-9-]+)\]\(\1/SKILL\.md\)", re.M)

SECTION_HEAD = re.compile(r"^### (C-\d{2}) (\S.*)$")
ANY_HEAD = re.compile(r"^#{1,3} ")
FENCE = re.compile(r"^\s*(```|~~~)")
NEED_LINE = re.compile(r"^\s*(?:[-*]\s+)?N(\d{1,2}) \(([YH-])\):[ \t]*(.*)$")
APPLY_LINE = re.compile(r"^\s*(?:[-*]\s+)?Apply owner:[ \t]*(.*)$")
PROOF_LINE = re.compile(r"^\s*(?:[-*]\s+)?Proof:[ \t]*(.*)$")
DATA_LINE = re.compile(r"^\s*(?:[-*]\s+)?Data entry:[ \t]*(\S.*?)\s*$")
STEP_ID = re.compile(r"H\d+")
DATA_KEY = re.compile(r"N(?:10|[1-9])")
APPLY_PAIR = re.compile(r"\bN(\d{1,2})=([a-z-]+)\b")

PATH = re.compile(
    r"[A-Za-z0-9_.\-*]+/[A-Za-z0-9_./\-*]*"
    r"|\b[\w\-]+\.(?:ya?ml|py|sh|md|json|toml|tf|nft|rules|dsl|conf|cfg)\b"
)
RULE = re.compile(
    r"\b(?:rules?|limits?|must|never|at most|at least|exactly|only|within|reads?)\b",
    re.I,
)
EVIDENCE = re.compile(
    r"\b(?:evidence|proof|gate|drill|artifact|record|promtool)\b|\b(?:G[1-8]|R[1-7]|RS|DE)\b",
    re.I,
)
OWNER_WORDS = {
    "ci": r"\bci\b",
    "argo-cd": r"\bargo[- ]?cd\b",
    "org-app": r"\borg[- ]app\b",
    "human": r"\bhuman\b|" + "|".join(ROLES),
    "local": r"\blocal\b|\bk3d\b",
}
READ_ONLY = re.compile(
    r"\bargo[- ]?cd (?:application )?(?:state|health|status)\b"
    r"|\bkubectl (?:get|describe|logs|top)\b|\bargocd app (?:get|list|diff)\b"
    r"|\brecording rules?\b|\bobserve\.py\b|\bci artifact\b|\bdrill record\b"
    r"|\bpreview artifact\b|\bdns query\b|\bvmagent target\b",
    re.I,
)
WRITE_VERB = re.compile(
    r"\b(?:restart|restarts|delete|patch|scale|drain|cordon|exec|rollback|annotate"
    r"|edit|replace|reboot)\b|\bkubectl (?:apply|create|label|rollout)\b"
    r"|\bargocd app sync\b|\bre-?sync\b",
    re.I,
)
PREVIOUS = re.compile(
    r"\bprevious (?:pin|version|value|major|release)\b|\bbase pin\b", re.I
)
REVERT = re.compile(r"\brevert\b", re.I)
N6_ITEMS = (
    ("what is backed up", r"\b(?:back(?:s|ed)? up|backup|snapshot|archive|export|WAL)"),
    ("where it is kept", r"\b(?:R2|bucket|buckets|object store)\b"),
    ("restore target", r"\brestore target\b|\brestores? (?:to|into|onto)\b"),
)
N6_RULES = {
    "C-03": ((r"\bescrow\b", "the key escrow"),),
    "C-08": ((r"\blocked\b", "the locked copy"),),
    "C-20": ((r"\bcustody\b|\bescrow\b", "the key custody"),),
    "C-26": ((r"\blocked\b", "the locked archive"),),
}
N6_NO_SNAPSHOT = {
    "C-32": (
        (r"\bno (?:volume )?snapshot\b", "the statement of no snapshot"),
        (r"\boutbox\b", "the outbox replay"),
    )
}
NEGATED_BACKUP = re.compile(
    r"\bno backups?\b|\bnot? (?:claim\w* )?(?:a )?backups?\b", re.I
)
BACKUP_CLAIM = re.compile(
    r"\bback(?:s|ed)? up\b|\b(?:daily|weekly|hourly|nightly|scheduled|full) backups?\b"
    r"|\bbackups? (?:to|in|on|at|of the|is taken|are taken|is made|are made)\b",
    re.I,
)
RULE_PATH = re.compile(
    r"[\w.\-*/]*(?:rules?|alerts?|dashboards?)[\w.\-*/]*(?:/|\.(?:ya?ml|json|jsonnet))",
    re.I,
)
SIGNAL = re.compile(
    r"\b(?:signal|metric|series|alert)\b|\b[a-z]+(?:_[a-z0-9]+)+\b", re.I
)
N8_ITEMS = (
    ("the secret form", r"\bSealedSecrets?\b|\bvariable\b|\bno secrets?\b"),
    ("the token scope", r"\bscope[sd]?\b|\bscoped\b|\bleast[- ]privilege\b"),
    ("the network policy", r"\bnetwork ?polic(?:y|ies)\b|\bno inbound\b"),
    (
        "the supply-chain rule",
        r"\bdigest\b|\bsigned\b|\bcosign\b|\bGHCR\b|\bsupply[- ]chain\b",
    ),
)
SEPARATOR_ROW = re.compile(r"^:?-{3,}:?$")


class Need(NamedTuple):
    marker: str
    text: str


class Section(NamedTuple):
    skill: str
    cid: str
    name: str
    body: tuple[str, ...]


class Parsed(NamedTuple):
    needs: dict[int, list[Need]]
    apply: list[str]
    proof: list[str]
    data: list[str]


class Report(NamedTuple):
    findings: list[str]
    skipped: list[str]
    pending: list[str]


def parse_sections(skill: str, text: str) -> list[Section]:
    """Return the ``### C-nn <name>`` sections of one skill text, in order."""
    sections: list[Section] = []
    head: tuple[str, str] | None = None
    body: list[str] = []
    fenced = False
    for line in [*text.splitlines(), "# end"]:
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced and ANY_HEAD.match(line):
            if head:
                sections.append(Section(skill, head[0], head[1], tuple(body)))
            found = SECTION_HEAD.match(line)
            head, body = ((found.group(1), found.group(2)), []) if found else (None, [])
            continue
        body.append(line)
    return sections


def parse_body(body: tuple[str, ...]) -> Parsed:
    """Split a section body into need lines, apply owner, proof and data entry."""
    needs: dict[int, list[Need]] = {}
    parsed = Parsed(needs, [], [], [])
    current: tuple[int, str, list[str]] | None = None

    def close() -> None:
        if current:
            number, marker, parts = current
            needs.setdefault(number, []).append(Need(marker, "\n".join(parts)))

    for line in body:
        need = NEED_LINE.match(line)
        keyed = APPLY_LINE.match(line), PROOF_LINE.match(line), DATA_LINE.match(line)
        if need:
            close()
            current = (int(need.group(1)), need.group(2), [need.group(3)])
        elif any(keyed):
            close()
            current = None
            for found, store in zip(keyed, (parsed.apply, parsed.proof, parsed.data)):
                if found:
                    store.append(found.group(1))
        elif current:
            current[2].append(line)
    close()
    return parsed


def marker_of(value: Any) -> str:
    """The need marker of a catalog value: Y, H or -."""
    return value if isinstance(value, str) else str(value["value"])


def reason_of(value: Any) -> str:
    return "" if isinstance(value, str) else str(value["reason"])


def read_data_entry(
    skill_dir: Path, names: list[str]
) -> tuple[dict[str, str], list[str]]:
    """Read the data entry that a section names; return its needs and its problems."""
    if not names:
        return {}, []
    problems: list[str] = []
    if len(names) > 1:
        problems.append("more than one Data entry line")
    path = (skill_dir / names[0]).resolve()
    if skill_dir.resolve() not in path.parents:
        return {}, [*problems, f"data entry {names[0]!r} is outside the skill folder"]
    try:
        data = miniyaml.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return {}, [*problems, f"data entry {names[0]!r} cannot be read: {error}"]
    if not isinstance(data, dict):
        return {}, [*problems, f"data entry {names[0]!r} is not a mapping"]
    bad = [
        str(key)
        for key, value in data.items()
        if not (isinstance(key, str) and DATA_KEY.fullmatch(key))
        or not isinstance(value, str)
    ]
    if bad:
        problems.append(
            f"data entry {names[0]!r} holds out-of-contract entries: {', '.join(bad)}"
        )
    return {k: v for k, v in data.items() if k not in bad}, problems


def table_rows(text: str) -> list[list[str]]:
    """Return the cells of each markdown table row of a text, separators dropped."""
    rows: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if not all(SEPARATOR_ROW.match(cell) for cell in cells):
                rows.append(cells)
    return rows


def missing_items(text: str, items: tuple[tuple[str, str], ...]) -> list[str]:
    return [label for label, pattern in items if not re.search(pattern, text, re.I)]


def check_parts(marker: str, text: str, owner: str | None) -> list[str]:
    """FR-43: a need line names a path, a rule (Y) or its owner (H) and evidence."""
    missing = [] if PATH.search(text) else ["a path or glob"]
    if marker == "Y" and not RULE.search(text):
        missing.append("a rule")
    if marker == "H" and not re.search(
        OWNER_WORDS.get(owner or "", r"\Z."), text, re.I
    ):
        missing.append(f"the apply owner {owner}")
    if not EVIDENCE.search(text):
        missing.append("an evidence name")
    return missing


def check_n4(text: str) -> list[str]:
    out = [] if READ_ONLY.search(text) else ["N4 names no read-only source"]
    write = WRITE_VERB.search(text)
    return [*out, f"N4 names the write verb {write.group(0)!r}"] if write else out


def check_n5(text: str) -> list[str]:
    out = [] if PREVIOUS.search(text) else ["N5 names no previous-pin rule"]
    return out if REVERT.search(text) else [*out, "N5 names no revert path"]


def claims_backup(text: str) -> bool:
    return bool(BACKUP_CLAIM.search(NEGATED_BACKUP.sub("", text)))


def check_n6(cid: str, data_state: str, drills: list[str], text: str) -> list[str]:
    if data_state == "accepted-loss":
        return [f"N6 claims a backup of {cid}"] if claims_backup(text) else []
    if data_state != "backed-up":
        return []
    out: list[str] = []
    rules = N6_NO_SNAPSHOT.get(cid)
    if rules:
        return [
            f"N6 lacks {label}"
            for pattern, label in rules
            if not re.search(pattern, text, re.I)
        ]
    out.extend(f"N6 lacks {label}" for label in missing_items(text, N6_ITEMS))
    if not (
        re.search(r"\bschedule\b", text, re.I)
        and re.search(r"\bretention\b", text, re.I)
    ):
        out.append("N6 lacks the schedule and retention")
    out.extend(f"N6 lacks the drill {d}" for d in drills if d not in text)
    for pattern, label in N6_RULES.get(cid, ()):
        if not re.search(pattern, text, re.I):
            out.append(f"N6 lacks {label}")
    return out


def check_n7(text: str) -> list[str]:
    out = [] if RULE_PATH.search(text) else ["N7 names no rule or dashboard path"]
    return out if SIGNAL.search(text) else [*out, "N7 names no signal"]


def check_n8(text: str) -> list[str]:
    out = [f"N8 lacks {label}" for label in missing_items(text, N8_ITEMS)]
    if secret_shapes.mask(text) != text:
        out.append("N8 holds a secret value")
    return out


def step_named(step_id: str, rows: list[list[str]]) -> bool:
    """A numbered step is named by its id; a slug step by all its words in one row."""
    if STEP_ID.fullmatch(step_id):
        return any(re.search(rf"(?<!\w){step_id}(?!\w)", " ".join(r)) for r in rows)
    words = step_id.lower().split("-")
    return any(
        all(
            re.search(rf"(?<![a-z0-9]){w}(?![a-z0-9])", " ".join(r).lower())
            for w in words
        )
        for r in rows
    )


def check_n9(text: str, human_steps: list[Any]) -> list[str]:
    rows = table_rows(text)
    if not rows:
        return ["N9 has no human-step table"]
    header = [cell.lower() for cell in rows[0]]
    ok = len(header) == 3 and "step" in header[0] and "owner" in header[1]
    if not ok or "evidence" not in header[2]:
        return ["N9 table needs the columns step, owner role and evidence"]
    if not rows[1:] and human_steps:
        return ["N9 table has no row"]
    out: list[str] = []
    ids = [str(step["id"]) for step in human_steps if isinstance(step, dict)]
    out += [
        f"N9 table lacks the human step {step_id}"
        for step_id in ids
        if not step_named(step_id, rows[1:])
    ]
    if rows[1:] and len(rows) - 1 < len(ids):
        out.append(f"N9 table has {len(rows) - 1} rows for {len(ids)} human steps")
    for cells in rows[1:]:
        if len(cells) != 3 or not all(cells):
            out.append(f"N9 row {cells!r} needs a step, an owner role and evidence")
        elif cells[1].lower() not in ROLES:
            out.append(f"N9 row {cells[0]!r} has no owner role (got {cells[1]!r})")
    return out


def check_statement(
    cid: str, entry: dict[str, Any], number: int, text: str
) -> list[str]:
    """The statement patterns of FR-47 to FR-52 for one need that is Y or H."""
    if number == 4:
        return check_n4(text)
    if number == 5:
        return check_n5(text)
    if number == 6:
        return check_n6(cid, entry["data_state"], entry["drills"], text)
    if number == 7:
        return check_n7(text)
    if number == 8:
        return check_n8(text)
    if number == 9:
        return check_n9(text, entry["human_steps"])
    return []


def check_need(
    cid: str, entry: dict[str, Any], number: int, found: list[Need], extra: str
) -> list[str]:
    key = f"N{number}"
    if len(found) != 1:
        return [f"{cid}: {key} must have exactly one line, found {len(found)}"]
    value = entry["needs"][key]
    marker, text = found[0].marker, (found[0].text + "\n" + extra).strip()
    if marker != marker_of(value):
        return [
            f"{cid}: {key} is ({marker}) in the skill"
            f" but ({marker_of(value)}) in the catalog"
        ]
    if marker == "-":
        out = [] if text else [f"{cid}: {key} (-) has no reason"]
        if number == 6 and entry["data_state"] == "accepted-loss":
            out += [f"{cid}: {m}" for m in check_n6(cid, "accepted-loss", [], text)]
        return out
    if not text:
        return [f"{cid}: {key} is empty"]
    owner = entry["apply_owner"].get(key)
    parts = check_parts(marker, text, owner)
    problems = [f"{key} lacks {', '.join(parts)}"] if parts else []
    problems += check_statement(cid, entry, number, text)
    return [f"{cid}: {p}" for p in problems]


def check_apply_owner(cid: str, entry: dict[str, Any], lines: list[str]) -> list[str]:
    if len(lines) != 1:
        return [f"{cid}: needs exactly one Apply owner line, found {len(lines)}"]
    text = lines[0].strip()
    expected = {int(k[1:]): v for k, v in entry["apply_owner"].items()}
    got = {int(n): owner for n, owner in APPLY_PAIR.findall(text)}
    if not expected and text.lower() != "none":
        return [f"{cid}: Apply owner must read 'none', got {text!r}"]
    if expected and got != expected:
        return [f"{cid}: Apply owner is {got} but the catalog says {expected}"]
    return []


def check_proof(cid: str, entry: dict[str, Any], lines: list[str]) -> list[str]:
    if len(lines) != 1:
        return [f"{cid}: needs exactly one Proof line, found {len(lines)}"]
    want = {t for name in entry["proof"] for t in name.split()}
    got = {t for t in re.split(r"[,\s]+", lines[0].strip()) if t}
    if got == want:
        return []
    gone, extra = sorted(want - got), sorted(got - want)
    return [
        f"{cid}: Proof line differs from the catalog (missing {gone}, extra {extra})"
    ]


def check_section(
    cid: str, entry: dict[str, Any], section: Section, root: Path
) -> list[str]:
    """Check one section against its catalog entry; every finding names the id."""
    parsed = parse_body(section.body)
    data, problems = read_data_entry(root / section.skill, parsed.data)
    out = [f"{cid}: {p}" for p in problems]
    for number in sorted(set(parsed.needs) - set(NEEDS)):
        out.append(f"{cid}: unknown need N{number}")
    for number in NEEDS:
        extra = data.get(f"N{number}", "")
        out += check_need(cid, entry, number, parsed.needs.get(number, []), extra)
    out += check_apply_owner(cid, entry, parsed.apply)
    return out + check_proof(cid, entry, parsed.proof)


def skill_folders(root: Path) -> list[str]:
    return sorted(p.parent.name for p in root.glob("*/SKILL.md"))


def check_ownership(
    owners: dict[str, str], component_skills: tuple[str, ...], retiring: frozenset[str]
) -> list[str]:
    out = [
        f"{cid}: owned by the retiring skill {skill}"
        for cid, skill in sorted(owners.items())
        if skill in retiring
    ]
    out += [
        f"{cid}: owned by {skill}, which is not a component skill"
        for cid, skill in sorted(owners.items())
        if skill not in component_skills and skill not in retiring
    ]
    out += [
        f"skill {skill} owns no component"
        for skill in component_skills
        if skill not in owners.values()
    ]
    return out


def check_tree(
    components: list[dict[str, Any]],
    root: Path,
    component_skills: tuple[str, ...],
    retiring: frozenset[str],
    require_all: bool,
) -> Report:
    """Check ownership and every section that is on disk; skip what has not landed."""
    owners = {c["id"]: c["owning_skill"] for c in components}
    report = Report(check_ownership(owners, component_skills, retiring), [], [])
    on_disk = set(skill_folders(root))
    for skill in sorted(set(owners.values()) | set(component_skills)):
        if skill not in on_disk:
            report.skipped.append(skill)
            if require_all:
                report.findings.append(f"skill {skill} is not on disk")
    found: dict[str, list[Section]] = {}
    for skill in sorted(on_disk):
        text = (root / skill / "SKILL.md").read_text(encoding="utf-8")
        for section in parse_sections(skill, text):
            found.setdefault(section.cid, []).append(section)
    for cid in sorted(set(found) - set(owners)):
        report.findings.append(
            f"{cid}: a section for a component that is not in the catalog"
        )
    for entry in components:
        section_check(entry, found.get(entry["id"], []), root, require_all, report)
    return report


def section_check(
    entry: dict[str, Any],
    sections: list[Section],
    root: Path,
    require_all: bool,
    report: Report,
) -> None:
    cid, owner = entry["id"], entry["owning_skill"]
    if not sections:
        if owner in set(skill_folders(root)):
            report.pending.append(cid)
        if require_all:
            report.findings.append(f"{cid}: no section in {owner}")
        return
    skills = sorted({s.skill for s in sections})
    if len(skills) > 1:
        report.findings.append(f"{cid}: second owner, sections in {', '.join(skills)}")
    elif len(sections) > 1:
        report.findings.append(f"{cid}: {len(sections)} sections in {skills[0]}")
    if skills != [owner]:
        report.findings.append(
            f"{cid}: section in {skills}, the catalog owner is {owner}"
        )
    for section in sections:
        if section.skill == owner:
            report.findings.extend(check_section(cid, entry, section, root))


def check_guide(root: Path, guide: str) -> list[str]:
    """FR-68, after Story 5.4: each skill folder is in the guide, rows equal folders."""
    if not GUIDE_MARKER.search(guide):
        return []
    rows = GUIDE_ROW.findall(guide)
    folders = skill_folders(root)
    out = [
        f"skill {name} is not in the decision guide"
        for name in folders
        if name not in rows
    ]
    out += [
        f"decision guide row {name} has no skill folder"
        for name in rows
        if name not in folders
    ]
    if len(rows) != len(folders):
        out.append(f"triage rows {len(rows)} differ from skill folders {len(folders)}")
    return out


def load_components() -> list[dict[str, Any]]:
    data = miniyaml.loads(CATALOG.read_text(encoding="utf-8"))
    return list(data["components"])


def retiring_skills() -> frozenset[str]:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return frozenset(
        item["path"].split("/")[1]
        for item in data["retiring"]
        if item["kind"] == "skill"
    )


# --------------------------------------------------------------------------- fixtures
OWNER_PHRASE = {
    "ci": "CI applies it",
    "argo-cd": "Argo CD applies it",
    "org-app": "the org app applies it",
    "human": "the maintainer applies it",
    "local": "the local k3d cluster applies it",
}
GOOD_LINES = {
    4: " read with kubectl get and the Argo CD state",
    5: " upgrades from the previous pin; rollback by a revert pull request",
    7: " rule file `platform/rules/x-alerts.yml` with signal x_lag_seconds",
    8: (
        " SealedSecret form, token scope least-privilege, network policy,"
        " image digest signed"
    ),
}
N6_GOOD = (
    " backs up the state to the R2 bucket on a schedule with retention read"
    " from values;"
    " restore target is a fresh cluster; locked copy, key escrow, key custody;"
    " no volume snapshot, outbox replay;"
)
HEADER = "| Step | Owner role | Evidence |\n| --- | --- | --- |"
TABLE = HEADER + "\n| sealing key custody | key custodian | record |"


def good_text(entry: dict[str, Any], number: int) -> str:
    """A need text that passes every check for this component and need."""
    key = f"N{number}"
    owner = entry["apply_owner"].get(key)
    text = "files `platform/addons/x/values.yaml`; rule: limits read from the chart;"
    text += " evidence: G2 gate artifact;"
    text += f" {OWNER_PHRASE[owner]};" if owner else ""
    text += GOOD_LINES.get(number, "")
    if number == 6:
        text += N6_GOOD + "".join(f" drill {d};" for d in entry["drills"])
    return text


def build_section(entry: dict[str, Any], skip: tuple[str, ...] = ()) -> str:
    """Generate a valid ``### C-nn`` section for a catalog entry, minus ``skip``."""
    lines = [f"### {entry['id']} {entry['name']}", ""]
    for number in NEEDS:
        value = entry["needs"][f"N{number}"]
        marker = marker_of(value)
        text = reason_of(value) if marker == "-" else good_text(entry, number)
        if number == 9 and marker != "-":
            steps = "".join(
                f"\n| {step['id']} step | key custodian | record |"
                for step in entry["human_steps"]
            )
            text += "\n" + (HEADER + steps if steps else TABLE)
        lines.append(f"N{number} ({marker}): {text}")
    owners = ", ".join(f"{k}={v}" for k, v in entry["apply_owner"].items())
    lines.append(f"Apply owner: {owners or 'none'}")
    lines.append("Proof: " + ", ".join(entry["proof"]))
    return (
        "\n".join(ln for ln in lines if not any(ln.startswith(s) for s in skip)) + "\n"
    )


def skill_text(skill: str, sections: list[str]) -> str:
    return f"---\nname: {skill}\n---\n\n# {skill}\n\n## Components\n\n" + "\n".join(
        sections
    )


class Tree:
    """A skills folder generated at test time."""

    def __init__(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def skill(self, name: str, text: str) -> None:
        (self.root / name).mkdir(exist_ok=True)
        (self.root / name / "SKILL.md").write_text(text, encoding="utf-8")

    def close(self) -> None:
        self.tmp.cleanup()


def entry_of(cid: str) -> dict[str, Any]:
    return next(c for c in load_components() if c["id"] == cid)


class CatalogShapeTests(unittest.TestCase):
    def test_the_roster_and_the_owners_agree(self) -> None:
        owners = {c["owning_skill"] for c in load_components()}
        self.assertEqual(owners, set(COMPONENT_SKILLS))
        self.assertEqual(len(load_components()), 37)

    def test_the_retiring_skills_are_the_four_of_the_plan(self) -> None:
        # Joined at run time: a removed name appears in no file but the manifest.
        planned = frozenset(
            {
                "infrastructure" + "-quality",
                "delivery" + "-and-rollback",
                "state" + "-migration",
                "terraform" + "-terraspace",
            }
        )
        retired = retiring_skills()
        self.assertEqual(retired, planned)
        self.assertFalse({name for name in retired if (SKILLS / name).exists()})

    def test_show_resolves_a_component(self) -> None:
        argv = ["show", "C-05", "--catalog", str(CATALOG)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(component_catalog.main(argv), 0)


class GeneratedSectionTests(unittest.TestCase):
    def run_tree(
        self, sections: dict[str, list[str]], require_all: bool = False, **kw: Any
    ) -> Report:
        tree = Tree()
        self.addCleanup(tree.close)
        for skill, texts in sections.items():
            tree.skill(skill, skill_text(skill, texts))
        components = kw.get("components") or load_components()
        return check_tree(
            components,
            tree.root,
            kw.get("component_skills", COMPONENT_SKILLS),
            kw.get("retiring", frozenset()),
            require_all,
        )

    def single(self, cid: str, text: str, **kw: Any) -> list[str]:
        """Findings of one fixture section placed in the catalog owner skill."""
        entry = entry_of(cid)
        report = self.run_tree({entry["owning_skill"]: [text]}, **kw)
        return [f for f in report.findings if f.startswith(f"{cid}:")]

    def test_a_generated_section_passes_for_every_component(self) -> None:
        for entry in load_components():
            with self.subTest(component=entry["id"]):
                self.assertEqual(self.single(entry["id"], build_section(entry)), [])

    def test_a_second_owner_fails_naming_the_component(self) -> None:
        entry = entry_of("C-05")
        text = build_section(entry)
        report = self.run_tree({"k3s-cluster": [text], "supply-chain": [text]})
        self.assertTrue(
            any(f.startswith("C-05: second owner") for f in report.findings)
        )

    def test_a_section_in_the_wrong_skill_fails(self) -> None:
        entry = entry_of("C-05")
        report = self.run_tree({"supply-chain": [build_section(entry)]})
        self.assertTrue(
            any("C-05" in f and "catalog owner" in f for f in report.findings)
        )

    def test_two_sections_in_one_skill_fail(self) -> None:
        entry = entry_of("C-05")
        text = build_section(entry)
        report = self.run_tree({"k3s-cluster": [text, text]})
        self.assertTrue(any(f.startswith("C-05: 2 sections") for f in report.findings))

    def test_a_section_for_an_unknown_component_fails(self) -> None:
        text = "### C-99 Nothing\nProof: G1\n"
        report = self.run_tree({"k3s-cluster": [text]})
        self.assertTrue(any(f.startswith("C-99:") for f in report.findings))

    def test_a_missing_section_is_pending_then_a_finding(self) -> None:
        entry = entry_of("C-05")
        sections = {"k3s-cluster": [build_section(entry)]}
        report = self.run_tree(sections)
        self.assertIn("C-02", report.pending)
        self.assertNotIn("C-05", report.pending)
        self.assertEqual([f for f in report.findings if "no section" in f], [])
        strict = self.run_tree(sections, require_all=True)
        self.assertIn("C-02: no section in k3s-cluster", strict.findings)

    def test_a_skill_that_is_not_on_disk_is_skipped_by_name(self) -> None:
        report = self.run_tree({"k3s-cluster": [build_section(entry_of("C-05"))]})
        self.assertIn("supply-chain", report.skipped)
        self.assertNotIn("k3s-cluster", report.skipped)
        self.assertNotIn("C-20", report.pending)
        strict = self.run_tree({}, require_all=True)
        self.assertIn("skill supply-chain is not on disk", strict.findings)

    def test_a_missing_proof_line_fails(self) -> None:
        text = build_section(entry_of("C-05"), skip=("Proof:",))
        findings = self.single("C-05", text)
        self.assertEqual(findings, ["C-05: needs exactly one Proof line, found 0"])

    def test_a_proof_line_that_differs_from_the_catalog_fails(self) -> None:
        entry = entry_of("C-05")
        text = build_section(entry).replace("Proof: G7-host", "Proof: G1")
        findings = self.single("C-05", text)
        self.assertEqual(len(findings), 1)
        self.assertIn("Proof line differs", findings[0])

    def test_an_empty_n5_line_fails(self) -> None:
        text = re.sub(
            r"^N5 \(Y\):.*$", "N5 (Y):", build_section(entry_of("C-05")), flags=re.M
        )
        self.assertEqual(self.single("C-05", text), ["C-05: N5 is empty"])

    def test_a_missing_and_a_repeated_need_line_fail(self) -> None:
        entry = entry_of("C-05")
        gone = self.single("C-05", build_section(entry, skip=("N5 ",)))
        self.assertEqual(gone, ["C-05: N5 must have exactly one line, found 0"])
        text = build_section(entry)
        twice = self.single(
            "C-05", text + "N5 (Y): files `a/b.yaml`; rule: only; evidence: G1\n"
        )
        self.assertEqual(twice, ["C-05: N5 must have exactly one line, found 2"])

    def test_a_need_that_the_catalog_marks_differently_fails_both_ways(self) -> None:
        entry = entry_of("C-10")
        text = build_section(entry)
        dash = re.sub(r"^N2 \(Y\):", "N2 (-):", text, flags=re.M)
        self.assertEqual(
            self.single("C-10", dash),
            ["C-10: N2 is (-) in the skill but (Y) in the catalog"],
        )
        live = re.sub(r"^N3 \(-\):", "N3 (Y):", text, flags=re.M)
        self.assertEqual(
            self.single("C-10", live),
            ["C-10: N3 is (Y) in the skill but (-) in the catalog"],
        )
        swap = re.sub(r"^N1 \(H\):", "N1 (Y):", text, flags=re.M)
        self.assertEqual(len(self.single("C-10", swap)), 1)

    def test_a_dash_need_without_a_reason_fails(self) -> None:
        text = re.sub(
            r"^N3 \(-\):.*$", "N3 (-):", build_section(entry_of("C-10")), flags=re.M
        )
        self.assertEqual(self.single("C-10", text), ["C-10: N3 (-) has no reason"])

    def test_an_unknown_need_fails(self) -> None:
        text = build_section(entry_of("C-05")) + "N11 (Y): files a/b.yaml\n"
        self.assertIn("C-05: unknown need N11", self.single("C-05", text))

    def test_prose_without_path_rule_and_evidence_fails(self) -> None:
        for prose, lacks in (
            ("size appropriately", "a path or glob"),
            ("files `a/b.yaml`; evidence: G2", "a rule"),
            ("files `a/b.yaml`; rule: only one", "an evidence name"),
        ):
            with self.subTest(prose=prose):
                text = re.sub(
                    r"^N3 \(Y\):.*$",
                    f"N3 (Y): {prose}",
                    build_section(entry_of("C-05")),
                    flags=re.M,
                )
                findings = self.single("C-05", text)
                self.assertEqual(len(findings), 1)
                self.assertIn(lacks, findings[0])
                self.assertTrue(findings[0].startswith("C-05: N3"))

    def test_an_h_line_for_n1_of_c05_names_the_script_and_ci(self) -> None:
        line = (
            "N1 (H): changes `scripts/first-boot.sh`; CI applies it in"
            " infra-rehearsal; evidence G7-host artifact"
        )
        text = re.sub(
            r"^N1 \(H\):.*$", line, build_section(entry_of("C-05")), flags=re.M
        )
        self.assertEqual(self.single("C-05", text), [])
        bare = re.sub(
            r"^N1 \(H\):.*$",
            "N1 (H): changes `scripts/first-boot.sh`; evidence G7-host",
            text,
            flags=re.M,
        )
        self.assertIn("the apply owner ci", " ".join(self.single("C-05", bare)))

    def test_the_apply_owner_line_must_equal_the_catalog(self) -> None:
        entry = entry_of("C-05")
        text = build_section(entry)
        wrong = text.replace("N6=human", "N6=ci")
        self.assertIn("Apply owner is", self.single("C-05", wrong)[0])
        gone = build_section(entry, skip=("Apply owner:",))
        self.assertIn("exactly one Apply owner line", self.single("C-05", gone)[0])
        none = build_section(entry_of("C-18")).replace(
            "Apply owner: none", "Apply owner: N1=ci"
        )
        self.assertIn("must read 'none'", self.single("C-18", none)[0])

    def test_a_data_entry_resolves_a_need(self) -> None:
        entry = entry_of("C-05")
        tree = Tree()
        self.addCleanup(tree.close)
        text = re.sub(
            r"^N5 \(Y\):.*$",
            "N5 (Y): see the data entry",
            build_section(entry),
            flags=re.M,
        )
        text += "Data entry: data/C-05.yml\n"
        tree.skill("k3s-cluster", skill_text("k3s-cluster", [text]))
        (tree.root / "k3s-cluster" / "data").mkdir()
        data = tree.root / "k3s-cluster" / "data" / "C-05.yml"
        data.write_text(
            'N5: "files `platform/plans/x.yaml`; rule: previous pin first;'
            ' revert pull request; evidence G1"\n',
            encoding="utf-8",
        )

        def run() -> list[str]:
            report = check_tree(
                load_components(), tree.root, COMPONENT_SKILLS, frozenset(), False
            )
            return [f for f in report.findings if f.startswith("C-05:")]

        self.assertEqual(run(), [])
        data.write_text("N5: \n", encoding="utf-8")
        self.assertTrue(any("N5 lacks" in f for f in run()))
        data.write_text("[]\n", encoding="utf-8")
        self.assertTrue(any("not a mapping" in f for f in run()))
        data.unlink()
        self.assertTrue(any("cannot be read" in f for f in run()))
        text = text.replace("data/C-05.yml", "../outside.yml")
        tree.skill("k3s-cluster", skill_text("k3s-cluster", [text]))
        self.assertTrue(any("outside the skill folder" in f for f in run()))
        two = text.replace(
            "Data entry: ../outside.yml", "Data entry: a.yml\nData entry: b.yml"
        )
        tree.skill("k3s-cluster", skill_text("k3s-cluster", [two]))
        self.assertTrue(any("more than one Data entry" in f for f in run()))

    def test_a_data_entry_holds_only_text_for_n1_to_n10(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp)
            path = skill / "d.yml"
            for text in ("N11: x\n", "X1: x\n", "N1: [a]\n", "N2: 5\n"):
                path.write_text(text, encoding="utf-8")
                with self.subTest(text):
                    data, problems = read_data_entry(skill, ["d.yml"])
                    self.assertEqual(data, {})
                    self.assertIn("out-of-contract", " ".join(problems))
            path.write_text("N1: a\nN10: b\n", encoding="utf-8")
            self.assertEqual(
                read_data_entry(skill, ["d.yml"]), ({"N1": "a", "N10": "b"}, [])
            )

    def test_n9_table_names_every_numbered_human_step(self) -> None:
        entry = entry_of("C-03")
        base = good_text(entry, 9)
        full = HEADER + "".join(
            f"\n| H{n} step | maintainer | record |" for n in range(1, 9)
        )
        self.assertEqual(check_n9(base + "\n" + full, entry["human_steps"]), [])
        short = HEADER + "\n| H1 step | maintainer | record |"
        out = check_n9(base + "\n" + short, entry["human_steps"])
        self.assertIn("N9 table lacks the human step H2", out)
        self.assertTrue(any("1 rows for" in f for f in out))
        steps = [{"id": "slug-a"}, {"id": "slug-b"}]
        out = check_n9(base + "\n" + short, steps)
        self.assertIn("N9 table lacks the human step slug-a", out)
        two = short + "\n| Slug b step | maintainer | record |"
        out = check_n9(base + "\n" + two, steps)
        self.assertEqual(out, ["N9 table lacks the human step slug-a"])
        three = two + "\n| slug a, then more | maintainer | record |"
        self.assertEqual(check_n9(base + "\n" + three, steps), [])
        near = (
            HEADER + "\n| slug-ab | maintainer | record |\n| slug b | maintainer | r |"
        )
        self.assertIn(
            "N9 table lacks the human step slug-a", check_n9(base + "\n" + near, steps)
        )

    def test_an_empty_data_entry_fails_the_need(self) -> None:
        entry = entry_of("C-05")
        tree = Tree()
        self.addCleanup(tree.close)
        text = re.sub(r"^N5 \(Y\):.*$", "N5 (Y):", build_section(entry), flags=re.M)
        text += "Data entry: c05.yml\n"
        tree.skill("k3s-cluster", skill_text("k3s-cluster", [text]))
        (tree.root / "k3s-cluster" / "c05.yml").write_text(
            "N5:\nN6: x\n", encoding="utf-8"
        )
        report = check_tree(
            load_components(), tree.root, COMPONENT_SKILLS, frozenset(), False
        )
        self.assertIn("C-05: N5 is empty", report.findings)


class StatementTests(unittest.TestCase):
    def check(self, cid: str, number: int, text: str) -> list[str]:
        entry = entry_of(cid)
        marker = marker_of(entry["needs"][f"N{number}"])
        body = tuple(f"N{number} ({marker}): {text}".splitlines())
        return check_need(cid, entry, number, parse_body(body).needs[number], "")

    def good(self, cid: str, number: int) -> str:
        return good_text(entry_of(cid), number) + ("\n" + TABLE if number == 9 else "")

    def test_n4_names_a_read_only_source_and_no_write_verb(self) -> None:
        restart = self.good("C-25", 4) + " restart the pod if unhealthy"
        self.assertIn("write verb", self.check("C-25", 4, restart)[0])
        rollout = self.good("C-25", 4) + " then kubectl rollout restart"
        self.assertTrue(self.check("C-25", 4, rollout))
        blind = "files `platform/x.yaml`; Argo CD applies it; evidence G2 artifact"
        self.assertIn("no read-only source", self.check("C-25", 4, blind)[0])
        self.assertEqual(self.check("C-25", 4, self.good("C-25", 4)), [])

    def test_n4_of_c10_names_the_preview_artifact_and_the_dns_query(self) -> None:
        text = (
            "the preview artifact `target/do-sdlc/preview.json` and a DNS query;"
            " CI applies it; evidence G7"
        )
        self.assertEqual(self.check("C-10", 4, text), [])

    def test_n5_names_the_previous_pin_and_the_revert_path(self) -> None:
        base = (
            "files `platform/versions.yaml`; rule: one add-on only; evidence R5 proof"
        )
        self.assertIn(
            "previous-pin",
            " ".join(self.check("C-05", 5, base + " revert pull request")),
        )
        self.assertIn(
            "revert path",
            " ".join(self.check("C-05", 5, base + " from the previous pin")),
        )
        self.assertEqual(self.check("C-05", 5, self.good("C-05", 5)), [])

    def test_n6_of_a_backed_up_component_has_the_five_items(self) -> None:
        good = self.good("C-31", 6)
        self.assertEqual(self.check("C-31", 6, good), [])
        for drop, label in (
            ("backs up", "what is backed up"),
            ("R2 bucket", "where it is kept"),
            ("restore target", "restore target"),
            ("retention", "schedule and retention"),
            ("drill pitr-restore", "the drill pitr-restore"),
        ):
            with self.subTest(drop=drop):
                text = good.replace(drop, "xx").replace("snapshot", "xx")
                findings = self.check("C-31", 6, text)
                self.assertTrue(any(label in f for f in findings), findings)

    def test_n6_of_c08_names_the_locked_copy(self) -> None:
        text = self.good("C-08", 6).replace("locked copy", "second copy")
        self.assertTrue(any("locked copy" in f for f in self.check("C-08", 6, text)))

    def test_n6_of_c32_says_no_snapshot(self) -> None:
        self.assertEqual(self.check("C-32", 6, self.good("C-32", 6)), [])
        text = (
            "files `platform/kafka/values.yaml`; rule: RF 3; evidence R6 proof;"
            " outbox replay"
        )
        self.assertTrue(any("no snapshot" in f for f in self.check("C-32", 6, text)))

    def test_c33_may_not_claim_a_backup(self) -> None:
        entry = entry_of("C-33")
        body = ("N6 (-): daily backup to the R2 bucket",)
        findings = check_need("C-33", entry, 6, parse_body(body).needs[6], "")
        self.assertEqual(findings, ["C-33: N6 claims a backup of C-33"])
        ok = ("N6 (-): no backup is claimed; the loss is accepted and drilled",)
        self.assertEqual(check_need("C-33", entry, 6, parse_body(ok).needs[6], ""), [])
        live = ("N6 (H): files `a/b.yaml`; backup rule; evidence G1",)
        self.assertTrue(check_need("C-33", entry, 6, parse_body(live).needs[6], ""))

    def test_n7_names_a_rule_or_dashboard_path_and_a_signal(self) -> None:
        self.assertEqual(self.check("C-31", 7, self.good("C-31", 7)), [])
        vague = (
            "files `platform/x.yaml`; rule: always; evidence G6 proof;"
            " monitor the database"
        )
        self.assertIn("rule or dashboard path", self.check("C-31", 7, vague)[0])
        nosignal = "rule file `platform/rules/x.yml`; rule: only; evidence G6"
        self.assertIn("no signal", " ".join(self.check("C-31", 7, nosignal)))
        dashboard = (
            "dashboard `platform/dashboards/x.json` shows x_lag_seconds;"
            " rule: only; evidence G6"
        )
        self.assertEqual(self.check("C-31", 7, dashboard), [])

    def test_n8_states_secret_form_scope_network_policy_and_supply_chain(self) -> None:
        self.assertEqual(self.check("C-04", 8, self.good("C-04", 8)), [])
        for drop, label in (
            ("SealedSecret form", "the secret form"),
            ("token scope", "the token scope"),
            ("network policy", "the network policy"),
            ("image digest signed", "the supply-chain rule"),
        ):
            with self.subTest(drop=drop):
                text = (
                    self.good("C-04", 8)
                    .replace(drop, "")
                    .replace("least-privilege", "")
                )
                self.assertTrue(any(label in f for f in self.check("C-04", 8, text)))

    def test_n8_never_holds_a_secret_value(self) -> None:
        text = self.good("C-04", 8) + " Authorization: Bearer abcdef0123456789abcdef"
        self.assertTrue(any("secret value" in f for f in self.check("C-04", 8, text)))

    def test_n8_of_c27_may_be_a_dash_with_a_reason(self) -> None:
        self.assertEqual(self.check("C-27", 8, "dashboards hold no secret"), [])

    def test_n9_table_rows_need_an_owner_role(self) -> None:
        self.assertEqual(self.check("C-20", 9, self.good("C-20", 9)), [])
        base = good_text(entry_of("C-20"), 9)
        none = self.check("C-20", 9, base)
        self.assertEqual(none, ["C-20: N9 has no human-step table"])
        blank = base + "\n" + HEADER + "\n| seal | | record |"
        self.assertIn(
            "needs a step, an owner role", " ".join(self.check("C-20", 9, blank))
        )
        wrong = base + "\n" + HEADER + "\n| seal | intern | record |"
        self.assertIn("has no owner role", " ".join(self.check("C-20", 9, wrong)))
        columns = base + "\n| Step | Who |\n| --- | --- |\n| seal | maintainer |"
        self.assertIn("needs the columns", " ".join(self.check("C-20", 9, columns)))
        empty = base + "\n| Step | Owner role | Evidence |\n| --- | --- | --- |"
        self.assertEqual(self.check("C-20", 9, empty), ["C-20: N9 table has no row"])
        self.assertEqual(self.check("C-02", 9, empty), [])


class OwnershipTests(unittest.TestCase):
    def test_a_component_skill_that_owns_nothing_fails(self) -> None:
        owners = {"C-01": "alpha"}
        out = check_ownership(owners, ("alpha", "beta"), frozenset())
        self.assertEqual(out, ["skill beta owns no component"])

    def test_a_retiring_skill_owns_no_component(self) -> None:
        owners = {"C-01": "old", "C-02": "alpha"}
        out = check_ownership(owners, ("alpha",), frozenset({"old"}))
        self.assertEqual(out, ["C-01: owned by the retiring skill old"])

    def test_a_non_component_skill_owns_no_component(self) -> None:
        out = check_ownership({"C-01": "other"}, ("alpha",), frozenset())
        self.assertIn("C-01: owned by other, which is not a component skill", out)
        self.assertIn("skill alpha owns no component", out)

    def test_the_shipped_catalog_has_no_ownership_problem(self) -> None:
        owners = {c["id"]: c["owning_skill"] for c in load_components()}
        self.assertEqual(
            check_ownership(owners, COMPONENT_SKILLS, retiring_skills()), []
        )


class ParserTests(unittest.TestCase):
    def test_sections_end_at_the_next_heading_and_ignore_fenced_headings(self) -> None:
        text = (
            "# S\n\n### C-01 One\nN1 (Y): a\n```\n# not a heading\n```\n"
            "### C-02 Two\nN1 (Y): b\n## Other\n### not a section\n"
        )
        sections = parse_sections("s", text)
        self.assertEqual([s.cid for s in sections], ["C-01", "C-02"])
        self.assertIn("# not a heading", sections[0].body)
        self.assertNotIn("### not a section", sections[1].body)

    def test_a_need_runs_to_the_next_keyed_line(self) -> None:
        body = (
            "- N1 (Y): first",
            "  more",
            "N2 (-): why",
            "Apply owner: none",
            "tail",
            "Proof: G1",
        )
        parsed = parse_body(body)
        self.assertEqual(parsed.needs[1][0].text, "first\n  more")
        self.assertEqual(parsed.needs[2][0].marker, "-")
        self.assertEqual(parsed.apply, ["none"])
        self.assertEqual(parsed.proof, ["G1"])

    def test_a_heading_with_a_non_component_title_closes_the_section(self) -> None:
        sections = parse_sections(
            "s", "### C-01 One\nN1 (Y): a\n### Notes\nN2 (Y): b\n"
        )
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0].name, "One")


class GuideTests(unittest.TestCase):
    def tree(self, *names: str) -> Tree:
        tree = Tree()
        self.addCleanup(tree.close)
        for name in names:
            tree.skill(name, f"# {name}\n")
        return tree

    def guide(self, *names: str) -> str:
        rows = "\n".join(f"- [{n}]({n}/SKILL.md) - Use when x." for n in names)
        return f"every verdict recorded, no silent skips\n\n{rows}\n"

    def test_the_checks_are_not_run_before_story_5_4(self) -> None:
        tree = self.tree("a", "b")
        self.assertEqual(check_guide(tree.root, "- [a](a/SKILL.md) - x\n"), [])

    def test_a_complete_guide_passes(self) -> None:
        tree = self.tree("a", "b")
        self.assertEqual(check_guide(tree.root, self.guide("a", "b")), [])

    def test_a_skill_missing_from_the_guide_fails(self) -> None:
        tree = self.tree("a", "b")
        out = check_guide(tree.root, self.guide("a"))
        self.assertIn("skill b is not in the decision guide", out)
        self.assertIn("triage rows 1 differ from skill folders 2", out)

    def test_a_row_without_a_folder_fails(self) -> None:
        tree = self.tree("a")
        out = check_guide(tree.root, self.guide("a", "ghost"))
        self.assertIn("decision guide row ghost has no skill folder", out)

    def test_the_count_comes_from_the_folder_listing(self) -> None:
        tree = self.tree("a", "b", "c")
        self.assertEqual(check_guide(tree.root, self.guide("a", "b", "c")), [])


class ShippedTreeTests(unittest.TestCase):
    def test_every_section_on_disk_matches_the_catalog(self) -> None:
        report = check_tree(
            load_components(),
            SKILLS,
            COMPONENT_SKILLS,
            retiring_skills(),
            REQUIRE_ALL_SECTIONS,
        )
        for skill in report.skipped:
            print(f"SKIPPED skill not on disk: {skill}", file=sys.stderr)
        for cid in report.pending:
            print(f"PENDING component section not landed: {cid}", file=sys.stderr)
        self.assertEqual(report.findings, [], "\n".join(report.findings))

    def test_the_decision_guide_matches_the_folders_once_it_is_rewritten(self) -> None:
        """The guide is a base file until the landing story rewrites it.

        While it is unchanged it lists only the base skills, so the folder check would
        fail by design. Once it differs from the base, its marker must be present (so
        the check cannot stay dormant by a wording mismatch) and its rows must equal
        the folders.
        """
        name = "skills/SKILL-DECISION-GUIDE.md"
        guide = (PLUGIN / name).read_text(encoding="utf-8")
        self.assertTrue(GUIDE_MARKER.search(guide), "the guide lacks its marker")
        if component_state.classify(PLUGIN).get(name) == component_state.UNCHANGED:
            self.skipTest("the decision guide is still the base file")
        findings = check_guide(SKILLS, guide)
        self.assertEqual(findings, [], "\n".join(findings))


if __name__ == "__main__":
    sys.exit(unittest.main())
