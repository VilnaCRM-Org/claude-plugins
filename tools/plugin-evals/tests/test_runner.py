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
        self.assertEqual(_runner.cli_version(str(self.claude), self.env), "2.1.355")
        for version, wanted in (("2.1.268 (x)", "older than 2.1.269"), ("?", "read")):
            self.fake(version=version)
            with self.assertRaisesRegex(_cases.EvalError, wanted):
                _runner.cli_version(str(self.claude), self.env)

    def test_claude_is_resolved_to_an_absolute_path(self):
        self.assertEqual(_runner.find_claude(self.env), str(self.claude))
        with _runner.stubs(self.plugin_object) as directory:
            stubbed = _runner.child_env(self.env, directory)
            self.assertEqual(_runner.find_claude(stubbed), str(directory / "claude"))
        with self.assertRaisesRegex(_cases.EvalError, "not on PATH"):
            _runner.find_claude({"PATH": "/nonexistent"})

    def test_only_a_subscription_login_is_accepted(self):
        _runner.check_login(str(self.claude), self.env)
        for auth in (
            "not json",
            '{"loggedIn": false}',
            '{"loggedIn": true, "apiProvider": "firstParty", "authMethod": "api_key"}',
            '{"loggedIn": true, "apiProvider": "bedrock", "authMethod": "claude.ai"}',
        ):
            self.fake(auth=auth)
            with self.assertRaisesRegex(_cases.EvalError, "subscription"):
                _runner.check_login(str(self.claude), self.env)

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

    def test_another_yq_stops_the_suite_where_profiles_are_validated(self):
        selected = [(self.plugin_object, [self.cases["safety-push"]])]
        yq = self.claude.parent / "yq"
        yq.write_text("#!/bin/sh\necho 'yq 0.0.0'\n")
        yq.chmod(0o755)
        _runner.check_yq(selected, self.env)
        self.write("plugins/demo/scripts/validate-profile.sh", "")
        with self.assertRaisesRegex(_cases.EvalError, "mikefarah yq, which demo"):
            _runner.check_yq(selected, self.env)
        _runner.check_yq([(self.plugin_object, [self.cases["alpha--tune"]])], self.env)
        _runner.check_yq(selected, {"PATH": "/nonexistent"})
        yq.write_text("#!/bin/sh\necho 'yq (https://github.com/mikefarah/yq/) v4'\n")
        _runner.check_yq(selected, self.env)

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
        settings = _runner.Settings("claude", "worker", "judge", "2.1.355")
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
        forced = _runner.Settings("c", "w", "j", "v", "with-without")
        self.assertEqual(forced.ablation_for(case), "with-without")

    def test_stubs_live_inside_the_plugin_only_while_in_use(self):
        with _runner.stubs(self.plugin_object) as directory:
            self.assertEqual(directory.parent, self.plugin)
            self.assertTrue(_runner.os.access(directory / "kubectl", _runner.os.X_OK))
        self.assertFalse(directory.exists())

    def test_leftovers_of_dead_suites_are_removed(self):
        mine = self.plugin / f".bin-{_runner.os.getpid()}-a"
        dead = self.plugin / ".bin-999999999-a"
        odd = self.plugin / ".bin-keep"
        for directory in (mine, dead, odd):
            directory.mkdir()
        _runner.remove_leftovers(self.plugin_object)
        self.assertEqual(
            [mine.exists(), dead.exists(), odd.exists()], [True, False, True]
        )
        with mock.patch.object(_runner.os, "kill", side_effect=PermissionError):
            self.assertTrue(_runner._is_running(1))

    def test_stubs_are_removed_after_a_crash(self):
        with self.assertRaises(RuntimeError), _runner.stubs(self.plugin_object):
            raise RuntimeError("crash")
        self.assertEqual(list(self.plugin.glob(".bin-*")), [])

    def test_stubs_say_nothing_about_tests(self):
        for path in _runner.STUB_SOURCE.iterdir():
            text = path.read_text().lower()
            for word in ("eval", "stub", "stand-in", "test"):
                self.assertNotIn(word, text, path.name)

    def test_run_case_without_a_result_is_an_error(self):
        self.fake(replies={"alpha--tune": [{"no_result": True}]})
        settings = _runner.Settings(str(self.claude), "w", "j", "v")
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
        self.assertEqual(
            _runner.validate(str(self.claude), self.plugin_object, self.env), []
        )
        self.fake(validate_output="✗ a/b: bad\nCouldn't load 1 case file")
        self.assertEqual(
            _runner.validate(str(self.claude), self.plugin_object, self.env),
            ["✗ a/b: bad"],
        )
        self.fake(validate_exit=1, validate_output="refused")
        self.assertIn(
            "exit 1",
            _runner.validate(str(self.claude), self.plugin_object, self.env)[0],
        )


if __name__ == "__main__":
    unittest.main()
