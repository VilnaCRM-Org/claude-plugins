"""Tests of the component catalog schema, validate, show and guide-rows (Story 8.5)."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import runpy
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import component_catalog  # noqa: E402
import miniyaml  # noqa: E402

SCRIPT = PLUGIN / "scripts" / "component_catalog.py"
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


if __name__ == "__main__":
    unittest.main()
