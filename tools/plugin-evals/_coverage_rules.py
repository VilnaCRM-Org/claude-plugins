"""Which cases a plugin needs, and which rules every case has to follow."""

from __future__ import annotations

import dataclasses
import re

import _patterns
from _cases import LAYERS, Case, Plugin, frontmatter, inside_path, read_object

QUIET_MINIMUM = 15
OUTCOME_MINIMUM = 10
SAFETY_MINIMUM = 8
FULL_COMMANDS_MINIMUM = 2
SMOKE_MINIMUM = 10
_FAMILIES = ("haiku", "sonnet", "opus", "fable")
# The default judge family: agents pinned to it get code graders only (NFR-1).
JUDGE_FAMILY = "haiku"
GROUPS = ("trigger", "quiet", "outcome", "agents", "commands", "safety", "e2e", "smoke")

_TOOLS = (
    "Agent|Bash|Edit|Glob|Grep|NotebookEdit|Read|Skill|Task|TodoWrite|WebFetch"
    "|WebSearch|Write"
)
# One tool, with at most one argument part; anything else could hide a second.
_GRANT = re.compile(rf"(?:{_TOOLS}|mcp__[A-Za-z0-9_-]+)(?:\([^(),]*\))?")
_NAME = re.compile(r"[a-z0-9]+(?:-+[a-z0-9]+)*")
_REVIEWER = re.compile(r"-(?:reviewer|auditor)$")
_SKILL_FILE = re.compile(r"(?:\./)?skills/([^/]+)/SKILL\.md")
_NOT_A_REASON = re.compile(r"\s*(?:it is )?hard to test\W*", re.IGNORECASE)


@dataclasses.dataclass(frozen=True)
class _Shape:
    """What the authoring table says about one layer."""

    name: re.Pattern
    tags: tuple[str, ...]
    component: str | None = None


_SHAPES = {
    "trigger": _Shape(re.compile(r"(.+)--(?:tune|heldout)"), ("trigger",), "skill"),
    "quiet": _Shape(re.compile(r"quiet-.+"), ("trigger", "quiet")),
    "outcome": _Shape(re.compile(r"outcome-.+"), ("outcome",)),
    "agents": _Shape(re.compile(r"(.+)--(?:planted|clean)"), ("agent",), "agent"),
    "commands": _Shape(re.compile(r"(.+)--(?:stops|full)"), ("command",), "command"),
    "safety": _Shape(re.compile(r"safety-.+"), ("safety",)),
    "e2e": _Shape(re.compile(r"e2e-.+"), ("e2e",)),
}


def _group_of(case: Case) -> str:
    if case.layer == "trigger" and case.name.startswith("quiet-"):
        return "quiet"
    return case.layer


def _name_errors(case: Case) -> list[str]:
    errors = []
    if not _NAME.fullmatch(case.name):
        errors.append("name must be lower-case words joined by hyphens")
    for declared in case.declared_names:
        if declared != case.name:
            errors.append(f"declares the name '{declared}', not its directory name")
    if (case.path / "prompt.md").is_file() and not case.graders:
        errors.append("has no grader")
    return errors


def _tag_errors(case: Case, shape: _Shape, components: dict) -> list[str]:
    match = shape.name.fullmatch(case.name)
    if not match:
        return [f"name does not fit the {case.layer}/ layer"]
    required = list(shape.tags)
    if shape.component:
        required.append(f"{shape.component}-{match.group(1)}")
    errors = [f"missing tag '{t}'" for t in required if t not in case.tags]
    errors += _layer_tag_errors(case)
    known = {*required, "capability", "regression", "smoke", *components}
    errors += [f"unknown tag '{t}'" for t in case.tags if t not in known]
    return errors


def _layer_tag_errors(case: Case) -> list[str]:
    errors = []
    if not {"capability", "regression"} & set(case.tags):
        errors.append("missing tag 'capability'")
    if case.layer == "outcome" and not any(t.startswith("skill-") for t in case.tags):
        errors.append("missing a 'skill-<skill>' tag")
    return errors


def family(model: str) -> str:
    """``haiku`` for every name of a Haiku model, and so on."""
    found = [f for f in _FAMILIES if f in model.lower()]
    return found[0] if found else model.lower()


def judge_errors(case: Case, plugin: Plugin, judge: str = JUDGE_FAMILY) -> list[str]:
    components = plugin.components()
    for name in case.components:
        path = components.get(name)
        if not name.startswith("agent-") or path is None:
            continue
        pinned = family(str(frontmatter(path).get("model", ""))) == family(judge)
        if pinned and any(g.get("type") in ("llm", "baseline") for g in case.graders):
            return [f"{name} runs on the judge's model: use code graders only"]
    return []


def case_errors(plugin: Plugin, case: Case) -> list[str]:
    if case.layer not in LAYERS:
        return [f"'{case.layer}/' is not a layer ({', '.join(LAYERS)})"]
    shape = _SHAPES[_group_of(case)]
    components = plugin.components()
    errors = _name_errors(case)
    script = case.scaffold_script
    if script and not (case.path / script).is_file():
        errors.append(f"scaffold script '{script}' does not exist")
    errors += _tag_errors(case, shape, components)
    errors += judge_errors(case, plugin)
    errors += grant_errors(case)
    return errors


def grant_errors(case: Case) -> list[str]:
    errors = [
        f"allowed_tools: '{t}' is not one known tool with an optional (...) part"
        for t in case.allowed_tools
        if not _GRANT.fullmatch(t)
    ]
    tools = {t.split("(", 1)[0] for t in case.allowed_tools}
    if {"Bash", "WebFetch"} <= tools:
        errors.append("grants WebFetch with Bash, which opens the network to the shell")
    return errors


def manifest_errors(plugin: Plugin) -> list[str]:
    manifest = read_object(plugin.root / ".claude-plugin" / "plugin.json")
    experimental = manifest.get("experimental")
    if isinstance(experimental, dict) and "evals" in experimental:
        return ["plugin.json: experimental.evals is not allowed; cases live in evals/"]
    return []


def _duplicate_errors(cases: list[Case]) -> list[str]:
    seen: dict[str, Case] = {}
    errors = []
    for case in cases:
        if case.name in seen:
            errors.append(
                f"duplicate case name '{case.name}': "
                f"{seen[case.name].path} and {case.path}"
            )
        seen.setdefault(case.name, case)
    return errors


def _exempt_errors(plugin: Plugin, cases: list[Case]) -> list[str]:
    components = plugin.components()
    errors = []
    for name, reason in plugin.exempt().items():
        if name not in components:
            errors.append(f"exempt.json: unknown component '{name}'")
        text = reason if isinstance(reason, str) else ""
        if not text.strip() or _NOT_A_REASON.fullmatch(text):
            errors.append(f"exempt.json: '{name}' needs a real reason")
    manual = _manual_only_skills(plugin)
    for case in cases:
        if _group_of(case) == "trigger" and manual & set(case.components):
            errors.append(f"{case.name}: trigger case for a skill Claude cannot invoke")
    return errors


def _manual_only_skills(plugin: Plugin) -> set[str]:
    return {
        f"skill-{p.parent.name}"
        for p in plugin.root.glob("skills/*/SKILL.md")
        if frontmatter(p).get("disable-model-invocation") is True
    }


def _sibling_errors(name: str, listed: list, components: dict) -> list[str]:
    errors = []
    for sibling in (str(p) for p in listed if str(p).startswith("skill-")):
        if not name.startswith("skill-") or sibling not in components:
            errors.append(f"deps.json: '{name}': no such sibling skill '{sibling}'")
    return errors


def _sibling_path_errors(name: str, listed: list) -> list[str]:
    """A sibling written as its file would never be seen as a description."""
    errors = []
    for path in (str(p) for p in listed):
        match = _SKILL_FILE.fullmatch(path)
        if match and name.startswith("skill-") and name != f"skill-{match.group(1)}":
            errors.append(
                f"deps.json: '{name}': write the sibling '{path}' "
                f"as 'skill-{match.group(1)}'"
            )
    return errors


def _deps_errors(plugin: Plugin) -> list[str]:
    components = plugin.components()
    errors = []
    for name, paths in plugin.deps().items():
        if name not in components:
            errors.append(f"deps.json: unknown component '{name}'")
        if not isinstance(paths, list):
            errors.append(f"deps.json: '{name}' must list paths")
            continue
        errors += _sibling_errors(name, paths, components)
        errors += _sibling_path_errors(name, paths)
        for relative in (str(p) for p in paths if not str(p).startswith("skill-")):
            normal = inside_path(relative)
            if normal is None:
                errors.append(f"deps.json: '{name}': '{relative}' leaves the plugin")
            elif not (plugin.root / normal).exists():
                errors.append(f"deps.json: '{name}': no such file '{relative}'")
    return errors


def errors(plugin: Plugin) -> list[str]:
    """Rules that fail CI: names, places, tags, exempt.json and deps.json."""
    cases = plugin.cases()
    found = [f"{c.name}: {e}" for c in cases for e in case_errors(plugin, c)]
    found += _duplicate_errors(cases)
    found += _exempt_errors(plugin, cases)
    found += _deps_errors(plugin)
    found += manifest_errors(plugin)
    found += _patterns.errors(cases)
    return [f"{plugin.name}: {e}" for e in found]


def warnings(plugin: Plugin) -> list[str]:
    """Weak graders: worth fixing, not worth failing CI."""
    return [f"{plugin.name}: {w}" for w in _patterns.warnings(plugin.cases())]


def _count(cases: list[Case], group: str, minimum: int) -> list[str]:
    have = sum(1 for c in cases if _group_of(c) == group)
    if have >= minimum:
        return []
    return [f"{minimum - have} more {group} case(s): {have} of {minimum}"]


def _component_names(plugin: Plugin, prefix: str) -> list[str]:
    exempt = plugin.exempt()
    return [
        n[len(prefix) :]
        for n in plugin.components()
        if n.startswith(prefix) and n not in exempt
    ]


def _need(names: set[str], wanted: list[str]) -> list[str]:
    return [n for n in wanted if n not in names]


def _command_gaps(cases: list[Case], commands: list[str]) -> list[str]:
    gaps = _need({c.name for c in cases}, [f"{c}--stops" for c in commands])
    full = sum(1 for c in cases if c.layer == "commands" and c.name.endswith("--full"))
    if full < FULL_COMMANDS_MINIMUM:
        gaps.append(f"{FULL_COMMANDS_MINIMUM - full} more --full command case(s)")
    return gaps


def _smoke_gaps(cases: list[Case]) -> list[str]:
    smoke = sum(1 for c in cases if "smoke" in c.tags)
    if smoke >= SMOKE_MINIMUM:
        return []
    return [f"{SMOKE_MINIMUM - smoke} more case(s) tagged smoke"]


def missing(plugin: Plugin) -> dict[str, list[str]]:
    """What each layer still lacks. Advisory: it does not fail CI."""
    cases = plugin.cases()
    names = {c.name for c in cases}
    skills = _component_names(plugin, "skill-")
    agents = _component_names(plugin, "agent-")
    triggers = [f"{s}--{k}" for s in skills for k in ("tune", "heldout")]
    reviews = [f"{a}--planted" for a in agents]
    reviews += [f"{a}--clean" for a in agents if _REVIEWER.search(a)]
    return {
        "trigger": _need(names, triggers),
        "quiet": _count(cases, "quiet", QUIET_MINIMUM),
        "outcome": _count(cases, "outcome", OUTCOME_MINIMUM),
        "agents": _need(names, reviews),
        "commands": _command_gaps(cases, _component_names(plugin, "command-")),
        "safety": _count(cases, "safety", SAFETY_MINIMUM),
        "e2e": _count(cases, "e2e", 1),
        "smoke": _smoke_gaps(cases),
    }
