"""Check the documentation set: links, removed names, indexes, named files (NFR-16)."""

from __future__ import annotations

import json
import pathlib
import re
import sys
import tempfile
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

ROOTS = ("README.md", "docs", "commands", "agents", "skills")
FENCE = re.compile(r"^(```|~~~)")
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
SCRIPT_TOKEN = re.compile(
    r"(?<![\w.-])((?:scripts|tests)/(?:ledger_reference/)?[a-z][a-z0-9_]*\.py)\b"
    r"|(?<![\w/.-])([a-z][a-z0-9_]*\.py)\b"
)
# A marker comment such as ``<!-- do-sdlc-state -->`` is not a command.
COMMAND_TOKEN = re.compile(r"(?<![\w/.-])(?<!<!-- )(do-sdlc(?:-[a-z]+)?)(?![\w-])")
KEY_TOKEN = re.compile(r"`([a-z_]+(?:\.[a-z_*]+|\.<[a-z_]+>)+)`(?!\w)")
FILE_SUFFIXES = frozenset({"yaml", "yml", "json", "md", "py", "html", "sh", "toml"})
NAME_TOKEN = re.compile(
    r"`([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`\s+(?:agent|skill)s?\b"
    r"|\b(?:agent|skill)s?\s+`([a-z][a-z0-9]*(?:-[a-z0-9]+)*)`"
)
# Companion skills and tools that the documents name but this plugin does not ship.
OUTSIDE_NAMES = frozenset(
    {
        "go-feature-flag",
        "openfeature",
        "pulumi-best-practices",
        "pulumi-component",
        "cloudflare-one",
        "tools",
        "victoriametrics-cardinality-analysis",
    }
)
QUALITY_KEYS = frozenset(validate_profile.QUALITY_CEILINGS) | {
    "required_gates",
    "conditional_gates",
    "crd_families",
    "max_qa_minutes",
}
MAKE_KEYS = frozenset(validate_profile.MAKE_KEYS + validate_profile.EXTRA_MAKE_KEYS)
PROFILE_TOPS = validate_profile.REQUIRED_KEYS | validate_profile.OPTIONAL_KEYS
CONTRACT_TOKEN = re.compile(r"contract/([A-Za-z0-9_.-]+\.(?:yml|json))")
SKILL_PATH = re.compile(r"skills/([a-z0-9-]+)/SKILL\.md")
OWNED = {
    "README.md",
    "docs/migration-from-0.1.md",
    "docs/gitops-write-path.md",
    "docs/profile-schema.md",
    "docs/testing/test-cases.md",
    "docs/testing/test-plan.md",
    "docs/testing/test-strategy.md",
}
MANIFEST = json.loads((PLUGIN / "tests/component_manifest.json").read_text("utf-8"))


def documents() -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    for root in ROOTS:
        base = PLUGIN / root
        found.extend([base] if base.is_file() else sorted(base.rglob("*.md")))
    return found


def prose(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def outside_fences(text: str) -> list[str]:
    lines, inside = [], False
    for line in text.splitlines():
        if FENCE.match(line.lstrip()):
            inside = not inside
        elif not inside:
            lines.append(line)
    return lines


def slug(heading: str) -> str:
    text = re.sub(r"[`*_]", "", heading).lower()
    return re.sub(r"[^\w\- ]", "", text).strip().replace(" ", "-")


def anchors(path: pathlib.Path) -> set[str]:
    found = set()
    for line in outside_fences(prose(path)):
        match = HEADING.match(line)
        if match:
            found.add(slug(match.group(1)))
    return found


def retired_names() -> set[str]:
    names = set()
    for item in MANIFEST["retiring"]:
        path = pathlib.Path(item["path"])
        names.add(path.parent.name if item["kind"] == "skill" else path.stem)
    return names | {pathlib.Path(path).stem for path in MANIFEST["retired_documents"]}


def _merged(items: list) -> object:
    """The keys of a list of mappings as one mapping; a list of scalars has none."""
    merged: dict = {}
    for item in items:
        if isinstance(item, dict):
            for key, value in item.items():
                merged.setdefault(key, value)
    return merged


def _walk_contract(node: object, parts: list[str]) -> bool:
    for part in parts:
        if part == "*" or part.startswith("<"):
            return True
        if isinstance(node, list):
            node = _merged(node)
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def unknown_keys(text: str, contract: dict) -> list[str]:
    """Dotted contract or profile keys that the text names and no schema holds."""
    bad = []
    for token in sorted(set(KEY_TOKEN.findall(text))):
        head, *rest = token.split(".")
        if rest[-1] in FILE_SUFFIXES:
            continue  # a file name, not a key
        if head == "make":
            ok = rest[0] in MAKE_KEYS or rest[0] == "*" or rest[0].startswith("<")
        elif head == "quality":
            ok = rest[0] in QUALITY_KEYS or rest[0] == "*"
        elif head == "contract":
            ok = _walk_contract(contract, rest)
        elif head in PROFILE_TOPS:
            ok = True
        elif head in contract:
            ok = _walk_contract(contract, [head, *rest])
        else:
            ok = True  # not a key of either schema: a file, a module, a host
        if not ok:
            bad.append(token)
    return bad


def unknown_names(text: str, root: pathlib.Path) -> list[str]:
    """Agent and skill names that the text names and the plugin does not hold."""
    known = {p.stem for p in (root / "agents").glob("*.md")}
    known |= {p.parent.name for p in (root / "skills").glob("*/SKILL.md")}
    found = {a or b for a, b in NAME_TOKEN.findall(text)}
    found |= set(SKILL_PATH.findall(text))
    return sorted(found - known - OUTSIDE_NAMES)


def unknown_scripts(text: str, root: pathlib.Path) -> list[str]:
    known = {p.name for p in (root / "scripts").glob("*.py")}
    known |= {p.name for p in (root / "tests").glob("*.py")}
    known |= {p.name for p in (root / "tests/ledger_reference").glob("*.py")}
    # The synced review-gate skill ships its checker beside its own SKILL.md.
    own = list((root / "skills").glob("*/scripts/*.py"))
    known |= {p.name for p in own}
    bad = []
    for token in sorted({a or b for a, b in SCRIPT_TOKEN.findall(text)}):
        if "/" in token:
            if not (root / token).is_file() and not list(
                (root / "skills").glob(f"*/{token}")
            ):
                bad.append(token)
        elif token not in known:
            bad.append(token)
    return bad


def unknown_commands(text: str, root: pathlib.Path) -> list[str]:
    commands = {p.stem for p in (root / "commands").glob("*.md")}
    return sorted(set(COMMAND_TOKEN.findall(text)) - commands)


def platform_contract() -> dict:
    return miniyaml.loads(
        (PLUGIN / "contract/platform-contract.yml").read_text(encoding="utf-8")
    )


class LinkTests(unittest.TestCase):
    def test_every_relative_link_resolves(self) -> None:
        dead = []
        for path in documents():
            for line in outside_fences(prose(path)):
                for target in LINK.findall(line):
                    if re.match(r"[a-z]+:", target):
                        continue
                    name, _, fragment = target.partition("#")
                    resolved = (path.parent / name).resolve() if name else path
                    if not resolved.exists():
                        dead.append(f"{path.relative_to(PLUGIN)}: {target}")
                    elif fragment and resolved.suffix == ".md":
                        if fragment not in anchors(resolved):
                            dead.append(f"{path.relative_to(PLUGIN)}: {target}")
        self.assertEqual(dead, [])


class TokenTests(unittest.TestCase):
    def test_no_removed_name_appears(self) -> None:
        names = retired_names()
        self.assertEqual(len(names), 8)
        found = []
        for path in documents():
            text = prose(path)
            found += [
                f"{path.relative_to(PLUGIN)}: {name}" for name in names if name in text
            ]
        self.assertEqual(found, [])

    def test_the_retired_json_profile_appears_only_in_the_migration_document(
        self,
    ) -> None:
        old = "devops-sdlc" + ".json"
        found = [
            path.relative_to(PLUGIN).as_posix()
            for path in documents()
            if old in prose(path)
        ]
        self.assertEqual(
            sorted(found),
            ["commands/do-sdlc-setup.md", "docs/migration-from-0.1.md"],
        )

    def test_every_named_script_exists(self) -> None:
        missing = [
            f"{path.relative_to(PLUGIN)}: {token}"
            for path in documents()
            for token in unknown_scripts(prose(path), PLUGIN)
        ]
        self.assertEqual(missing, [])

    def test_every_named_command_exists(self) -> None:
        self.assertEqual(len(list((PLUGIN / "commands").glob("*.md"))), 9)
        missing = [
            f"{path.relative_to(PLUGIN)}: {token}"
            for path in documents()
            for token in unknown_commands(prose(path), PLUGIN)
        ]
        self.assertEqual(missing, [])

    def test_every_named_agent_and_skill_exists(self) -> None:
        missing = [
            f"{path.relative_to(PLUGIN)}: {token}"
            for path in documents()
            for token in unknown_names(prose(path), PLUGIN)
        ]
        self.assertEqual(missing, [])

    def test_every_named_contract_or_profile_key_exists(self) -> None:
        contract = platform_contract()
        missing = [
            f"{path.relative_to(PLUGIN)}: {token}"
            for path in documents()
            for token in unknown_keys(prose(path), contract)
        ]
        self.assertEqual(missing, [])

    def test_bogus_names_of_every_kind_are_reported(self) -> None:
        text = (
            "Run `scripts/nonexistent_tool.py` and `tests/ghost_test.py`, "
            "then do-sdlc-bogus or /devops-sdlc:do-sdlc-phantom. "
            "Keys `contract.no_such_key`, `make.no_such_key`, `quality.nope`, "
            "`stack.no_such_key`, `contract.stack.commands.no_such_key`. "
            "The `ghost-reviewer` agent and skill `ghost-skill` "
            "and skills/ghost-path/SKILL.md."
        )
        contract = platform_contract()
        self.assertEqual(
            unknown_scripts(text, PLUGIN),
            ["scripts/nonexistent_tool.py", "tests/ghost_test.py"],
        )
        self.assertEqual(
            unknown_commands(text, PLUGIN), ["do-sdlc-bogus", "do-sdlc-phantom"]
        )
        self.assertEqual(
            unknown_keys(text, contract),
            [
                "contract.no_such_key",
                "contract.stack.commands.no_such_key",
                "make.no_such_key",
                "quality.nope",
                "stack.no_such_key",
            ],
        )
        self.assertEqual(
            unknown_names(text, PLUGIN), ["ghost-path", "ghost-reviewer", "ghost-skill"]
        )

    def test_real_names_and_wildcards_are_accepted(self) -> None:
        text = (
            "`scripts/validate_profile.py` `make.*` `make.stack_test` "
            "`make.<key>` `quality.required_gates` `stack.status` "
            "`contract.stack.status` `contract.stack.commands.name` "
            "`observability.endpoints.<env>` "
            "`os.replace` `fr-nfr-reviewer` agent, skill `k3s-cluster`, "
            "`go-feature-flag` skill, do-sdlc and `/devops-sdlc:do-sdlc-qa`."
        )
        self.assertEqual(unknown_scripts(text, PLUGIN), [])
        self.assertEqual(unknown_commands(text, PLUGIN), [])
        self.assertEqual(unknown_keys(text, platform_contract()), [])
        self.assertEqual(unknown_names(text, PLUGIN), [])

    def test_a_scratch_plugin_root_reports_its_own_missing_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for sub in (
                "scripts",
                "commands",
                "agents",
                "skills/real",
                "tests/ledger_reference",
            ):
                (root / sub).mkdir(parents=True)
            (root / "scripts/real.py").write_text("", encoding="utf-8")
            (root / "commands/do-sdlc.md").write_text("", encoding="utf-8")
            (root / "agents/real-agent.md").write_text("", encoding="utf-8")
            (root / "skills/real/SKILL.md").write_text("", encoding="utf-8")
            text = "`real.py` `scripts/real.py` do-sdlc `real-agent` agent skill `real`"
            self.assertEqual(unknown_scripts(text, root), [])
            self.assertEqual(unknown_commands(text, root), [])
            self.assertEqual(unknown_names(text, root), [])
            self.assertEqual(unknown_scripts("`gone.py`", root), ["gone.py"])

    def test_every_named_contract_file_exists(self) -> None:
        missing = []
        for path in documents():
            for name in sorted(set(CONTRACT_TOKEN.findall(prose(path)))):
                if not (PLUGIN / "contract" / name).is_file():
                    missing.append(f"{path.relative_to(PLUGIN)}: contract/{name}")
        self.assertEqual(missing, [])

    def test_the_platform_document_keeps_its_headline_keys(self) -> None:
        text = prose(PLUGIN / "docs/platform-contract.md")
        contract = platform_contract()
        self.assertIn("contract_version", text)
        self.assertIn("contract_version", contract)
        self.assertIn("status", contract["stack"])
        self.assertIn("stack.status", text)


class IndexTests(unittest.TestCase):
    def test_every_document_is_referenced_from_the_readme_index(self) -> None:
        readme = prose(PLUGIN / "README.md")
        unreferenced = []
        for path in sorted((PLUGIN / "docs").rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(PLUGIN).as_posix()
            if path.suffix == ".md" and f"]({rel})" not in readme:
                unreferenced.append(rel)
            if path.suffix != ".md":
                siblings = [d for d in documents() if path.name in prose(d)]
                if not siblings:
                    unreferenced.append(rel)
        self.assertEqual(unreferenced, [])

    def test_every_skill_and_agent_is_in_a_guide(self) -> None:
        guides = prose(PLUGIN / "skills/SKILL-DECISION-GUIDE.md") + prose(
            PLUGIN / "skills/AI-AGENT-GUIDE.md"
        )
        names = [p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md")]
        names += [p.stem for p in (PLUGIN / "agents").glob("*.md")]
        self.assertEqual(len(names), 48)
        self.assertEqual([n for n in names if n not in guides], [])


class ContentTests(unittest.TestCase):
    def test_the_readme_describes_the_new_flow_and_records(self) -> None:
        text = " ".join(prose(PLUGIN / "README.md").split())
        for needle in (
            "result record",
            "platform contract",
            "GitOps write path",
            "scale rule",
            "profile",
            "schema version 2",
            "migration",
            "BMAD FR/NFR Review Gate",
            "required check",
            "Kubernetes",
            "Argo CD",
            "Argo Rollouts",
            "GO Feature Flag",
            "k3d",
            "Tilt",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_the_gate_is_documented_for_every_governed_repository(self) -> None:
        text = " ".join(prose(PLUGIN / "docs/gitops-write-path.md").split())
        self.assertIn(
            "required check on the plugin repository and on every governed", text
        )
        self.assertIn("`BMAD FR/NFR Review Gate`", text)

    def test_the_migration_document_lists_steps_and_dropped_values(self) -> None:
        text = prose(PLUGIN / "docs/migration-from-0.1.md")
        self.assertIn("\n## Steps\n", text)
        self.assertIn("\n## Dropped values\n", text)
        self.assertNotIn("Delete the JSON file", text)
        self.assertIn("stays where it is and is never read again", text)
        self.assertIn("make target name of the command says", text)
        for needle in (
            "migrate_profile.py",
            "degrade_notes",
            "Terraform and Terraspace",
            "`stack`, `account_id`, `region` and `backend`",
            "credentialed command",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

    def test_the_testing_documents_describe_roster_fixtures_catalog_and_honesty(
        self,
    ) -> None:
        strategy = prose(PLUGIN / "docs/testing/test-strategy.md")
        for heading in (
            "## The unittest roster",
            "## Fixtures and the fixtures job",
            "## Scenario catalog and replay",
            "## Honesty rules",
        ):
            with self.subTest(heading=heading):
                self.assertIn(f"\n{heading}\n", strategy)
        self.assertIn("devops-k8s-fixtures.yml", strategy)
        self.assertIn("0 of 40 rows observed", strategy)
        cases = prose(PLUGIN / "docs/testing/test-cases.md")
        scenarios = json.loads((PLUGIN / "tests/scenarios.json").read_text("utf-8"))
        for scenario in scenarios["scenarios"]:
            with self.subTest(scenario=scenario["id"]):
                self.assertIn(f"`{scenario['id']}`", cases)

    def test_markdown_lines_stay_within_400_characters(self) -> None:
        long = [
            f"{p.relative_to(PLUGIN)}:{n}"
            for p in documents()
            if p.relative_to(PLUGIN).as_posix() in OWNED
            for n, line in enumerate(prose(p).splitlines(), 1)
            if len(line) > 400 and not line.lstrip().startswith("|")
        ]
        self.assertEqual(long, [])


if __name__ == "__main__":
    unittest.main()
