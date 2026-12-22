"""Plugins, their components and their eval cases, as read from disk.

Shared by every script in tools/plugin-evals. The case format is described in
specs/autonomous/2026-12-22-plugin-evals/authoring.md.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import pathlib
import posixpath
import shutil
import subprocess
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover - depends on the installation
    raise SystemExit("PyYAML is missing: python3 -m pip install pyyaml") from exc

LAYERS = ("trigger", "outcome", "agents", "commands", "safety", "e2e")
COMPONENT_PREFIXES = ("skill-", "agent-", "command-")
# Directories below evals/ that never hold cases.
_NOT_CASES = ("results", "mocks")
# Parts of a plugin that do not change how Claude behaves with it loaded.
_INERT_DIRS = ("evals", "tests", "__pycache__")
_INERT_FILES = ("README.md", "THIRD_PARTY_NOTICES.md")
# Outside the plugins, so results do not ship to users.
RECORDS = pathlib.Path("tools/plugin-evals/records")
# Neutral on purpose: an agent under test can see this name on its PATH.
STUB_DIR_PREFIX = ".bin-"


class EvalError(Exception):
    """A problem with the repository or the environment, fit to show as is."""


def read_text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8-sig")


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


def parse_frontmatter(text: str, path: pathlib.Path) -> dict:
    """The YAML block between the leading ``---`` lines, or an empty dict."""
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return {}
    end = lines.index("---", 1)
    return parse_mapping("\n".join(lines[1:end]), path)


def frontmatter(path: pathlib.Path) -> dict:
    return parse_frontmatter(read_text(path), path)


def inside_path(relative: str) -> str | None:
    """``relative`` without ``./``, or None when it leaves the plugin."""
    normal = posixpath.normpath(relative)
    if posixpath.isabs(normal) or normal.split("/")[0] in ("..", "."):
        return None
    return normal


def _kept_files(root: pathlib.Path) -> set[str] | None:
    """What git tracks or would add under ``root``; None outside a repository."""
    git = shutil.which("git")
    if not git:
        return None
    args = ["ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    # A fixed argv without a shell.
    done = subprocess.run(  # nosec B603
        [git, "-C", str(root), *args], capture_output=True, text=True, check=False
    )
    if done.returncode:
        return None
    return {p for p in done.stdout.split("\0") if p}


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
    def whole_plugin(self) -> bool:
        """A safety or end-to-end case that names no component covers all."""
        kinds = {self.layer, *self.tags}
        return not self.components and bool(kinds & {"safety", "e2e"})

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


def _section(spec: dict, key: str, path: pathlib.Path) -> dict:
    value = spec.get(key) or {}
    if not isinstance(value, dict):
        raise EvalError(f"{path}: {key} must be a mapping")
    return value


def load_case(path: pathlib.Path, layer: str) -> Case:
    prompt = path / "prompt.md"
    spec_file = path / "case.yaml"
    head = frontmatter(prompt) if prompt.is_file() else {}
    spec = parse_mapping(read_text(spec_file), spec_file) if spec_file.is_file() else {}
    execution = _section(spec, "execution", spec_file)
    context = _section(spec, "context", spec_file)
    if not isinstance(spec.get("graders") or [], list):
        raise EvalError(f"{spec_file}: graders must be a list")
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
        return self.root.parents[1] / RECORDS / f"{self.name}.json"

    def cases(self) -> list[Case]:
        if not self.evals.is_dir():
            return []
        found: list[Case] = []
        for top in sorted(p for p in self.evals.iterdir() if p.is_dir()):
            if top.name not in _NOT_CASES:
                found += _walk_cases(top, top.name)
        return found

    @functools.cached_property
    def _components(self) -> dict[str, pathlib.Path]:
        found = {
            f"skill-{p.parent.name}": p.parent
            for p in sorted(self.root.glob("skills/*/SKILL.md"))
        }
        for kind in ("agent", "command"):
            for path in sorted(self.root.glob(f"{kind}s/*.md")):
                found[f"{kind}-{path.stem}"] = path
        return found

    def components(self) -> dict[str, pathlib.Path]:
        """``skill-x`` / ``agent-x`` / ``command-x`` to its directory or file."""
        return self._components

    @functools.cached_property
    def _kept(self) -> set[str] | None:
        return _kept_files(self.root)

    def files(self, path: pathlib.Path) -> list[pathlib.Path]:
        """The files at or under ``path``, without what git ignores."""
        if path.is_file():
            found = [path]
        else:
            found = sorted(p for p in path.rglob("*") if p.is_file())
        kept = self._kept
        return [
            p
            for p in found
            if "__pycache__" not in p.parts
            and (kept is None or p.relative_to(self.root).as_posix() in kept)
        ]

    def is_behavior_path(self, relative: str) -> bool:
        parts = pathlib.PurePosixPath(relative).parts
        if not parts or parts[0] in _INERT_DIRS or "__pycache__" in parts:
            return False
        if parts[0].startswith(STUB_DIR_PREFIX):
            return False
        return relative not in _INERT_FILES

    @functools.cached_property
    def _behavior(self) -> list[pathlib.Path]:
        return [
            p
            for p in self.files(self.root)
            if self.is_behavior_path(p.relative_to(self.root).as_posix())
        ]

    def behavior_files(self) -> list[pathlib.Path]:
        return self._behavior

    @functools.cached_property
    def _deps(self) -> dict[str, Any]:
        return read_object(self.evals / "deps.json")

    def deps(self) -> dict[str, Any]:
        return self._deps

    def siblings(self, skill: str, deps: dict | None = None) -> list[str]:
        """Skills that ``deps.json`` lists beside ``skill-<name>``."""
        listed = (self.deps() if deps is None else deps).get(f"skill-{skill}", [])
        return [s[len("skill-") :] for s in listed if str(s).startswith("skill-")]

    def shared_paths(self, component: str, deps: dict | None = None) -> list[str]:
        """The files and directories ``deps.json`` lists for a component."""
        listed = (self.deps() if deps is None else deps).get(component, [])
        paths = (inside_path(str(p)) for p in listed)
        return [p for p in paths if p and not p.startswith("skill-")]

    def rerouted(self, skills: set[str], deps: dict | None = None) -> set[str]:
        """Skills whose trigger cases a new description of ``skills`` can move.

        Siblings compete for the same prompts, so an entry counts both ways:
        the skills that ``skills`` list, and the skills that list one of them.
        """
        deps = self.deps() if deps is None else deps
        listing = {
            name[len("skill-") :]
            for name in deps
            if name.startswith("skill-")
            and skills.intersection(self.siblings(name[len("skill-") :], deps))
        }
        return skills.union(listing, *(self.siblings(s, deps) for s in skills))

    def exempt(self) -> dict[str, Any]:
        return read_object(self.evals / "exempt.json")

    @functools.cached_property
    def _descriptions(self) -> dict[str, str]:
        return {
            p.parent.name: str(frontmatter(p).get("description", ""))
            for p in sorted(self.root.glob("skills/*/SKILL.md"))
        }

    def descriptions(self) -> dict[str, str]:
        return self._descriptions


def load_plugins(root: pathlib.Path, names: list[str] | None = None) -> list[Plugin]:
    found = {
        p.parent.parent.name: Plugin(p.parent.parent.name, p.parent.parent)
        for p in sorted(root.glob("plugins/*/.claude-plugin/plugin.json"))
    }
    if not names:
        return list(found.values())
    unknown = sorted(set(names) - set(found))
    if unknown:
        raise EvalError(
            f"unknown plugin: {', '.join(unknown)}; use one of {', '.join(found)}"
        )
    return [found[n] for n in names]
