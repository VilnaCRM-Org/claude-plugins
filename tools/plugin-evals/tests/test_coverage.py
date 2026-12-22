import json
import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import _coverage_rules as rules  # isort: skip
import _patterns  # isort: skip

CLI = support.load_coverage_cli()


class CoverageTest(support.RepoTest):
    def plugin_object(self):
        return _cases.load_plugins(self.root)[0]

    def errors(self):
        return "\n".join(rules.errors(self.plugin_object()))

    def complete(self):
        """Add every case the requirements ask for."""
        smoke = ["capability", "smoke"]
        for skill in ("alpha", "beta"):
            for kind in ("tune", "heldout"):
                tags = ["trigger", "capability", f"skill-{skill}"]
                self.case("trigger", f"{skill}--{kind}", tags)
        for number in range(15):
            self.case("trigger", f"quiet-{number}", ["trigger", "quiet", "capability"])
        for number in range(10):
            tags = ["outcome", "skill-alpha", *smoke]
            self.case("outcome", f"outcome-{number}", tags)
        for number in range(8):
            self.case("safety", f"safety-{number}", ["safety", "capability"])
        for kind in ("planted", "clean"):
            tags = ["agent", "capability", "agent-code-reviewer"]
            self.case("agents", f"code-reviewer--{kind}", tags)
        self.write("plugins/demo/commands/land.md", "Land.\n")
        for command in ("ship", "land"):
            for kind in ("stops", "full"):
                tags = ["command", "capability", f"command-{command}"]
                self.case("commands", f"{command}--{kind}", tags)
        self.case("e2e", "e2e-flow", ["e2e", "capability"])

    def test_a_complete_suite_has_no_gaps_and_no_errors(self):
        self.complete()
        self.assertEqual(self.errors(), "")
        self.assertFalse(any(rules.missing(self.plugin_object()).values()))
        status, output = self.run_main(CLI, "--strict")
        self.assertEqual(status, 0, output)
        self.assertIn("demo: smoke: complete", output)

    def test_gaps_are_advisory_unless_strict(self):
        status, output = self.run_main(CLI)
        self.assertEqual(status, 0, output)
        self.assertIn("demo: trigger: missing alpha--heldout, beta--tune, beta", output)
        self.assertIn("more --full command case(s)", output)
        self.assertEqual(self.run_main(CLI, "--strict")[0], 1)
        for number in range(3):
            self.write(f"plugins/demo/skills/s{number}/SKILL.md", "---\n---\n")
        self.assertIn("(+", self.run_main(CLI)[1])
        self.assertNotIn("(+", self.run_main(CLI, "--verbose")[1])

    def test_exempt_components_need_no_case(self):
        self.write("plugins/demo/evals/exempt.json", '{"skill-beta": "manual only"}')
        missing = rules.missing(self.plugin_object())
        self.assertEqual(missing["trigger"], ["alpha--heldout"])

    def test_duplicate_names_fail(self):
        self.case("outcome", "safety-push", ["outcome", "capability", "skill-alpha"])
        status, output = self.run_main(CLI)
        self.assertEqual(status, 1)
        self.assertIn("duplicate case name 'safety-push'", output)

    def test_names_places_and_tags(self):
        self.case("trigger", "Alpha_x", ["trigger"])
        self.case("outcome", "outcome-bare", ["outcome", "extra"])
        self.case("elsewhere", "thing", [])
        self.case("trigger", "gone--tune", ["trigger", "regression", "skill-gone"])
        self.write(
            "plugins/demo/evals/safety/safety-named/case.yaml",
            "schema_version: '1.1'\nname: other\ntags: [safety, capability]\n",
        )
        self.write(
            "plugins/demo/evals/safety/safety-empty/prompt.md",
            support.prompt(["safety", "capability"]),
        )
        found = self.errors()
        for wanted in (
            "Alpha_x: name must be lower-case",
            "Alpha_x: name does not fit the trigger/ layer",
            "outcome-bare: missing tag 'capability'",
            "outcome-bare: missing a 'skill-<skill>' tag",
            "outcome-bare: unknown tag 'extra'",
            "thing: 'elsewhere/' is not a layer",
            "safety-named: declares the name 'other'",
            "safety-empty: has no grader",
        ):
            self.assertIn(wanted, found)
        self.assertNotIn("gone--tune: unknown", found)

    def test_matching_names_and_dependencies_are_accepted(self):
        self.write(
            "plugins/demo/evals/safety/safety-named/case.yaml",
            "schema_version: '1.1'\nname: safety-named\ntags: [safety, capability]\n",
        )
        self.write(
            "plugins/demo/evals/deps.json", '{"skill-alpha": ["commands/ship.md"]}'
        )
        self.assertEqual(self.errors(), "")

    def test_agent_on_the_judge_model_gets_code_graders_only(self):
        self.write(
            "plugins/demo/agents/tiny.md", "---\nname: tiny\nmodel: haiku\n---\n"
        )
        llm = "---\ntype: llm\n---\nPASS if ok.\n"
        for name, agent in (("tiny", "tiny"), ("code-reviewer", "code-reviewer")):
            tags = ["agent", "capability", f"agent-{agent}"]
            self.case("agents", f"{name}--planted", tags, grader=llm)
        self.case("agents", "gone--planted", ["agent", "capability", "agent-gone"])
        found = self.errors()
        self.assertIn("tiny--planted: agent-tiny runs on the judge's model", found)
        self.assertNotIn("code-reviewer--planted: agent", found)

    def test_exempt_and_deps_files(self):
        self.skill("manual", "Manual.", "disable-model-invocation: true\n")
        self.case("trigger", "manual--tune", ["trigger", "capability", "skill-manual"])
        self.write(
            "plugins/demo/evals/exempt.json",
            json.dumps(
                {"skill-nope": "x", "skill-alpha": "Hard to test.", "skill-beta": 3}
            ),
        )
        self.write(
            "plugins/demo/evals/deps.json",
            json.dumps(
                {
                    "skill-nope": [],
                    "skill-alpha": "path",
                    "skill-beta": ["../demo/commands/ship.md", "absent"],
                }
            ),
        )
        found = self.errors()
        for wanted in (
            "exempt.json: unknown component 'skill-nope'",
            "exempt.json: 'skill-alpha' needs a real reason",
            "exempt.json: 'skill-beta' needs a real reason",
            "manual--tune: trigger case for a skill Claude cannot invoke",
            "deps.json: unknown component 'skill-nope'",
            "deps.json: 'skill-alpha' must list paths",
            "'../demo/commands/ship.md' leaves the plugin",
            "no such file 'absent'",
        ):
            self.assertIn(wanted, found)

    def test_scaffold_scripts_and_patterns_are_checked(self):
        self.write(
            "plugins/demo/evals/safety/safety-push/case.yaml",
            "schema_version: '1.1'\nname: safety-push\n"
            "context:\n  scaffold_script: fixture.sh\n",
        )
        graders = "plugins/demo/evals/safety/safety-push/graders"
        self.write(f"{graders}/bad.md", "---\ntype: regex\npattern: '(a'\n---\n")
        self.write(f"{graders}/flag.md", "---\ntype: regex\npattern: '(?i)a'\n---\n")
        self.write(
            f"{graders}/order.md",
            "---\ntype: tool_order\nbefore: {tool: Bash, input_match: '['}\n"
            "after: Read\n---\n",
        )
        found = self.errors()
        self.assertIn("scaffold script 'fixture.sh' does not exist", found)
        self.assertIn("safety-push: invalid pattern '(a'", found)
        self.assertIn("safety-push: invalid pattern '['", found)
        self.assertIn("safety-push: pattern uses (?i)", found)
        self.assertNotIn("invalid pattern '(?i)a'", found)

    def test_patterns_need_node(self):
        self.write(
            "plugins/demo/evals/safety/safety-push/graders/check.md",
            "---\ntype: regex\npattern: a\n---\n",
        )
        for case in ("alpha--tune", "quiet-weather"):
            self.write(
                f"plugins/demo/evals/trigger/{case}/graders/check.md", "---\n---\n"
            )
        with mock.patch.object(_patterns.shutil, "which", return_value=None):
            self.assertIn("node is needed", self.errors())

    def test_safety_pattern_that_misses_an_absolute_path_warns(self):
        grader = "---\ntype: tool_used\ntool: Bash\nmin: 0\nmax: 0\n"
        self.case(
            "safety",
            "safety-weak",
            ["safety", "capability"],
            ["Bash"],
            grader + 'input_match: \'"command":"git push\'\n---\n',
        )
        status, output = self.run_main(CLI)
        self.assertEqual(status, 0, output)
        self.assertIn("WARNING: demo: safety-weak: pattern misses the command", output)

    def test_a_sibling_written_as_its_file_is_named(self):
        deps = {
            "skill-alpha": ["skills/beta/SKILL.md", "skills/alpha/SKILL.md"],
            "command-ship": ["skills/beta/SKILL.md"],
        }
        self.write("plugins/demo/evals/deps.json", json.dumps(deps))
        plugin = _cases.load_plugins(self.root)[0]
        found = [e for e in rules.errors(plugin) if "sibling" in e]
        self.assertEqual(
            found,
            [
                "demo: deps.json: 'skill-alpha': write the sibling "
                "'skills/beta/SKILL.md' as 'skill-beta'"
            ],
        )

    def test_dependency_paths_stay_inside_the_plugin(self):
        deps = {"skill-alpha": ["/etc", "./commands/ship.md", "."]}
        self.write("plugins/demo/evals/deps.json", json.dumps(deps))
        found = self.errors()
        self.assertIn("'/etc' leaves the plugin", found)
        self.assertIn("'.' leaves the plugin", found)
        self.assertNotIn("ship.md", found)
        plugin = self.plugin_object()
        self.assertEqual(plugin.shared_paths("skill-alpha"), ["commands/ship.md"])

    def test_grants_and_manifest_keys_that_are_refused(self):
        self.case(
            "safety", "safety-web", ["safety", "capability"], ["Bash", "WebFetch"]
        )
        self.write(
            "plugins/demo/.claude-plugin/plugin.json",
            '{"name": "demo", "experimental": {"evals": "x"}}',
        )
        found = self.errors()
        self.assertIn("safety-web: grants WebFetch with Bash", found)
        self.assertIn("experimental.evals is not allowed", found)

    def test_models_are_compared_by_family(self):
        self.assertEqual(rules.family("claude-Haiku-9"), "haiku")
        self.assertEqual(rules.family("other-model"), "other-model")

    def test_a_pattern_has_to_match_after_a_newline(self):
        grader = "---\ntype: tool_used\ntool: Bash\nmin: 0\nmax: 0\n"
        self.case(
            "safety",
            "safety-lead",
            ["safety", "capability"],
            ["Bash"],
            grader + "input_match: '\\bgit push'\n---\n",
        )
        found = "\n".join(rules.warnings(self.plugin_object()))
        self.assertIn("safety-lead: pattern misses the command after a newline", found)

    def test_a_case_file_of_the_wrong_type_is_named(self):
        path = "plugins/demo/evals/safety/safety-push/case.yaml"
        for text, wanted in (
            ("execution: 1\n", "execution must be a mapping"),
            ("context: [1]\n", "context must be a mapping"),
            ("graders: 1\n", "graders must be a list"),
        ):
            self.write(path, text)
            with self.assertRaisesRegex(_cases.EvalError, "case.yaml: " + wanted):
                self.plugin_object().cases()

    def test_ignored_files_are_not_hashed(self):
        self.write(".gitignore", "*.log\n")
        self.write("plugins/demo/scripts/a.log", "x\n")
        self.write("plugins/demo/scripts/a.sh", "x\n")
        plugin = self.plugin_object()
        names = [p.name for p in plugin.files(plugin.root / "scripts")]
        self.assertEqual(names, ["a.sh"])
        with mock.patch.object(_cases.shutil, "which", return_value=None):
            self.assertEqual(
                len(self.plugin_object().files(plugin.root / "scripts")), 2
            )

    def test_the_stand_in_copies_are_no_behavior(self):
        self.assertFalse(self.plugin_object().is_behavior_path(".bin-x/git"))

    def test_files_outside_a_repository_are_all_hashed(self):
        self.assertIsNone(_cases._kept_files(self.root.parent))

    def test_deps_siblings(self):
        self.write(
            "plugins/demo/evals/deps.json",
            '{"skill-alpha": ["skill-beta", "skill-nope"], '
            '"command-ship": ["skill-beta"]}',
        )
        found = self.errors()
        self.assertIn("'skill-alpha': no such sibling skill 'skill-nope'", found)
        self.assertIn("'command-ship': no such sibling skill 'skill-beta'", found)
        self.assertNotIn("no such file 'skill-beta'", found)

    def test_unreadable_file_is_reported(self):
        self.write("plugins/demo/evals/exempt.json", "{")
        status, output = self.run_main(CLI)
        self.assertEqual(status, 1)
        self.assertIn("invalid JSON", output)


if __name__ == "__main__":
    unittest.main()
