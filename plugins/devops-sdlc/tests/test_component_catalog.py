"""Tests of the component catalog schema, validate, show and guide-rows (Story 8.5)."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(PLUGIN / "tests"))

import component_catalog  # noqa: E402
import crd_cases  # noqa: E402
import fixtures_runner  # noqa: E402
import miniyaml  # noqa: E402

SCRIPT = PLUGIN / "scripts" / "component_catalog.py"
ORG_IDS = PLUGIN / "tests" / "fixtures" / "org-plan-ids.txt"
SKILLS = ("alpha", "beta")
Mutator = Callable[[dict[str, Any]], None]


def make_entry(number: int) -> dict[str, Any]:
    return {
        "id": f"C-{number:02d}",
        "name": f"Component {number}",
        "layer": f"L{(number - 1) // 5 + 1}",
        "delivery": ["AD"],
        "phase": ["P1"],
        "owner_repo": "bootstrap-infrastructure",
        "version_source": f"platform/versions.yaml key comp{number}",
        "org": {"fr": ["FR-1"], "adr": [], "epic": ["E1"], "story": ["S1.1"]},
        "globs": [f"platform/c{number:02d}/**"],
        "kinds": ["Application"],
        "addons": [],
        "owning_skill": SKILLS[number % 2],
        "needs": {f"N{n}": "Y" for n in range(1, 11)},
        "apply_owner": {},
        "proof": ["G1", "G2"],
        "drills": [],
        "state": "defined",
        "data_state": "none",
        "after_spike": "",
        "human_steps": [],
    }


def make_catalog() -> dict[str, Any]:
    return {
        "catalog_version": 1,
        "crd_families": [
            {"name": "argo-cd", "group": "argoproj.io", "kinds": ["Application"]},
            {"name": "plain", "kinds": ["Plan"]},
        ],
        "non_component_globs": ["docs/**", "tests/**"],
        "components": [make_entry(n) for n in range(1, 38)],
    }


def layout_text() -> str:
    rows = [f"platform/c{n:02d}/values.yaml" for n in range(1, 38)]
    return "# layout\n" + "\n".join([*rows, "docs/readme.md", ""])


class Workspace:
    """A temporary folder with a generated catalog, manifest, skills and layout."""

    def __init__(self, test: unittest.TestCase) -> None:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = self.root / "catalog.yml"
        self.manifest = self.root / "manifest.json"
        self.skills = self.root / "skills"
        self.layout = self.root / "layout.txt"
        self.org = self.root / "org.txt"
        for skill in SKILLS:
            (self.skills / skill).mkdir(parents=True)
        (self.skills / "alpha" / "SKILL.md").write_text(
            '---\nname: alpha\ndescription: "Use when alpha changes."\n---\n\n# A\n',
            encoding="utf-8",
        )
        (self.skills / "beta" / "SKILL.md").write_text("# no front matter\n")
        items = [{"path": f"skills/{s}/SKILL.md", "kind": "skill"} for s in SKILLS]
        items.append({"path": "agents/x.md", "kind": "agent"})
        self.manifest.write_text(json.dumps({"additions": items}), encoding="utf-8")
        self.layout.write_text(layout_text(), encoding="utf-8")
        self.org.write_text("FR-1, E1\nS1.1\n# note\nS9.9\n", encoding="utf-8")
        self.write(make_catalog())

    def write(self, data: Any) -> None:
        self.catalog.write_text(miniyaml.dumps(data), encoding="utf-8")

    def args(self, command: str, *extra: str) -> list[str]:
        base = ["--catalog", str(self.catalog)]
        if command == "validate":
            base += ["--manifest", str(self.manifest)]
        if command != "show":
            base += ["--skills-dir", str(self.skills)]
        return [command, *base, *extra]


def run_cli(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = component_catalog.main(list(arguments))
        except SystemExit as exit_:
            code = int(exit_.code or 0)
    return code, out.getvalue(), err.getvalue()


def comp(data: dict[str, Any], number: int) -> dict[str, Any]:
    return data["components"][number - 1]


def set_key(number: int, key: str, value: Any) -> Mutator:
    def mutate(data: dict[str, Any]) -> None:
        comp(data, number)[key] = value

    return mutate


def del_key(number: int, key: str) -> Mutator:
    def mutate(data: dict[str, Any]) -> None:
        del comp(data, number)[key]

    return mutate


def set_need(number: int, need: str, value: Any) -> Mutator:
    def mutate(data: dict[str, Any]) -> None:
        comp(data, number)["needs"][need] = value

    return mutate


def set_top(key: str, value: Any) -> Mutator:
    def mutate(data: dict[str, Any]) -> None:
        data[key] = value

    return mutate


def drop_component(data: dict[str, Any]) -> None:
    del data["components"][9]


def add_component(data: dict[str, Any]) -> None:
    data["components"].append(make_entry(38))


def duplicate_component(data: dict[str, Any]) -> None:
    data["components"].append(copy.deepcopy(comp(data, 5)))


def h_without_owner(data: dict[str, Any]) -> None:
    comp(data, 6)["needs"]["N1"] = "H"


def h_agent_owner(data: dict[str, Any]) -> None:
    comp(data, 7)["needs"]["N1"] = "H"
    comp(data, 7)["apply_owner"] = {"N1": "agent"}


def glob_hits_docs(data: dict[str, Any]) -> None:
    comp(data, 8)["globs"] = ["docs/**"]


def entry_not_mapping(data: dict[str, Any]) -> None:
    data["components"][3] = "C-04"


def entry_without_id(data: dict[str, Any]) -> None:
    del comp(data, 4)["id"]


CASES: list[tuple[str, Mutator, str]] = [
    ("missing component", drop_component, "C-10: missing component"),
    ("extra component", add_component, "C-38: extra component"),
    ("duplicate id", duplicate_component, "C-05: duplicate id"),
    ("foreign skill", set_key(3, "owning_skill", "gamma"), "C-03: owning_skill gamma"),
    ("empty proof", set_key(4, "proof", []), "C-04: proof must be"),
    ("H without owner", h_without_owner, "C-06: needs.N1 is H without"),
    ("H owner agent", h_agent_owner, "C-07: apply_owner.N1 'agent'"),
    (
        "dash without reason",
        set_need(9, "N3", {"value": "-"}),
        "C-09: needs.N3 a '-' need needs a reason",
    ),
    (
        "dash with blank reason",
        set_need(9, "N3", {"value": "-", "reason": " "}),
        "C-09: needs.N3 a '-' need",
    ),
    (
        "glob matches nothing",
        set_key(2, "globs", ["nowhere/**"]),
        "C-02: glob 'nowhere/**'",
    ),
    (
        "glob hits non-component",
        glob_hits_docs,
        "C-08: glob 'docs/**' matches the non-comp",
    ),
    (
        "tentative glob not in globs",
        set_key(3, "tentative_globs", ["elsewhere/**"]),
        "C-03: tentative glob 'elsewhere/**' is not one of globs",
    ),
    (
        "tentative globs null",
        set_key(3, "tentative_globs", None),
        "C-03: tentative_globs must be a non-empty list",
    ),
    (
        "layer is a list",
        set_key(18, "layer", ["L1"]),
        "C-18: layer must be",
    ),
    (
        "layer is a mapping",
        set_key(19, "layer", {"a": 1}),
        "C-19: layer must be",
    ),
    (
        "tentative globs empty",
        set_key(3, "tentative_globs", []),
        "C-03: tentative_globs must be a non-empty list",
    ),
    ("kind in no family", set_key(11, "kinds", ["Nope"]), "C-11: kind Nope"),
    ("unknown proof", set_key(12, "proof", ["G1", "G9"]), "C-12: proof 'G9'"),
    ("empty proof entry", set_key(12, "proof", [" "]), "C-12: proof entry is empty"),
    ("unknown drill", set_key(13, "drills", ["fire"]), "C-13: drill 'fire'"),
    ("unknown key", set_key(14, "extra", 1), "C-14: unknown key extra"),
    ("missing key", del_key(15, "kinds"), "C-15: missing key kinds"),
    (
        "version literal",
        set_key(16, "version_source", "pin v1.2.3"),
        "C-16: version-shaped literal",
    ),
    ("float literal", set_key(16, "addons", [1.5]), "C-16: version-shaped literal"),
    ("bad glob chars", set_key(17, "globs", ["a/[x]"]), "C-17: glob 'a/[x]'"),
    ("absolute glob", set_key(17, "globs", ["/a"]), "C-17: glob '/a'"),
    ("parent glob", set_key(17, "globs", ["a/../b"]), "C-17: glob 'a/../b'"),
    ("empty glob list", set_key(17, "globs", []), "C-17: globs must be"),
    ("bad layer", set_key(18, "layer", "L9"), "C-18: layer must be"),
    ("bad state", set_key(18, "state", "later"), "C-18: state must be"),
    ("bad data state", set_key(18, "data_state", "x"), "C-18: data_state must be"),
    ("bad delivery", set_key(19, "delivery", ["ZZ"]), "C-19: delivery entry 'ZZ'"),
    ("empty phase", set_key(19, "phase", []), "C-19: phase must be"),
    ("blank name", set_key(20, "name", " "), "C-20: name must be"),
    ("org not mapping", set_key(21, "org", []), "C-21: org must be"),
    (
        "org list wrong",
        set_key(21, "org", {"fr": "x", "adr": [], "epic": [], "story": []}),
        "C-21: org.fr must be",
    ),
    ("kinds not list", set_key(22, "kinds", "x"), "C-22: kinds must be"),
    ("addons not list", set_key(22, "addons", "x"), "C-22: addons must be"),
    ("skill not string", set_key(23, "owning_skill", 5), "C-23: owning_skill must be"),
    ("proof not list", set_key(24, "proof", "G1"), "C-24: proof must be"),
    ("drills not list", set_key(24, "drills", "x"), "C-24: drills must be"),
    ("needs not mapping", set_key(25, "needs", []), "C-25: needs must be"),
    ("need bad value", set_need(25, "N2", "X"), "C-25: needs.N2 must be Y, H"),
    (
        "need dash extra key",
        set_need(25, "N2", {"value": "-", "reason": "r", "x": 1}),
        "C-25",
    ),
    (
        "need dash other",
        set_need(25, "N2", {"value": "?", "reason": "r"}),
        "C-25: needs.N2",
    ),
    ("owner not mapping", set_key(26, "apply_owner", []), "C-26: apply_owner must be"),
    (
        "owner for Y need",
        set_key(26, "apply_owner", {"N1": "ci"}),
        "C-26: apply_owner.N1",
    ),
    (
        "owner for odd need",
        set_key(26, "apply_owner", {"N11": "ci"}),
        "C-26: apply_owner.N11",
    ),
    ("steps not list", set_key(27, "human_steps", "x"), "C-27: human_steps must be"),
    (
        "step wrong keys",
        set_key(27, "human_steps", [{"id": "s"}]),
        "C-27: human_steps entry",
    ),
    (
        "step empty id",
        set_key(27, "human_steps", [{"id": "", "owner": "human"}]),
        "C-27: human_steps entry",
    ),
    (
        "step bad owner",
        set_key(27, "human_steps", [{"id": "s", "owner": "agent"}]),
        "C-27: human_steps entry",
    ),
    ("step not mapping", set_key(27, "human_steps", ["s"]), "C-27: human_steps entry"),
    ("spike not string", set_key(28, "after_spike", 3), "C-28: after_spike must be"),
    (
        "after-spike without id",
        set_key(28, "state", "after-spike"),
        "C-28: state after-spike",
    ),
    ("entry not mapping", entry_not_mapping, "entry 3: must be a mapping"),
    ("entry without id", entry_without_id, "entry 3: missing key id"),
    ("bad id shape", set_key(29, "id", "c-29"), "id must look like C-01"),
    (
        "catalog not a list",
        set_top("components", {}),
        "catalog: components must be a list",
    ),
    (
        "bad version",
        set_top("catalog_version", 2),
        "catalog: catalog_version must be 1",
    ),
    ("unknown top key", set_top("zzz", 1), "catalog: unknown key zzz"),
    ("families not list", set_top("crd_families", {}), "crd_families: must be a list"),
    ("family bad", set_top("crd_families", ["x"]), "crd_families[0]"),
    (
        "family extra key",
        set_top("crd_families", [{"name": "a", "kinds": [], "x": 1}]),
        "crd_families[0]",
    ),
    (
        "family bad kinds",
        set_top("crd_families", [{"name": "a", "kinds": "x"}]),
        "crd_families[0]",
    ),
    (
        "non-component not list",
        set_top("non_component_globs", "x"),
        "non_component_globs:",
    ),
    (
        "non-component bad glob",
        set_top("non_component_globs", ["/x"]),
        "non_component_globs:",
    ),
]


class ValidateCases(unittest.TestCase):
    def test_generated_catalog_is_valid(self) -> None:
        space = Workspace(self)
        code, out, err = run_cli(
            *space.args("validate", "--require-skills", "--layout", str(space.layout)),
            "--org-export",
            str(space.org),
        )
        self.assertEqual((code, out, err), (0, "VALID: 37 components, 8 layers\n", ""))

    def test_mutated_catalogs_exit_one_naming_the_id(self) -> None:
        self.assertGreaterEqual(len(CASES), 12)
        for label, mutate, expected in CASES:
            with self.subTest(label):
                space = Workspace(self)
                data = make_catalog()
                mutate(data)
                space.write(data)
                code, out, err = run_cli(
                    *space.args("validate", "--layout", str(space.layout))
                )
                self.assertEqual(code, 1, err)
                self.assertEqual(out, "")
                self.assertIn(expected, err)

    def test_missing_skill_folder_needs_require_skills(self) -> None:
        space = Workspace(self)
        data = make_catalog()
        set_key(3, "owning_skill", "alpha")(data)
        space.write(data)
        (space.skills / "alpha" / "SKILL.md").unlink()
        (space.skills / "alpha").rmdir()
        self.assertEqual(run_cli(*space.args("validate"))[0], 0)
        code, _, err = run_cli(*space.args("validate", "--require-skills"))
        self.assertEqual(code, 1)
        self.assertIn("C-03: owning_skill folder alpha is missing", err)

    def test_only_h_needs_except_n9_passes(self) -> None:
        space = Workspace(self)
        data = make_catalog()
        entry = comp(data, 1)
        for n in range(1, 11):
            entry["needs"][f"N{n}"] = "Y" if n == 9 else "H"
        entry["apply_owner"] = {f"N{n}": "ci" for n in (1, 2, 3, 4, 5, 6, 7, 8, 10)}
        entry["human_steps"] = [{"id": "step-1", "owner": "human"}]
        entry["needs"]["N3"] = {"value": "-", "reason": "no sizing"}
        del entry["apply_owner"]["N3"]
        entry["after_spike"] = None
        entry["kinds"] = []
        entry["drills"] = ["node-loss"]
        entry["proof"] = [
            "G7-host",
            "R5-cluster",
            "DE node-loss",
            "RS",
            "R7",
            "G7-pulumi",
        ]
        space.write(data)
        code, out, err = run_cli(*space.args("validate"))
        self.assertEqual((code, err), (0, ""), err)
        self.assertIn("VALID", out)

    def test_after_spike_state_with_record_passes(self) -> None:
        space = Workspace(self)
        data = make_catalog()
        comp(data, 14)["state"] = "after-spike"
        comp(data, 14)["after_spike"] = "E26"
        space.write(data)
        self.assertEqual(run_cli(*space.args("validate"))[0], 0)

    def test_org_export_unknown_id(self) -> None:
        space = Workspace(self)
        data = make_catalog()
        comp(data, 9)["org"]["story"] = ["S1.1", "S77.7"]
        space.write(data)
        code, _, err = run_cli(*space.args("validate", "--org-export", str(space.org)))
        self.assertEqual(code, 1)
        self.assertIn("C-09: org id S77.7", err)
        self.assertNotIn("S1.1 is not", err)

    def test_catalog_not_a_mapping_and_missing_top_keys(self) -> None:
        space = Workspace(self)
        space.write([1])
        code, _, err = run_cli(*space.args("validate"))
        self.assertEqual((code, "catalog: must be a mapping" in err), (1, True))
        space.write({"components": []})
        code, _, err = run_cli(*space.args("validate"))
        self.assertEqual(code, 1)
        self.assertIn("catalog: missing key crd_families", err)
        self.assertIn("C-01: missing component", err)

    def test_yaml_error_is_invalid(self) -> None:
        space = Workspace(self)
        space.catalog.write_text("a: &anchor 1\n", encoding="utf-8")
        code, _, err = run_cli(*space.args("validate"))
        self.assertEqual(code, 1)
        self.assertIn("INVALID: catalog:", err)

    def test_unreadable_inputs_exit_two(self) -> None:
        space = Workspace(self)
        space.catalog.unlink()
        self.assertEqual(run_cli(*space.args("validate"))[0], 2)
        space.write(make_catalog())
        space.manifest.write_text("not json", encoding="utf-8")
        self.assertEqual(run_cli(*space.args("validate"))[0], 2)
        space.manifest.write_text('{"additions": [{"path": 1}]}', encoding="utf-8")
        self.assertEqual(run_cli(*space.args("validate"))[0], 2)

    def test_shipped_defaults_are_used_without_options(self) -> None:
        code, out, err = run_cli("validate")
        if component_catalog.CATALOG.is_file():
            self.assertEqual((code, err), (0, ""))
            self.assertIn("VALID: 37 components, 8 layers", out)
        else:
            self.assertEqual(code, 2)
            self.assertIn("cannot read an input", err)


class GlobTests(unittest.TestCase):
    def test_semantics(self) -> None:
        deep = component_catalog.glob_regex("a/**/b.yaml")
        self.assertTrue(deep.fullmatch("a/b.yaml"))
        self.assertTrue(deep.fullmatch("a/x/y/b.yaml"))
        single = component_catalog.glob_regex("a/*.yaml")
        self.assertTrue(single.fullmatch("a/x.yaml"))
        self.assertFalse(single.fullmatch("a/x/y.yaml"))
        question = component_catalog.glob_regex("a/?.md")
        self.assertTrue(question.fullmatch("a/x.md"))
        self.assertFalse(question.fullmatch("a/xy.md"))
        self.assertTrue(component_catalog.glob_regex("a/**").fullmatch("a/x/y"))
        with self.assertRaises(ValueError):
            component_catalog.glob_regex("")


class ShowAndGuideRows(unittest.TestCase):
    def test_show_prints_catalog_fields_only(self) -> None:
        space = Workspace(self)
        code, out, _ = run_cli(
            *space.args("show", "C-08")[:1], "C-08", *space.args("show")[1:]
        )
        self.assertEqual(code, 0)
        data = miniyaml.loads(out)
        self.assertEqual(data, make_entry(8))

    def test_show_unknown_component(self) -> None:
        space = Workspace(self)
        code, out, err = run_cli("show", "C-99", "--catalog", str(space.catalog))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("unknown component C-99", err)

    def test_show_unreadable_catalog(self) -> None:
        space = Workspace(self)
        space.catalog.write_text("[]\n", encoding="utf-8")
        self.assertEqual(run_cli("show", "C-01", "--catalog", str(space.catalog))[0], 2)
        space.write({"components": ["x"]})
        self.assertEqual(run_cli("show", "C-01", "--catalog", str(space.catalog))[0], 2)

    def test_guide_rows_one_per_owning_skill(self) -> None:
        space = Workspace(self)
        code, out, _ = run_cli(*space.args("guide-rows"))
        self.assertEqual(code, 0)
        rows = out.splitlines()
        self.assertEqual(len(rows), 2)
        expected = {
            skill: ", ".join(
                sorted(
                    c["id"]
                    for c in make_catalog()["components"]
                    if c["owning_skill"] == skill
                )
            )
            for skill in SKILLS
        }
        for row, skill in zip(rows, sorted(SKILLS)):
            self.assertTrue(row.endswith(f"Components: {expected[skill]}."), row)
        self.assertTrue(
            rows[0].startswith("- [alpha](alpha/SKILL.md) — Use when alpha")
        )
        self.assertIn("Components: C-02, C-04,", rows[0])
        self.assertIn(component_catalog.FALLBACK_DESCRIPTION, rows[1])
        self.assertIn("Components: C-01, C-03,", rows[1])

    def test_guide_rows_follow_the_catalog_not_a_count(self) -> None:
        space = Workspace(self)
        data = make_catalog()
        for entry in data["components"]:
            entry["owning_skill"] = "alpha"
        space.write(data)
        (space.skills / "alpha" / "SKILL.md").write_text(
            '---\nname: alpha\ndescription: ""\n---\n', encoding="utf-8"
        )
        code, out, _ = run_cli(*space.args("guide-rows"))
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertIn(component_catalog.FALLBACK_DESCRIPTION, out)

    def test_guide_rows_missing_skill_folder(self) -> None:
        space = Workspace(self)
        (space.skills / "alpha" / "SKILL.md").unlink()
        (space.skills / "alpha").rmdir()
        code, out, err = run_cli(*space.args("guide-rows"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("owning skill folder missing", err)
        self.assertIn("alpha", err)

    def test_guide_rows_unreadable_catalog(self) -> None:
        space = Workspace(self)
        space.catalog.unlink()
        self.assertEqual(run_cli(*space.args("guide-rows"))[0], 2)


class Usage(unittest.TestCase):
    def test_usage_errors_exit_two(self) -> None:
        for arguments in ([], ["bogus"], ["show"], ["validate", "--nope"]):
            with self.subTest(arguments):
                self.assertEqual(run_cli(*arguments)[0], 2)

    def test_run_as_script(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            with contextlib.redirect_stderr(io.StringIO()):
                runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(caught.exception.code, 2)

    def test_constants_match_the_plan(self) -> None:
        self.assertEqual(component_catalog.COMPONENT_COUNT, 37)
        self.assertEqual(len(component_catalog.LAYERS), 8)
        self.assertEqual(len(component_catalog.NEEDS), 10)
        self.assertEqual(len(component_catalog.ENTRY_KEYS), 20)
        for name in (
            "G1",
            "G8",
            "G7-pulumi",
            "G7-host",
            "R5-cluster",
            "RS",
            "DE",
            "R7",
        ):
            self.assertIn(name, component_catalog.PROOFS)
        self.assertIn("pitr-restore", component_catalog.PROOFS)


# The need matrix of research.md, one row for each of C-01 to C-37, cells N1 to N10.
MATRIX = (
    "HYYHYHYYYY",
    "HY-HY-YYYY",
    "HY-HYHYYYY",
    "HYYHY-YYYY",
    "HYYHYHYYYY",
    "HYYHYHYYYY",
    "HY-HYHYYYY",
    "HYYHYHYYYY",
    "HYYHY-YYYY",
    "HY-HYHYYYY",
    "HYYHY-YYYY",
    "HY-HY-YYYY",
    "HYYHYHYYYY",
    "HYYHY-YYYY",
    "HY-HY-YYYY",
    "HYYHY-YYYY",
    "HY-HY-YYYY",
    "YYYYY-YYYY",
    "HYYHY-YYYY",
    "HY-HYHYYYY",
    "HY-HY-YYYY",
    "YY-YY-YYYY",
    "HYYHY-YYYY",
    "HYYHY-YYYY",
    "HYYHY-YYYY",
    "HYYHYHYYYY",
    "HY-HY-Y-YY",
    "HYYHY-YYYY",
    "HYYHYHYYYY",
    "HYYHY-YYYY",
    "HYYHYHYYYY",
    "HYYHYHYYYY",
    "HYYHY-YYYY",
    "YYYYY-YYYY",
    "HY-HY-YYYY",
    "HY-HY-YYYY",
    "HY-HY-YYYY",
)


def shipped() -> dict[str, Any]:
    return miniyaml.loads(component_catalog.CATALOG.read_text(encoding="utf-8"))


class ShippedCatalog(unittest.TestCase):
    """The shipped contract/component-catalog.yml against the plan (Story 8.6)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.data = shipped()
        cls.rows = cls.data["components"]

    def test_validates_with_the_plan_counts(self) -> None:
        code, out, err = run_cli("validate", "--org-export", str(ORG_IDS))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.strip(), "VALID: 37 components, 8 layers")

    def test_best_reading_globs_are_marked_one_by_one(self) -> None:
        """R-27: a best-reading glob (a name below a fixed parent) is marked."""
        for row in self.rows:
            marked = set(row.get("tentative_globs", []))
            best = {
                g
                for g in row["globs"]
                if re.match(r"(pulumi/clusters|platform/addons)/[^*/]", g)
            }
            self.assertEqual(marked, best, row["id"])

    def test_positional_catalog_path_is_accepted(self) -> None:
        path = str(component_catalog.CATALOG)
        code, out, err = run_cli("validate", path, "--org-export", str(ORG_IDS))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.strip(), "VALID: 37 components, 8 layers")
        code, _, _ = run_cli("validate", path, "--catalog", path)
        self.assertEqual(code, 0)

    def test_two_different_catalogs_are_refused(self) -> None:
        code, _, err = run_cli("validate", "a.yml", "--catalog", "b.yml")
        self.assertEqual(code, 2)
        self.assertIn("once", err)

    def test_layer_sizes(self) -> None:
        sizes = {}
        for row in self.rows:
            sizes[row["layer"]] = sizes.get(row["layer"], 0) + 1
        self.assertEqual(
            sizes,
            {"L1": 4, "L2": 5, "L3": 6, "L4": 4, "L5": 3, "L6": 6, "L7": 5, "L8": 4},
        )

    def test_ids_are_each_once_and_in_order(self) -> None:
        self.assertEqual(
            [row["id"] for row in self.rows], [f"C-{n:02d}" for n in range(1, 38)]
        )

    def test_no_version_literal_and_one_owning_skill(self) -> None:
        text = component_catalog.CATALOG.read_text(encoding="utf-8")
        self.assertIsNone(component_catalog._VERSION.search(text))
        for row in self.rows:
            self.assertIsInstance(row["owning_skill"], str)
            self.assertTrue(row["owning_skill"])

    def test_needs_equal_the_research_matrix_cell_for_cell(self) -> None:
        applicable, dashes = 0, {}
        for row, expected in zip(self.rows, MATRIX, strict=True):
            for number, cell in enumerate(expected, start=1):
                need = f"N{number}"
                actual = row["needs"][need]
                if cell == "-":
                    self.assertEqual(actual["value"], "-", (row["id"], need))
                    self.assertTrue(actual["reason"].strip(), (row["id"], need))
                    dashes[need] = dashes.get(need, 0) + 1
                else:
                    self.assertEqual(actual, cell, (row["id"], need))
                    applicable += 1
        self.assertEqual(applicable, 331)
        self.assertEqual(dashes, {"N3": 14, "N6": 24, "N8": 1})
        self.assertEqual(sum(dashes.values()), 39)

    def test_matrix_difference_is_detected(self) -> None:
        mutated = copy.deepcopy(self.rows[0])
        mutated["needs"]["N1"] = "Y"
        self.assertNotEqual(mutated["needs"]["N1"], MATRIX[0][0])

    def test_every_h_need_has_an_owner_from_the_set(self) -> None:
        for row in self.rows:
            h_needs = {n for n, v in row["needs"].items() if v == "H"}
            self.assertEqual(set(row["apply_owner"]), h_needs, row["id"])
            for owner in row["apply_owner"].values():
                self.assertIn(owner, ("ci", "argo-cd", "org-app", "human", "local"))

    def test_proof_equals_the_architecture_table(self) -> None:
        by_id = {row["id"]: row for row in self.rows}
        self.assertEqual(
            by_id["C-08"]["proof"], ["G7-host", "R5-cluster", "DE etcd-restore"]
        )
        self.assertEqual(by_id["C-15"]["proof"], ["G2", "R5"])
        self.assertEqual(by_id["C-17"]["proof"], ["G8", "R5"])
        self.assertEqual(by_id["C-31"]["proof"], ["G6", "R6", "DE pitr-restore"])
        self.assertEqual(by_id["C-34"]["proof"], ["R3"])

    def test_drills_map_to_their_components(self) -> None:
        expected = {
            "C-03": ["full-rebuild", "state-export-restore"],
            "C-05": ["node-loss"],
            "C-06": ["destroy-and-recreate"],
            "C-08": ["etcd-restore"],
            "C-29": ["pitr-restore"],
            "C-31": ["pitr-restore"],
        }
        for row in self.rows:
            self.assertEqual(row["drills"], expected.get(row["id"], []), row["id"])
            tied = [p.split()[1] for p in row["proof"] if p.startswith("DE ")]
            self.assertEqual(tied, row["drills"], row["id"])

    def test_addons_select_r5(self) -> None:
        with_addons = {11, 14, 15, 16, 17, 19, 20, 21, 23, 25, 26, 27}
        pin_only = {32: ["kafka"], 33: ["valkey"]}
        for row in self.rows:
            number = int(row["id"][2:])
            has = bool(row["addons"])
            self.assertEqual(has, number in with_addons | set(pin_only), row["id"])
            self.assertEqual("R5" in row["proof"], number in with_addons, row["id"])
            if number in pin_only:
                self.assertEqual(row["addons"], pin_only[number], row["id"])
        for number in (*range(1, 7), 8, 10, 12, 13, 22):
            self.assertEqual(self.rows[number - 1]["addons"], [])
        for number in range(29, 34):
            self.assertIn(
                "R6", self.rows[number - 1]["proof"], f"C-{number} uses R6, not R5"
            )

    def test_undecided_components_and_data_state(self) -> None:
        spikes = {"C-14": "E26", "C-31": "E31", "C-03": "S39.4", "C-04": "S39.5"}
        for row in self.rows:
            if row["id"] in (*spikes, "C-23"):
                self.assertEqual(row["state"], "after-spike", row["id"])
                self.assertTrue(row["after_spike"], row["id"])
            else:
                self.assertEqual(row["state"], "defined", row["id"])
                self.assertEqual(row["after_spike"], "", row["id"])
        for cid, record in spikes.items():
            self.assertEqual(self.rows[int(cid[2:]) - 1]["after_spike"], record)
        for row in self.rows:
            backed = row["needs"]["N6"] == "H"
            self.assertEqual(row["data_state"] == "backed-up", backed, row["id"])
            if row["data_state"] == "rebuilt-from-git":
                self.assertEqual(row["needs"]["N6"]["value"], "-", row["id"])
        self.assertEqual(self.rows[32]["data_state"], "accepted-loss")

    def test_crd_families_and_non_component_globs(self) -> None:
        names = [family["name"] for family in self.data["crd_families"]]
        self.assertEqual(
            names,
            [
                "rollouts",
                "gateway-api",
                "servicemonitor",
                "prometheusrule",
                "clusterimagepolicy",
                "cloudnativepg",
                "sealedsecret",
                "argo-cd",
                "cert-manager",
                "system-upgrade-controller",
                "victoria-metrics-operator",
                "perses",
            ],
        )
        globs = self.data["non_component_globs"]
        for glob in ("docs/**", "tests/**"):
            self.assertIn(glob, globs)
        self.assertTrue(any(g.startswith(".github/workflows/") for g in globs))

    def test_cert_manager_diff_path_belongs_to_c15_only(self) -> None:
        path = "platform/addons/cert-manager/values.yaml"
        owners = [
            row["id"]
            for row in self.rows
            if any(
                component_catalog.glob_regex(g).fullmatch(path) for g in row["globs"]
            )
        ]
        self.assertEqual(owners, ["C-15"])

    def test_show_prints_the_fields_without_procedure_text(self) -> None:
        code, out, _ = run_cli("show", "C-15")
        self.assertEqual(code, 0)
        self.assertIn("owning_skill: edge-gateway", out)


# --- select and budget (Story 8.7) ---

BASE_PINS = "cert-manager:\n  version: 1.0.0\nedge-gateway:\n  version: 2.0.0\n"
HEAD_ONE = "cert-manager:\n  version: 1.1.0\nedge-gateway:\n  version: 2.0.0\n"
HEAD_TWO = "cert-manager:\n  version: 1.1.0\nedge-gateway:\n  version: 2.1.0\n"
CERT_VALUES = "platform/addons/cert-manager/values.yaml"
EDGE_VALUES = "platform/addons/edge-gateway/values.yaml"
VERSIONS = "platform/versions.yaml"


class Repo:
    """A temporary git repository whose commits are built from dictionaries."""

    def __init__(self, test: unittest.TestCase) -> None:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")

    def git(self, *args: str) -> str:
        done = subprocess.run(
            [
                "git",
                "-C",
                str(self.root),
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@x.test",
            ]
            + ["-c", "commit.gpgsign=false", *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def commit(self, files: dict[str, str | None]) -> str:
        for rel, text in files.items():
            path = self.root / rel
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "change")
        return self.git("rev-parse", "HEAD")


def select_json(*arguments: str) -> tuple[int, dict[str, Any], str]:
    code, out, err = run_cli("select", *arguments)
    return code, (json.loads(out) if out else {}), err


def ids_of(result: dict[str, Any]) -> list[str]:
    return [item["id"] for item in result["components"]]


class SelectFromChanges(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Workspace(self)

    def changes(self, *paths: str) -> str:
        file = self.ws.root / "changes.txt"
        file.write_text("# changed\n" + "\n".join(paths) + "\n", encoding="utf-8")
        return str(file)

    def test_cert_manager_values_select_c15_with_catalog_proofs(self) -> None:
        code, result, _ = select_json("--changes", self.changes(CERT_VALUES))
        self.assertEqual(code, 0)
        self.assertEqual(ids_of(result), ["C-15"])
        row = result["components"][0]
        self.assertEqual(row["owning_skill"], "edge-gateway")
        self.assertEqual(row["proof"], ["G2", "R5"])
        self.assertEqual(row["source"], "diff")
        self.assertEqual(row["paths"], [CERT_VALUES])
        self.assertEqual(row["drills"], [])
        self.assertEqual(result["unowned"], [])
        self.assertEqual(result["note"], "")
        self.assertIn(row["needs"]["N1"], ("Y", "H"))
        self.assertEqual(
            set(row["apply_owners"]), {n for n, v in row["needs"].items() if v == "H"}
        )

    def test_docs_only_selects_nothing(self) -> None:
        code, result, _ = select_json(
            "--changes", self.changes("docs/guide.md", "README.md")
        )
        self.assertEqual(code, 0)
        self.assertEqual(result["components"], [])
        self.assertEqual(result["note"], "no component")
        self.assertEqual(result["unowned"], [])

    def test_output_is_sorted_and_deterministic(self) -> None:
        args = ["--changes", self.changes(CERT_VALUES, EDGE_VALUES, "docs/a.md")]
        first = run_cli("select", *args)
        self.assertEqual(first, run_cli("select", *args))
        self.assertEqual(ids_of(json.loads(first[1])), ["C-14", "C-15"])
        self.assertEqual(
            first[1], json.dumps(json.loads(first[1]), indent=2, sort_keys=True) + "\n"
        )

    def test_unowned_path_exits_one(self) -> None:
        code, result, err = select_json(
            "--changes", self.changes("src/main.rs", CERT_VALUES)
        )
        self.assertEqual(code, 1)
        self.assertEqual(result["unowned"], ["src/main.rs"])
        self.assertEqual(ids_of(result), ["C-15"])
        self.assertIn("src/main.rs", err)

    def test_profile_adds_to_the_allow_list(self) -> None:
        profile = self.ws.root / "profile.yml"
        profile.write_text(
            miniyaml.dumps({"components": {"non_component_globs": ["tools/**"]}}),
            encoding="utf-8",
        )
        changes = self.changes("tools/x.sh")
        self.assertEqual(select_json("--changes", changes)[0], 1)
        self.assertEqual(
            select_json("--changes", changes, "--profile", str(profile))[0], 0
        )

    def test_two_components_on_one_path(self) -> None:
        data = make_catalog()
        comp(data, 3)["globs"].append("platform/c02/**")
        self.ws.write(data)
        code, result, _ = select_json(
            "--catalog",
            str(self.ws.catalog),
            "--changes",
            self.changes("platform/c02/values.yaml"),
        )
        self.assertEqual(code, 0)
        self.assertEqual(ids_of(result), ["C-02", "C-03"])

    def test_hints_add_and_the_diff_wins(self) -> None:
        changes = self.changes("platform/c02/a.yaml")
        code, result, _ = select_json(
            "--catalog",
            str(self.ws.catalog),
            "--changes",
            changes,
            "--hints",
            "C-02, C-05,,",
        )
        self.assertEqual(code, 0)
        self.assertEqual(result["hints"], ["C-02", "C-05"])
        by_id = {item["id"]: item for item in result["components"]}
        self.assertEqual(by_id["C-02"]["source"], "diff")
        self.assertEqual(by_id["C-05"]["source"], "hint")
        self.assertEqual(by_id["C-05"]["paths"], [])

    def test_hint_only_selection_has_no_unowned_path(self) -> None:
        code, result, _ = select_json(
            "--catalog",
            str(self.ws.catalog),
            "--changes",
            self.changes("docs/x.md"),
            "--hints",
            "C-09",
        )
        self.assertEqual((code, ids_of(result)), (0, ["C-09"]))

    def test_unknown_hint_exits_two(self) -> None:
        code, out, err = run_cli(
            "select",
            "--catalog",
            str(self.ws.catalog),
            "--changes",
            self.changes("docs/x"),
            "--hints",
            "C-99",
        )
        self.assertEqual((code, out), (2, ""))
        self.assertIn("C-99", err)

    def test_phase_marker(self) -> None:
        data = make_catalog()
        comp(data, 2)["phase"] = ["P2"]
        self.ws.write(data)
        changes = self.changes("platform/c02/a", "platform/c03/a")
        _, result, _ = select_json(
            "--catalog", str(self.ws.catalog), "--changes", changes, "--phase", "P1"
        )
        self.assertEqual(
            [i["phase_active"] for i in result["components"]], [False, True]
        )
        self.assertEqual(result["phase"], "P1")
        _, plain, _ = select_json(
            "--catalog", str(self.ws.catalog), "--changes", changes
        )
        self.assertNotIn("phase_active", plain["components"][0])
        self.assertEqual(
            run_cli(
                "select",
                "--catalog",
                str(self.ws.catalog),
                "--changes",
                changes,
                "--phase",
                "P9",
            )[0],
            2,
        )

    def test_versions_files_in_changes_mode(self) -> None:
        data = make_catalog()
        comp(data, 3)["addons"] = ["alpha-chart"]
        comp(data, 17)["globs"].append("platform/versions.yaml")
        self.ws.write(data)
        base, head = self.ws.root / "base.yaml", self.ws.root / "head.yaml"
        base.write_text("alpha-chart:\n  version: 1.0.0\nother: 3\n", encoding="utf-8")
        head.write_text("alpha-chart:\n  version: 1.0.1\nother: 3\n", encoding="utf-8")
        changes = self.changes("platform/versions.yaml")
        versions = ["--base-versions", str(base), "--head-versions", str(head)]
        code, result, _ = select_json(
            "--catalog", str(self.ws.catalog), "--changes", changes, *versions
        )
        self.assertEqual((code, ids_of(result)), (0, ["C-03", "C-17"]))
        self.assertEqual(result["pins_changed"], ["alpha-chart"])
        code, _, err = select_json(
            "--catalog", str(self.ws.catalog), "--changes", changes
        )
        self.assertEqual(code, 2)
        self.assertIn("give --base-versions and --head-versions", err)
        self.assertEqual(
            run_cli(
                "select",
                "--catalog",
                str(self.ws.catalog),
                "--changes",
                changes,
                *versions[:2],
            )[0],
            2,
        )
        head.write_text(base.read_text(encoding="utf-8"), encoding="utf-8")
        _, same, _ = select_json(
            "--catalog", str(self.ws.catalog), "--changes", changes, *versions
        )
        self.assertEqual(ids_of(same), ["C-17"])
        base.write_text("pins:\n  - alpha-chart\n", encoding="utf-8")
        head.write_text("pins:\n  - alpha-chart\n  - other\n", encoding="utf-8")
        _, listed, _ = select_json(
            "--catalog", str(self.ws.catalog), "--changes", changes, *versions
        )
        self.assertEqual((ids_of(listed), listed["pins_changed"]), (["C-17"], ["pins"]))
        self.assertEqual(listed["unowned_pins"], ["pins"])
        base.write_text("a:\n  alpha-chart: 1\n", encoding="utf-8")
        head.write_text("a:\n  alpha-chart: 2\n", encoding="utf-8")
        _, nested, _ = select_json(
            "--catalog", str(self.ws.catalog), "--changes", changes, *versions
        )
        self.assertEqual((ids_of(nested), nested["pins_changed"]), (["C-17"], ["a"]))
        self.assertEqual(nested["unowned_pins"], ["a"])
        head.write_text("a: [1\n", encoding="utf-8")
        self.assertEqual(
            run_cli(
                "select",
                "--catalog",
                str(self.ws.catalog),
                "--changes",
                changes,
                *versions,
            )[0],
            2,
        )

    def test_unreadable_inputs_exit_two(self) -> None:
        missing = str(self.ws.root / "nope")
        self.assertEqual(run_cli("select", "--changes", missing)[0], 2)
        self.assertEqual(
            run_cli("select", "--changes", self.changes("a"), "--catalog", missing)[0],
            2,
        )
        self.assertEqual(run_cli("select")[0], 2)
        self.assertEqual(
            run_cli("select", "--changes", self.changes("a"), "--profile", missing)[0],
            2,
        )


class SelectSpikes(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Workspace(self)
        data = make_catalog()
        comp(data, 3).update(state="after-spike", after_spike="E26")
        comp(data, 4).update(state="after-spike", after_spike="E2")
        self.ws.write(data)
        self.docs = self.ws.root / "docs"
        self.docs.mkdir()
        file = self.ws.root / "changes.txt"
        file.write_text("platform/c03/a.yaml\nplatform/c04/a.yaml\n", encoding="utf-8")
        self.changes = str(file)

    def run_select(self, *extra: str) -> dict[str, Any]:
        args = ["--catalog", str(self.ws.catalog), "--changes", self.changes]
        args += ["--root", str(self.ws.root), *extra]
        code, result, _ = select_json(*args)
        self.assertEqual(code, 0)
        return {item["id"]: item["blocked_by_spike"] for item in result["components"]}

    def test_missing_record_blocks_with_spike_and_owner(self) -> None:
        blocked = self.run_select("--decisions", "docs/E26-edge.md")
        self.assertEqual(blocked["C-03"], {"owner": "maintainer", "spike": "E26"})
        self.assertEqual(blocked["C-04"], {"owner": "maintainer", "spike": "E2"})
        self.assertEqual(blocked, self.run_select("--decisions", "docs/E26-edge.md"))

    def test_record_without_accepted_status_blocks(self) -> None:
        (self.docs / "E26-edge.md").write_text("Status: proposed\n", encoding="utf-8")
        self.assertIsNotNone(self.run_select("--decisions", "docs/E26-edge.md")["C-03"])

    def test_accepted_record_unblocks_only_its_spike(self) -> None:
        (self.docs / "E26-edge.md").write_text(
            "# D\n\n  status:  Accepted \n", encoding="utf-8"
        )
        blocked = self.run_select("--decisions", "docs/E26-edge.md")
        self.assertIsNone(blocked["C-03"])
        self.assertIsNotNone(blocked["C-04"])

    def test_record_named_for_another_spike_does_not_count(self) -> None:
        (self.docs / "E260-edge.md").write_text("Status: accepted\n", encoding="utf-8")
        self.assertIsNotNone(
            self.run_select("--decisions", "docs/E260-edge.md")["C-03"]
        )

    def test_record_outside_the_root_does_not_count(self) -> None:
        (self.ws.root.parent / "E26.md").write_text(
            "Status: accepted\n", encoding="utf-8"
        )
        self.addCleanup((self.ws.root.parent / "E26.md").unlink)
        self.assertIsNotNone(self.run_select("--decisions", "../E26.md")["C-03"])

    def test_unreadable_records_do_not_count(self) -> None:
        (self.docs / "E26-dir").mkdir()
        (self.docs / "E26-bad.md").write_bytes(b"\xff\xfe Status: accepted\n")
        blocked = self.run_select("--decisions", "docs/E26-dir,docs/E26-bad.md")
        self.assertIsNotNone(blocked["C-03"])

    def test_profile_lists_the_records(self) -> None:
        (self.docs / "E26.md").write_text("Status: accepted\n", encoding="utf-8")
        profile = self.ws.root / "profile.yml"
        profile.write_text(
            miniyaml.dumps({"components": {"decisions": ["docs/E26.md"]}}),
            encoding="utf-8",
        )
        self.assertIsNone(self.run_select("--profile", str(profile))["C-03"])

    def test_independent_change_is_not_blocked(self) -> None:
        blocked = self.run_select("--independent", "C-03")
        self.assertIsNone(blocked["C-03"])
        self.assertIsNotNone(blocked["C-04"])
        code, _, err = run_cli(
            "select",
            "--catalog",
            str(self.ws.catalog),
            "--changes",
            self.changes,
            "--independent",
            "C-77",
        )
        self.assertEqual(code, 2)
        self.assertIn("C-77", err)

    def test_component_without_a_spike_is_never_blocked(self) -> None:
        data = make_catalog()
        comp(data, 3)["state"] = "deferred"
        self.ws.write(data)
        self.assertIsNone(self.run_select()["C-03"])


class SelectProfile(unittest.TestCase):
    def read(self, data: Any) -> Any:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.yml"
            path.write_text(miniyaml.dumps(data), encoding="utf-8")
            return component_catalog._read_profile(str(path))

    def test_defaults_and_values(self) -> None:
        self.assertEqual(component_catalog._read_profile(None), ((), (), None))
        self.assertEqual(self.read({"schema_version": 2}), ((), (), None))
        data = {
            "components": {"decisions": ["a.md"], "non_component_globs": ["x/**"]},
            "quality": {"max_qa_minutes": 120},
        }
        self.assertEqual(self.read(data), (("a.md",), ("x/**",), 120))

    def test_bad_shapes_are_refused(self) -> None:
        bad = [
            ["not", "a", "mapping"],
            {"components": "x"},
            {"components": {"decisions": "a.md"}},
            {"components": {"non_component_globs": [1]}},
            {"quality": {"max_qa_minutes": 0}},
            {"quality": {"max_qa_minutes": True}},
            {"quality": {"max_qa_minutes": "150"}},
        ]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(TypeError):
                self.read(data)


class SelectFromGit(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Repo(self)
        self.base = self.repo.commit(
            {
                "platform/versions.yaml": BASE_PINS,
                CERT_VALUES: "a: 1\n",
                EDGE_VALUES: "a: 1\n",
                "docs/a.md": "x\n",
            }
        )

    def select(self, head: str, *extra: str) -> tuple[int, dict[str, Any], str]:
        return select_json(
            "--diff", f"{self.base}..{head}", "--root", str(self.repo.root), *extra
        )

    def test_modified_file_selects_its_component(self) -> None:
        head = self.repo.commit({CERT_VALUES: "a: 2\n"})
        code, result, _ = self.select(head)
        self.assertEqual((code, ids_of(result)), (0, ["C-15"]))
        self.assertEqual(result["components"][0]["proof"], ["G2", "R5"])
        self.assertEqual(result["pins_changed"], [])

    def test_docs_only_diff(self) -> None:
        head = self.repo.commit({"docs/a.md": "y\n"})
        code, result, _ = self.select(head)
        self.assertEqual((code, result["note"]), (0, "no component"))

    def test_deleted_file_selects_the_component_it_belonged_to(self) -> None:
        head = self.repo.commit({CERT_VALUES: None})
        code, result, _ = self.select(head)
        self.assertEqual((code, ids_of(result)), (0, ["C-15"]))
        self.assertEqual(result["components"][0]["paths"], [CERT_VALUES])

    def test_rename_keeps_both_paths(self) -> None:
        self.repo.git("mv", CERT_VALUES, "platform/addons/cert-manager/new.yaml")
        head = self.repo.commit({})
        _, result, _ = self.select(head)
        self.assertEqual(
            result["components"][0]["paths"],
            ["platform/addons/cert-manager/new.yaml", CERT_VALUES],
        )

    def test_unowned_path_exits_one(self) -> None:
        head = self.repo.commit({"src/lib.rs": "x\n"})
        code, result, _ = self.select(head)
        self.assertEqual((code, result["unowned"]), (1, ["src/lib.rs"]))

    def test_one_pin_selects_its_component_and_c17(self) -> None:
        head = self.repo.commit({"platform/versions.yaml": HEAD_ONE})
        code, result, _ = self.select(head)
        self.assertEqual((code, ids_of(result)), (0, ["C-15", "C-17"]))
        by_id = {item["id"]: item for item in result["components"]}
        self.assertEqual(by_id["C-15"]["pins"], ["cert-manager"])
        self.assertEqual(by_id["C-17"]["pins"], [])
        self.assertEqual(result["pins_changed"], ["cert-manager"])

    def test_two_pins_select_both_components(self) -> None:
        head = self.repo.commit({"platform/versions.yaml": HEAD_TWO})
        code, result, _ = self.select(head)
        self.assertEqual((code, ids_of(result)), (0, ["C-14", "C-15", "C-17"]))
        self.assertEqual(result["pins_changed"], ["cert-manager", "edge-gateway"])

    def test_new_versions_file_reads_the_base_as_empty(self) -> None:
        self.repo.commit({"platform/versions.yaml": None})
        base = self.repo.commit({})
        head = self.repo.commit({"platform/versions.yaml": HEAD_ONE})
        code, result, _ = select_json(
            "--diff", f"{base}..{head}", "--root", str(self.repo.root)
        )
        self.assertEqual((code, ids_of(result)), (0, ["C-14", "C-15", "C-17"]))

    def test_removed_versions_file_reads_the_head_as_empty(self) -> None:
        head = self.repo.commit({"platform/versions.yaml": None})
        _, result, _ = self.select(head)
        self.assertEqual(ids_of(result), ["C-14", "C-15", "C-17"])

    def test_edge_change_is_blocked_until_the_decision_record_exists(self) -> None:
        head = self.repo.commit({EDGE_VALUES: "a: 2\n"})
        _, result, _ = self.select(head)
        self.assertEqual(result["components"][0]["blocked_by_spike"]["spike"], "E26")
        record = "docs/decisions/E26-edge.md"
        head = self.repo.commit({record: "# Edge\n\nStatus: accepted\n"})
        _, result, _ = select_json(
            "--diff",
            f"{self.base}..{head}",
            "--root",
            str(self.repo.root),
            "--decisions",
            record,
        )
        self.assertEqual(ids_of(result), ["C-14"])
        self.assertIsNone(result["components"][0]["blocked_by_spike"])
        _, independent, _ = self.select(head, "--independent", "C-14")
        self.assertIsNone(independent["components"][0]["blocked_by_spike"])

    def test_bad_ranges_and_refs_exit_two(self) -> None:
        root = str(self.repo.root)
        for spec in ("main", "-x..HEAD", "a b..c", f"{self.base}...HEAD", "nope..HEAD"):
            with self.subTest(spec=spec):
                self.assertEqual(
                    run_cli("select", "--diff", spec, "--root", root)[0], 2
                )

    def test_git_missing_exits_two(self) -> None:
        with mock.patch.object(component_catalog.shutil, "which", return_value=None):
            code, _, err = run_cli(
                "select", "--diff", f"{self.base}..HEAD", "--root", "."
            )
        self.assertEqual(code, 2)
        self.assertIn("git is not installed", err)


class Budget(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Workspace(self)

    def selection(self, components: Any) -> str:
        path = self.ws.root / "selection.json"
        path.write_text(json.dumps({"components": components}), encoding="utf-8")
        return str(path)

    def budget(self, components: Any, *extra: str) -> tuple[int, dict[str, Any], str]:
        code, out, err = run_cli(
            "budget", "--selection", self.selection(components), *extra
        )
        return code, (json.loads(out) if out else {}), err

    def test_worst_case_is_about_202_minutes(self) -> None:
        self.assertEqual(component_catalog.WORST_CASE_MINUTES, 204)
        self.assertTrue(200 <= component_catalog.WORST_CASE_MINUTES <= 205)

    def test_table_rows(self) -> None:
        rows = [
            {"id": "C-01", "proof": ["G1", "G7-pulumi", "G8"]},
            {"id": "C-02", "proof": ["R1", "R2", "RS", "R3", "R4", "R7", "R1"]},
        ]
        _, result, _ = self.budget(rows)
        self.assertEqual(
            result["breakdown"],
            {"G1-G8": 15, "R1": 20, "R2": 15, "R3": 30, "R4": 5, "R7": 12, "RS": 15},
        )
        self.assertEqual(result["minutes"], 112)

    def test_per_addon_per_proof_and_per_drill_rows(self) -> None:
        rows = [
            {"id": "C-25", "proof": ["G2", "R5"], "addons": ["a", "b"], "pins": ["a"]},
            {"id": "C-26", "proof": ["R5", "R6", "R6"], "pins": ["b", "c"]},
            {"id": "C-27", "proof": ["R5"], "addons": []},
            {"id": "C-28", "proof": ["R5"], "paths": ["platform/addons/x/v.yaml"]},
            {"id": "C-31", "proof": ["R6", "DE pitr-restore", "pitr-restore"]},
            {
                "id": "C-03",
                "proof": ["DE full-rebuild", "DE pitr-restore", "R5-cluster"],
            },
        ]
        code, result, _ = self.budget(rows, "--max-minutes", "1000")
        self.assertEqual(code, 0)
        self.assertEqual(
            result["breakdown"],
            {"DE": 4, "G1-G8": 15, "R5": 125, "R5-cluster": 40, "R6": 75},
        )
        self.assertEqual(result["minutes"], 259)

    def test_pin_bump_of_one_add_on_costs_one_r5(self) -> None:
        proof = ["G2", "R1", "R2", "RS", "R3", "R4", "R5"]
        rows = [
            {"id": "C-25", "proof": proof, "addons": list("abcd"), "pins": ["a"]},
            {"id": "C-17", "proof": ["R5"], "addons": ["p"], "paths": [VERSIONS]},
        ]
        code, result, _ = self.budget(rows)
        self.assertEqual(result["breakdown"]["R5"], 25)
        self.assertEqual(code, 0)
        diff_only = [{"id": "C-17", "proof": ["R5"], "paths": [], "source": "diff"}]
        self.assertEqual(self.budget(diff_only)[1]["breakdown"], {})
        hinted = [{"id": "C-17", "proof": ["R5"], "paths": [], "source": "hint"}]
        self.assertEqual(self.budget(hinted)[1]["breakdown"], {"R5": 25})
        mixed = [{"id": "C-17", "proof": ["R5"], "paths": [VERSIONS, "other"]}]
        self.assertEqual(self.budget(mixed)[1]["breakdown"], {"R5": 25})

    def test_real_pin_bump_stays_within_the_cap(self) -> None:
        base = self.ws.root / "base.yaml"
        head = self.ws.root / "head.yaml"
        changes = self.ws.root / "ch.txt"
        base.write_text("vmalert:\n  version: 1.0.0\n", encoding="utf-8")
        head.write_text("vmalert:\n  version: 1.0.1\n", encoding="utf-8")
        changes.write_text(
            f"platform/addons/victoria-metrics/values.yaml\n{VERSIONS}\n",
            encoding="utf-8",
        )
        code, out, err = run_cli(
            "select", "--changes", str(changes),
            "--base-versions", str(base), "--head-versions", str(head),
        )  # fmt: skip
        self.assertEqual(code, 0, err)
        selection = self.ws.root / "pin.json"
        selection.write_text(out, encoding="utf-8")
        code, out, _ = run_cli("budget", "--selection", str(selection))
        result = json.loads(out)
        self.assertEqual(code, 0, out)
        self.assertEqual(result["breakdown"]["R5"], 25)
        self.assertLessEqual(result["minutes"], 150)

    def test_within_and_over_the_cap(self) -> None:
        rows = [{"id": "C-01", "proof": ["R3", "R2", "R1"]}]
        code, result, err = self.budget(rows, "--max-minutes", "65")
        self.assertEqual((code, result["within"], err), (0, True, ""))
        code, result, err = self.budget(rows, "--max-minutes", "64")
        self.assertEqual((code, result["within"]), (1, False))
        self.assertIn("split the pull request", result["instruction"])
        self.assertIn("split the pull request", err)

    def test_cap_comes_from_the_profile_then_the_default(self) -> None:
        profile = self.ws.root / "profile.yml"
        profile.write_text(
            miniyaml.dumps({"quality": {"max_qa_minutes": 20}}), encoding="utf-8"
        )
        rows = [{"id": "C-01", "proof": ["R1", "R2"]}]
        code, result, _ = self.budget(rows, "--profile", str(profile))
        self.assertEqual((code, result["max_minutes"]), (1, 20))
        self.assertEqual(
            self.budget(rows, "--profile", str(profile), "--max-minutes", "40")[0], 0
        )
        _, result, _ = self.budget(rows)
        self.assertEqual(result["max_minutes"], 150)

    def test_empty_selection_costs_nothing(self) -> None:
        code, result, _ = self.budget([])
        self.assertEqual((code, result["minutes"], result["breakdown"]), (0, 0, {}))

    def test_select_output_feeds_budget(self) -> None:
        changes = self.ws.root / "changes.txt"
        changes.write_text(f"{CERT_VALUES}\n{EDGE_VALUES}\n", encoding="utf-8")
        _, out, _ = run_cli("select", "--changes", str(changes))
        selection = self.ws.root / "sel.json"
        selection.write_text(out, encoding="utf-8")
        code, out, _ = run_cli("budget", "--selection", str(selection))
        result = json.loads(out)
        self.assertEqual((code, result["minutes"]), (0, 15 + 25 + 25))

    def test_hinted_components_count_r5_once_each(self) -> None:
        empty = self.ws.root / "none.txt"
        empty.write_text("", encoding="utf-8")
        code, out, err = run_cli(
            "select", "--changes", str(empty), "--hints", "C-25,C-19,C-20,C-11"
        )
        self.assertEqual(code, 0, err)
        chosen = json.loads(out)["components"]
        rows = {
            row["id"]: row
            for row in component_catalog._components(str(component_catalog.CATALOG))
        }
        for item in chosen:
            self.assertEqual(item["addons"], sorted(rows[item["id"]]["addons"]))
        with_r5 = [item for item in chosen if "R5" in " ".join(item["proof"]).split()]
        addons = {item["id"] for item in with_r5}
        selection = self.ws.root / "real.json"
        selection.write_text(out, encoding="utf-8")
        code, out, _ = run_cli("budget", "--selection", str(selection))
        result = json.loads(out)
        self.assertEqual(result["breakdown"]["R5"], 25 * len(addons))
        self.assertGreater(len(addons), 3)

    def test_max_minutes_must_be_positive(self) -> None:
        for value in ("0", "-5", "x"):
            with self.subTest(value=value):
                code, _, _ = self.budget([], "--max-minutes", value)
                self.assertEqual(code, 2)

    def test_bad_selections_exit_two(self) -> None:
        bad: list[Any] = [
            "x",
            ["x"],
            [{"id": "C-01"}],
            [{"id": "C-01", "proof": [1]}],
            [{"id": 1, "proof": ["G1"]}],
            [{"id": "C-01", "proof": ["G1"], "addons": "a"}],
        ]
        for components in bad:
            with self.subTest(components=components):
                self.assertEqual(self.budget(components)[0], 2)
        missing = str(self.ws.root / "nope.json")
        self.assertEqual(run_cli("budget", "--selection", missing)[0], 2)
        broken = self.ws.root / "broken.json"
        broken.write_text("{", encoding="utf-8")
        self.assertEqual(run_cli("budget", "--selection", str(broken))[0], 2)
        broken.write_text("{}", encoding="utf-8")
        self.assertEqual(run_cli("budget", "--selection", str(broken))[0], 2)
        self.assertEqual(run_cli("budget")[0], 2)


class CrdSchemaSet(unittest.TestCase):
    """The G2 schema set: twelve families as offline fixtures (Story 8.14, FR-61)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.data = shipped()
        cls.files = sorted(p for p in crd_cases.SCHEMA_DIR.rglob("*") if p.is_file())

    def families(self) -> dict[str, str]:
        return {
            kind: family["group"]
            for family in self.data["crd_families"]
            for kind in family["kinds"]
        }

    def schema_of(self, doc: dict[str, Any]) -> dict[str, Any]:
        group, _, version = doc["apiVersion"].rpartition("/")
        path = crd_cases.SCHEMA_DIR / group / f"{doc['kind'].lower()}_{version}.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_twelve_families_cover_every_catalog_kind(self) -> None:
        self.assertEqual(len(self.data["crd_families"]), 12)
        listed = set(self.families())
        for row in self.data["components"]:
            self.assertLessEqual(set(row["kinds"]), listed, row["id"])
        code, out, err = run_cli("validate", "--org-export", str(ORG_IDS))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("VALID", out)

    def test_a_kind_in_no_family_exits_one_with_no_schema(self) -> None:
        ws = Workspace(self)
        data = make_catalog()
        comp(data, 11)["kinds"] = ["Nope"]
        ws.write(data)
        code, _, err = run_cli(*ws.args("validate", "--manifest", str(ws.manifest)))
        self.assertEqual(code, 1)
        self.assertIn("C-11: kind Nope is not listed by any crd family: no schema", err)

    def test_every_listed_kind_has_a_schema_and_no_schema_is_extra(self) -> None:
        expected = {
            f"{group}/{kind.lower()}_{version}.json"
            for kind, group in self.families().items()
            for version in (crd_cases.KINDS[kind][1],)
        }
        self.assertEqual(set(crd_cases.KINDS), set(self.families()))
        found = {str(p.relative_to(crd_cases.SCHEMA_DIR)) for p in self.files}
        self.assertEqual(found, expected)
        for kind, (group, _, _) in crd_cases.KINDS.items():
            self.assertEqual(self.families()[kind], group, kind)

    def test_fixture_economy(self) -> None:
        """NFR-29: at most 60 schema files and a small share of the 600,000 bytes."""
        self.assertLessEqual(len(self.files), 60)
        size = sum(p.stat().st_size for p in self.files)
        self.assertLessEqual(size, 150_000)
        for path in self.files:
            self.assertEqual(path.suffix, ".json", path)
            json.loads(path.read_text(encoding="utf-8"))

    def test_every_valid_manifest_passes_its_schema(self) -> None:
        for kind, doc in crd_cases.valid().items():
            with self.subTest(kind):
                self.assertEqual(crd_cases.check(self.schema_of(doc), doc), [])

    def test_the_four_invalid_manifests_fail_with_a_named_finding(self) -> None:
        cases = crd_cases.invalid()
        self.assertEqual(len(cases), 4)
        for name, (doc, finding) in cases.items():
            with self.subTest(name):
                self.assertEqual(crd_cases.check(self.schema_of(doc), doc), [finding])

    def test_the_reader_names_enum_minimum_and_item_findings(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "a": {"enum": ["x"]},
                "n": {"type": "integer", "minimum": 1},
                "m": {"type": "object", "additionalProperties": {"type": "string"}},
            },
        }
        found = crd_cases.check(schema, {"a": "y", "n": 0, "m": {"k": 1}})
        self.assertEqual(
            found,
            ["a: must be one of ['x']", "n: below the minimum", "m.k: must be string"],
        )
        self.assertEqual(
            crd_cases.check({"type": "integer"}, True), [".: must be integer"]
        )
        self.assertEqual(
            crd_cases.check({"type": "array", "items": {"type": "string"}}, [1]),
            ["[0]: must be string"],
        )

    def test_the_runner_never_ignores_a_missing_schema(self) -> None:
        vector = fixtures_runner.crd_vector(Path("m.json"))
        self.assertNotIn("-ignore-missing-schemas", vector)
        self.assertIn("-strict", vector)
        location = vector[vector.index("-schema-location") + 1]
        self.assertTrue(location.startswith(str(crd_cases.SCHEMA_DIR)))
        text = (PLUGIN / "tests" / "fixtures_runner.py").read_text(encoding="utf-8")
        body = text[text.index("def check_crd") : text.index("def check_admission")]
        self.assertNotIn("ignore-missing", body)

    def test_the_runner_compares_every_kind_and_every_invalid_case(self) -> None:
        seen: list[dict[str, Any]] = []

        def validating(argv: list[str]) -> str:
            doc = json.loads(Path(argv[-1]).read_text(encoding="utf-8"))
            seen.append(doc)
            return "failed" if crd_cases.check(self.schema_of(doc), doc) else "passed"

        with mock.patch.object(fixtures_runner, "outcome", side_effect=validating):
            with contextlib.redirect_stdout(io.StringIO()):
                checks = fixtures_runner.check_crd()
        self.assertEqual(len(checks), len(crd_cases.KINDS) + 4)
        self.assertEqual(checks, [True] * len(checks))
        expected = [
            *crd_cases.valid().values(),
            *(doc for doc, _ in crd_cases.invalid().values()),
        ]
        self.assertEqual(seen, expected)

    def test_the_manifest_default_spec_is_an_independent_copy(self) -> None:
        first = crd_cases.manifest("Rollout")
        first["spec"]["selector"]["matchLabels"]["app"] = "changed"
        self.assertEqual(
            crd_cases.manifest("Rollout")["spec"], crd_cases.KINDS["Rollout"][2]
        )

    def test_supported_fields_pass_and_bad_values_fail(self) -> None:
        accepted = [
            ("ScheduledBackup", {"onlineConfiguration": {}, "method": "plugin"}),
            ("ScheduledBackup", {"target": "prefer-standby"}),
            ("Backup", {"target": "primary"}),
            ("Perses", {"tolerations": [{}]}),
            (
                "AnalysisTemplate",
                {"metrics": [{"name": "a", "consecutiveErrorLimit": 2}]},
            ),
            ("VMProbe", {"params": {}}),
            ("PodMonitor", {"labelLimit": 3, "targetLimit": 4}),
            ("ServiceMonitor", {"labelNameLengthLimit": 3, "targetLimit": 4}),
            ("Rollout", {"progressDeadlineSeconds": 60}),
            ("GRPCRoute", {"rules": [{"matches": [], "backendRefs": []}]}),
        ]
        rejected = [
            ("ScheduledBackup", {"method": "other"}),
            ("ScheduledBackup", {"target": "other"}),
            ("Backup", {"target": "other"}),
            ("Perses", {"toleration": []}),
            ("AnalysisRun", {"metrics": [{}]}),
            ("AnalysisRun", {"metrics": [{"name": "a", "surprise": 1}]}),
            ("Plan", {"upgrade": {"image": "i", "surprise": 1}}),
            ("Gateway", {"listeners": []}),
            ("GRPCRoute", {"rules": [{"surprise": 1}]}),
        ]
        for kind, change in accepted + rejected:
            doc = crd_cases.manifest(kind, {**crd_cases.KINDS[kind][2], **change})
            found = crd_cases.check(self.schema_of(doc), doc)
            with self.subTest(kind=kind, change=change):
                if (kind, change) in accepted:
                    self.assertEqual(found, [])
                else:
                    self.assertTrue(found)

    def test_the_perses_decision_is_recorded_in_degrade_notes(self) -> None:
        notes = self.data["degrade_notes"]
        self.assertEqual(len(notes), 1)
        self.assertTrue(
            notes[0].startswith("perses: the open item on the Perses kinds")
        )
        for kind in ("Perses", "PersesDashboard", "PersesDatasource"):
            self.assertIn(kind, notes[0])
        perses = next(f for f in self.data["crd_families"] if f["name"] == "perses")
        self.assertEqual(
            perses["kinds"], ["Perses", "PersesDashboard", "PersesDatasource"]
        )

    def test_degrade_notes_must_be_a_list_of_notes(self) -> None:
        ws = Workspace(self)
        for bad in ("x", [1], [" "]):
            with self.subTest(bad=bad):
                data = make_catalog()
                data["degrade_notes"] = bad
                ws.write(data)
                code, _, err = run_cli(*ws.args("validate"))
                self.assertEqual(code, 1)
                self.assertIn("catalog: degrade_notes must be a list of non-empty", err)
        data = make_catalog()
        data["degrade_notes"] = ["a note"]
        ws.write(data)
        self.assertEqual(run_cli(*ws.args("validate"))[0], 0)

    def manifests(self, docs: list[dict[str, Any]]) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "render.yaml"
        path.write_text("---\n".join(miniyaml.dumps(d) for d in docs), encoding="utf-8")
        return path

    def test_schemas_passes_when_every_rendered_kind_has_a_schema(self) -> None:
        other = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "s"}}
        path = self.manifests([*crd_cases.valid().values(), other, {"x": 1}])
        code, out, err = run_cli("schemas", str(path))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out.strip(), f"SCHEMAS: {len(crd_cases.KINDS)} documents covered"
        )

    def test_a_pinned_version_absent_from_schema_dir_is_not_run_and_escalates(
        self,
    ) -> None:
        doc = crd_cases.manifest("Application")
        doc["apiVersion"] = "argoproj.io/v1beta9"
        path = self.manifests([doc, crd_cases.manifest("Plan")])
        code, out, err = run_cli("schemas", str(path))
        self.assertEqual((code, out), (1, ""))
        self.assertIn(
            "not run (unsupported input): Application argoproj.io/v1beta9", err
        )
        self.assertEqual(err.count("not run"), 1)

    def test_an_empty_schema_dir_leaves_every_kind_without_a_schema(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = self.manifests([crd_cases.manifest("Certificate")])
        code, _, err = run_cli("schemas", str(path), "--schema-dir", tmp.name)
        self.assertEqual(code, 1)
        self.assertIn("Certificate cert-manager.io/v1 has no schema", err)

    def test_an_input_with_no_crd_document_is_not_run_and_escalates(self) -> None:
        other = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "s"}}
        for docs in ([other], [{"x": 1}]):
            with self.subTest(docs=docs):
                code, out, err = run_cli("schemas", str(self.manifests(docs)))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("not run (unsupported input): no document of a", err)
        empty = self.manifests([other])
        empty.write_text("", encoding="utf-8")
        code, out, err = run_cli("schemas", str(empty))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("not run (unsupported input): no document of a", err)

    def test_a_crd_kind_that_no_family_lists_is_not_run_and_escalates(self) -> None:
        stray = {
            "apiVersion": "external-secrets.io/v1",
            "kind": "ExternalSecret",
            "metadata": {"name": "s"},
        }
        builtin = {"apiVersion": "networking.k8s.io/v1", "kind": "Ingress"}
        migration = {
            "apiVersion": "storagemigration.k8s.io/v1alpha1",
            "kind": "StorageVersionMigration",
        }
        path = self.manifests([crd_cases.manifest("Plan"), stray, builtin, migration])
        code, out, err = run_cli("schemas", str(path))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("ExternalSecret external-secrets.io/v1 belongs to no", err)
        self.assertEqual(err.count("not run"), 1)

    def test_an_empty_or_malformed_family_list_is_a_usage_error(self) -> None:
        ws = Workspace(self)
        path = self.manifests([crd_cases.manifest("Plan")])
        for bad in ([], "x", [{"name": "a"}], [{"name": "a", "kinds": []}]):
            with self.subTest(bad=bad):
                data = make_catalog()
                data["crd_families"] = bad
                ws.write(data)
                code, _, err = run_cli(
                    "schemas", str(path), "--catalog", str(ws.catalog)
                )
                self.assertEqual(code, 2)
                self.assertIn("crd_families must be a non-empty list", err)

    def test_schemas_refuses_an_unreadable_input(self) -> None:
        missing = str(Path(tempfile.gettempdir()) / "no-such-render.yaml")
        self.assertEqual(run_cli("schemas", missing)[0], 2)
        ws = Workspace(self)
        path = self.manifests([crd_cases.manifest("Plan")])
        code, _, _ = run_cli("schemas", str(path), "--catalog", str(ws.root / "x"))
        self.assertEqual(code, 2)
        path.write_text("a: [", encoding="utf-8")
        self.assertEqual(run_cli("schemas", str(path))[0], 2)


if __name__ == "__main__":
    unittest.main()
