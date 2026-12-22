import unittest

from tests import support

import _cases  # isort: skip


class CasesTest(support.RepoTest):
    def plugin_object(self):
        return _cases.load_plugins(self.root)[0]

    def test_reads_cases_from_both_formats(self):
        self.write(
            "plugins/demo/evals/outcome/group/outcome-yaml/case.yaml",
            """\
            schema_version: "1.1"
            name: outcome-yaml
            tags: [outcome]
            execution:
              allowed_tools: [Write]
            context:
              scaffold_script: fixture.sh
            graders:
              - name: inline
                type: llm
              - just-a-string
            """,
        )
        self.write("plugins/demo/evals/results/old/prompt.md", "ignored\n")
        self.write("plugins/demo/evals/mocks/server/tool.md", "ignored\n")
        cases = {c.name: c for c in self.plugin_object().cases()}
        self.assertNotIn("old", cases)
        case = cases["outcome-yaml"]
        self.assertEqual(
            (case.layer, case.tags, case.allowed_tools, case.scaffold),
            ("outcome", ("outcome",), ("Write",), True),
        )
        self.assertEqual(case.graders, ({"name": "inline", "type": "llm"},))
        self.assertEqual(case.declared_names, ("outcome-yaml",))
        self.assertEqual(cases["quiet-weather"].group, "quiet")
        self.assertEqual(cases["alpha--tune"].components, ("skill-alpha",))

    def test_plugin_without_evals_has_no_cases(self):
        plugin = _cases.Plugin("none", self.root / "nowhere")
        self.assertEqual(plugin.cases(), [])

    def test_frontmatter_variants(self):
        plain = self.write("a.md", "no block\n")
        unclosed = self.write("b.md", "---\nx: 1\n")
        empty = self.write("c.md", "---\n---\nbody\n")
        for path in (plain, unclosed, empty, self.write("d.md", "")):
            self.assertEqual(_cases.frontmatter(path), {})

    def test_broken_files_are_named(self):
        for content, wanted in (
            ("---\n: [\n---\n", "invalid YAML"),
            ("---\n- a\n---\n", "expected a YAML mapping"),
        ):
            with self.assertRaisesRegex(_cases.EvalError, wanted):
                _cases.frontmatter(self.write("bad.md", content))
        with self.assertRaisesRegex(_cases.EvalError, "invalid JSON"):
            _cases.read_json(self.write("bad.json", "{"))
        with self.assertRaisesRegex(_cases.EvalError, "expected a JSON object"):
            _cases.read_object(self.write("list.json", "[]"))
        self.case("outcome", "outcome-bad", [])
        self.write(
            "plugins/demo/evals/outcome/outcome-bad/prompt.md",
            "---\ntags: capability\n---\nx\n",
        )
        with self.assertRaisesRegex(_cases.EvalError, "list of strings"):
            self.plugin_object().cases()

    def test_unknown_plugin(self):
        with self.assertRaisesRegex(_cases.EvalError, "unknown plugin: nope"):
            _cases.load_plugins(self.root, ["nope"])
        self.assertEqual(len(_cases.load_plugins(self.root, ["demo"])), 1)

    def test_behavior_paths(self):
        self.write("plugins/demo/README.md", "r")
        self.write("plugins/demo/.eval-stubs-x/git", "s")
        self.write("plugins/demo/scripts/__pycache__/a.pyc", "c")
        plugin = self.plugin_object()
        names = {p.relative_to(plugin.root).as_posix() for p in plugin.behavior_files()}
        self.assertIn("skills/alpha/SKILL.md", names)
        self.assertFalse({"README.md", ".eval-stubs-x/git"} & names)
        self.assertFalse(any(n.startswith("evals/") for n in names))
        self.assertFalse(plugin.is_behavior_path(""))


if __name__ == "__main__":
    unittest.main()
