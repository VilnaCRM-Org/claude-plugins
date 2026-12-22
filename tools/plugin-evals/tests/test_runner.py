import json
import pathlib
import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import _runner  # isort: skip

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "result-2.1.356.json"


class ParseTest(unittest.TestCase):
    def test_recorded_result(self):
        document = json.loads(FIXTURE.read_text())
        name = document["cases"][0]["name"]
        chunk = _runner.parse_result(document, name)
        self.assertEqual(chunk.attempts, [{"score": 1.0, "passed": True, "errors": []}])
        self.assertEqual((chunk.partial, chunk.usage_limit), (None, False))
        self.assertGreater(chunk.cost_usd, 0)
        self.assertEqual(_runner.parse_result(document, "other").attempts, [])

    def test_partial_result(self):
        for reason, wanted in (("cost_ceiling", "cost_ceiling"), (None, "partial")):
            document = {"partial": True, "partialReason": reason, "cases": []}
            self.assertEqual(_runner.parse_result(document, "c").partial, wanted)
        self.assertEqual(
            _runner.parse_result({"cases": [{"name": "c"}]}, "c").cost_usd, 0
        )

    def test_error_kinds(self):
        for run, wanted in (
            ({"error": None}, []),
            ({"error": "timed out after 300s"}, ["timeout"]),
            ({"error": "Reached maximum number of turns (3)"}, ["max-turns"]),
            ({"error": "API Error: 500"}, ["api-error"]),
            ({"error": "scaffold failed"}, ["error"]),
            ({"error": "You've hit your session limit"}, ["usage-limit"]),
            ({"error": "You've hit your limit · resets 3pm"}, ["usage-limit"]),
            ({"error": "Claude AI usage limit reached|1"}, ["usage-limit"]),
            ({"error": "API Error: 429 rate_limit_error"}, ["usage-limit"]),
            ({"aborted": {"tool": "x"}}, ["aborted"]),
            ({"skippedPaidGraders": True}, ["skipped-graders"]),
            (
                {"graders": [{"passed": False, "explanation": "usage limit reached"}]},
                ["usage-limit"],
            ),
            (
                {"graders": [{"passed": False, "explanation": "ignores rate limits"}]},
                [],
            ),
        ):
            self.assertEqual(_runner.error_kinds(run), wanted, run)

    def test_usage_limit_in_the_baseline_arm_counts(self):
        arms = {"without": [{"score": 0, "error": "usage limit"}], "with": []}
        document = {"cases": [{"name": "c", "arms": arms}]}
        chunk = _runner.parse_result(document, "c")
        self.assertTrue(chunk.usage_limit)
        self.assertEqual(chunk.without_scores, [])

    def test_child_env_drops_credentials_and_providers(self):
        base = {name: "x" for name in _runner.REMOVED_VARIABLES}
        base |= {"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "t"}
        env = _runner.child_env(base)
        self.assertEqual(env, {"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "t"})
        self.assertEqual(_runner.child_env(base, "/s")["PATH"], "/s:/bin")
        self.assertTrue(_runner.child_env({}, "/s")["PATH"].startswith("/s:"))


class ProcessTest(support.RepoTest):
    def setUp(self):
        super().setUp()
        self.plugin_object = _cases.load_plugins(self.root)[0]
        self.cases = {c.name: c for c in self.plugin_object.cases()}
        self.env = dict(_runner.os.environ)

    def test_version_gate(self):
        self.assertEqual(_runner.cli_version(self.env), "2.1.355")
        for version, wanted in (("2.1.268 (x)", "older than 2.1.269"), ("?", "read")):
            self.fake(version=version)
            with self.assertRaisesRegex(_cases.EvalError, wanted):
                _runner.cli_version(self.env)
        with self.assertRaisesRegex(_cases.EvalError, "not on PATH"):
            _runner.cli_version({"PATH": "/nonexistent"})

    def test_only_a_subscription_login_is_accepted(self):
        _runner.check_login(self.env)
        for auth in (
            "not json",
            '{"loggedIn": false}',
            '{"loggedIn": true, "apiProvider": "firstParty", "authMethod": "api_key"}',
            '{"loggedIn": true, "apiProvider": "bedrock", "authMethod": "claude.ai"}',
        ):
            self.fake(auth=auth)
            with self.assertRaisesRegex(_cases.EvalError, "subscription"):
                _runner.check_login(self.env)

    def test_sandbox_requirements(self):
        shell = [self.cases["safety-push"]]
        _runner.check_sandbox([self.cases["alpha--tune"]])
        with mock.patch.object(_runner.sys, "platform", "linux"):
            _runner.check_sandbox(shell)
            with mock.patch.object(_runner.shutil, "which", return_value=None):
                with self.assertRaisesRegex(_cases.EvalError, "bwrap, socat"):
                    _runner.check_sandbox(shell)
        nix = self.root / "nix"
        self.write("nix/kubectl", "x")
        with mock.patch.object(_runner.sys, "platform", "darwin"):
            _runner.check_sandbox(shell)
            with mock.patch.object(_runner, "NIX_PROFILE", nix):
                with self.assertRaisesRegex(_cases.EvalError, "holds kubectl"):
                    _runner.check_sandbox(shell)

    def test_command_grants_tools_and_scaffolds_per_case(self):
        directory = self.case(
            "outcome",
            "outcome-x",
            [],
            ["Read", "Bash(npm test *)", "Write", "mcp__s__t"],
        )
        self.write(
            f"{directory}/case.yaml",
            "schema_version: '1.1'\nname: outcome-x\ncontext:\n  scaffold_script: f\n",
        )
        case = {c.name: c for c in self.plugin_object.cases()}["outcome-x"]
        settings = _runner.Settings("worker", "judge", "2.1.355")
        output = self.root / "out"
        args = _runner.command(self.plugin_object, case, settings, 3, 1.5, output)
        self.assertIn("--scaffold", args)
        self.assertEqual(
            args[args.index("--allow-tools") + 1 :],
            ["Bash(npm test *)", "Write", "mcp__s__t"],
        )
        self.assertEqual(args[args.index("--ablation") + 1], "with-without")
        self.assertEqual(args[args.index("--max-cost-usd") + 1], "1.5000")
        trigger = self.cases["alpha--tune"]
        plain = _runner.command(self.plugin_object, trigger, settings, 3, 1, output)
        self.assertNotIn("--allow-tools", plain)
        self.assertNotIn("--scaffold", plain)
        self.assertEqual(plain[plain.index("--ablation") + 1], "none")
        forced = _runner.Settings("w", "j", "v", "none")
        self.assertEqual(forced.ablation_for(case), "none")

    def test_stubs_live_inside_the_plugin_only_while_in_use(self):
        with _runner.stubs(self.plugin_object) as directory:
            self.assertEqual(directory.parent, self.plugin)
            self.assertTrue(_runner.os.access(directory / "kubectl", _runner.os.X_OK))
        self.assertFalse(directory.exists())

    def test_run_case_without_a_result_is_an_error(self):
        self.fake(replies={"alpha--tune": [{"no_result": True}]})
        settings = _runner.Settings("w", "j", "v")
        with self.assertRaisesRegex(_cases.EvalError, "no result .exit 1.: boom"):
            _runner.run_case(
                self.plugin_object,
                self.cases["alpha--tune"],
                settings,
                3,
                1.0,
                self.root / "out",
                self.env,
            )

    def test_validate(self):
        self.assertEqual(_runner.validate(self.plugin_object, self.env), [])
        self.fake(validate_output="✗ a/b: bad\nCouldn't load 1 case file")
        self.assertEqual(_runner.validate(self.plugin_object, self.env), ["✗ a/b: bad"])
        self.fake(validate_exit=1, validate_output="refused")
        self.assertIn("exit 1", _runner.validate(self.plugin_object, self.env)[0])


if __name__ == "__main__":
    unittest.main()
