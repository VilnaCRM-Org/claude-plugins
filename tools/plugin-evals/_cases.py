"""Plugins, their components and their eval cases, as read from disk.

Shared by every script in tools/plugin-evals. The case format is described in
specs/autonomous/2026-12-22-plugin-evals/authoring.md.
"""

from __future__ import annotations

import dataclasses
import json
import pathlib
from typing import Any

import yaml

LAYERS = ("trigger", "outcome", "agents", "commands", "safety", "e2e")
COMPONENT_PREFIXES = ("skill-", "agent-", "command-")
# Directories below evals/ that never hold cases.
_NOT_CASES = ("results", "mocks")
# Parts of a plugin that do not change how Claude behaves with it loaded.
_INERT_DIRS = ("evals", "tests", "docs", "__pycache__")
_INERT_FILES = ("README.md", "THIRD_PARTY_NOTICES.md")
# Neutral on purpose: an agent under test can see this name on its PATH.
STUB_DIR_PREFIX = ".bin-"


class EvalError(Exception):
    """A problem with the repository or the environment, fit to show as is."""


def read_text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def read_json(path: pathlib.Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(read_text(path))
    except ValueError as exc:
        raise EvalError(f"{path}: invalid JSON: {exc}") from exc


def read_object(path: pathlib.Path) -> dict[str, Any]:
    """A JSON object from ``path``, or an empty one when the file is absent."""
    data = read_json(path, {})
    if not isinstance(data, dict):
        raise EvalError(f"{path}: expected a JSON object")
    return data


def parse_mapping(text: str, path: pathlib.Path) -> dict:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise EvalError(f"{path}: invalid YAML: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise EvalError(f"{path}: expected a YAML mapping")
    return data


def frontmatter(path: pathlib.Path) -> dict:
    """The YAML block between the leading ``---`` lines, or an empty dict."""
    lines = read_text(path).splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return {}
    end = lines.index("---", 1)
    return parse_mapping("\n".join(lines[1:end]), path)


@dataclasses.dataclass(frozen=True)
class Case:
    """One eval case directory."""

    name: str
    layer: str
    path: pathlib.Path
    tags: tuple[str, ...]
    allowed_tools: tuple[str, ...]
    scaffold: bool
    graders: tuple[dict, ...]
    declared_names: tuple[str, ...]
    scaffold_script: str = ""

    @property
    def components(self) -> tuple[str, ...]:
        return tuple(t for t in self.tags if t.startswith(COMPONENT_PREFIXES))

    @property
    def group(self) -> str:
        """The coverage layer: quiet cases count apart from trigger cases."""
        return "quiet" if "quiet" in self.tags else self.layer


def _strings(value: object, path: pathlib.Path, key: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise EvalError(f"{path}: {key} must be a list of strings")
    return tuple(str(v) for v in value)


def _graders(path: pathlib.Path, spec: dict) -> tuple[dict, ...]:
    listed = [g for g in spec.get("graders") or [] if isinstance(g, dict)]
    files = [frontmatter(f) for f in sorted(path.glob("graders/*.md"))]
    return tuple(listed + files)


def load_case(path: pathlib.Path, layer: str) -> Case:
    prompt = path / "prompt.md"
    spec_file = path / "case.yaml"
    head = frontmatter(prompt) if prompt.is_file() else {}
    spec = parse_mapping(read_text(spec_file), spec_file) if spec_file.is_file() else {}
    execution = spec.get("execution") or {}
    context = spec.get("context") or {}
    tags = head.get("tags", spec.get("tags"))
    tools = head.get("allowed_tools", execution.get("allowed_tools"))
    names = [d["name"] for d in (head, spec) if "name" in d]
    return Case(
        name=path.name,
        layer=layer,
        path=path,
        tags=_strings(tags, path, "tags"),
        allowed_tools=_strings(tools, path, "allowed_tools"),
        scaffold=bool(context.get("scaffold_script")),
        graders=_graders(path, spec),
        declared_names=tuple(str(n) for n in names),
        scaffold_script=str(context.get("scaffold_script") or ""),
    )


def is_case_dir(path: pathlib.Path) -> bool:
    return (path / "prompt.md").is_file() or (path / "case.yaml").is_file()


def _walk_cases(directory: pathlib.Path, layer: str) -> list[Case]:
    if is_case_dir(directory):
        return [load_case(directory, layer)]
    found: list[Case] = []
    for child in sorted(p for p in directory.iterdir() if p.is_dir()):
        found += _walk_cases(child, layer)
    return found


@dataclasses.dataclass(frozen=True)
class Plugin:
    """One directory under plugins/."""

    name: str
    root: pathlib.Path

    @property
    def evals(self) -> pathlib.Path:
        return self.root / "evals"

    @property
    def record_path(self) -> pathlib.Path:
        return self.evals / "record.json"

    def cases(self) -> list[Case]:
        if not self.evals.is_dir():
            return []
        found: list[Case] = []
        for top in sorted(p for p in self.evals.iterdir() if p.is_dir()):
            if top.name not in _NOT_CASES:
                found += _walk_cases(top, top.name)
        return found

    def components(self) -> dict[str, pathlib.Path]:
        """``skill-x`` / ``agent-x`` / ``command-x`` to its directory or file."""
        found = {
            f"skill-{p.parent.name}": p.parent
            for p in sorted(self.root.glob("skills/*/SKILL.md"))
        }
        for kind in ("agent", "command"):
            for path in sorted(self.root.glob(f"{kind}s/*.md")):
                found[f"{kind}-{path.stem}"] = path
        return found

    def files(self, path: pathlib.Path) -> list[pathlib.Path]:
        if path.is_file():
            return [path]
        return sorted(
            p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts
        )

    def is_behavior_path(self, relative: str) -> bool:
        parts = pathlib.PurePosixPath(relative).parts
        if not parts or parts[0] in _INERT_DIRS or "__pycache__" in parts:
            return False
        if parts[0].startswith(STUB_DIR_PREFIX):
            return False
        return relative not in _INERT_FILES

    def behavior_files(self) -> list[pathlib.Path]:
        return [
            p
            for p in self.files(self.root)
            if self.is_behavior_path(p.relative_to(self.root).as_posix())
        ]

    def deps(self) -> dict[str, Any]:
        return read_object(self.evals / "deps.json")

    def siblings(self, skill: str) -> list[str]:
        """Skills that ``deps.json`` lists beside ``skill-<name>``."""
        listed = self.deps().get(f"skill-{skill}", [])
        return [s[len("skill-") :] for s in listed if str(s).startswith("skill-")]

    def shared_paths(self, component: str) -> list[str]:
        """The files and directories ``deps.json`` lists for a component."""
        listed = self.deps().get(component, [])
        return [p for p in listed if not str(p).startswith("skill-")]

    def rerouted(self, skills: set[str]) -> set[str]:
        """Skills whose trigger cases a new description of ``skills`` can move.

        Siblings compete for the same prompts, so an entry counts both ways:
        the skills that ``skills`` list, and the skills that list one of them.
        """
        listing = {
            name[len("skill-") :]
            for name in self.deps()
            if name.startswith("skill-")
            and skills.intersection(self.siblings(name[len("skill-") :]))
        }
        return skills.union(listing, *(self.siblings(s) for s in skills))

    def exempt(self) -> dict[str, Any]:
        return read_object(self.evals / "exempt.json")

    def descriptions(self) -> dict[str, str]:
        return {
            p.parent.name: str(frontmatter(p).get("description", ""))
            for p in sorted(self.root.glob("skills/*/SKILL.md"))
        }


def load_plugins(root: pathlib.Path, names: list[str] | None = None) -> list[Plugin]:
    found = {
        p.parent.parent.name: Plugin(p.parent.parent.name, p.parent.parent)
        for p in sorted(root.glob("plugins/*/.claude-plugin/plugin.json"))
    }
    if not names:
        return list(found.values())
    unknown = sorted(set(names) - set(found))
    if unknown:
        raise EvalError(f"unknown plugin: {', '.join(unknown)}")
    return [found[n] for n in names]
