import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import _runner  # isort: skip

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "result-2.1.356.json"
# Read at import: the repository tests lift both limits.
LIMITS = (_runner.DENIED_TMP, _runner.MAX_TMPDIR)


def document(runs=None, without=None, **fields):
    arms = {"with": runs or [], "without": without or []}
    cases = [{"name": "c", "arms": arms}]
    base = {"schemaVersion": 1, "costUsd": 0.1, "cases": cases}
    return base | fields


class ParseTest(unittest.TestCase):
    def test_recorded_result(self):
        document = json.loads(FIXTURE.read_text())
        name = document["cases"][0]["name"]
        chunk = _runner.parse_result(document, name)
        self.assertEqual(chunk.attempts, [{"score": 1.0, "passed": True, "errors": []}])
        self.assertEqual((chunk.partial, chunk.usage_limit), (None, False))
        self.assertGreater(chunk.cost_usd, 0)
        with self.assertRaisesRegex(_cases.EvalError, "does not report"):
            _runner.parse_result(document, "other")

    def test_partial_result(self):
        for reason, wanted in (("cost_ceiling", "cost_ceiling"), (None, "partial")):
            chunk = _runner.parse_result(
                document(partial=True, partialReason=reason), "c"
            )
            self.assertEqual(chunk.partial, wanted)
        unstarted = document(cases=[], partial=True)
        self.assertEqual(_runner.parse_result(unstarted, "c").attempts, [])
        self.assertEqual(_runner.parse_result(document(costUsd=None), "c").cost_usd, 0)

    def test_a_changed_result_format_is_an_error(self):
        for found, wanted in (
            (document(schemaVersion=2), "schemaVersion 2"),
            ({"schemaVersion": 1}, "no costUsd"),
            (document(cases=[]), "does not report"),
            (document([{"error": None}]), "no score"),
        ):
            with self.assertRaisesRegex(_cases.EvalError, wanted):
                _runner.parse_result(found, "c")

    def test_a_partly_passed_run_or_one_out_of_turns_fails(self):
        runs = [
            {"score": 1.0, "error": None},
            {"score": 0.998, "error": None},
            {"score": 1.0, "error": "Reached maximum number of turns (3)"},
            {"error": "timed out"},
        ]
        chunk = _runner.parse_result(document(runs), "c")
        self.assertEqual(
            [a["passed"] for a in chunk.attempts], [True, False, False, False]
        )
        self.assertEqual(chunk.attempts[2]["errors"], [])
        self.assertTrue(chunk.errored and chunk.timed_out)

    def test_failed_graders_are_named(self):
        graders = [
            {"name": "a", "passed": False},
            {"name": "b", "passed": True},
            {"name": "c", "passed": False, "scored": False},
        ]
        chunk = _runner.parse_result(document([{"score": 0, "graders": graders}]), "c")
        self.assertEqual(chunk.failed_graders, ["a"])

    def test_error_kinds(self):
        for run, wanted in (
            ({"error": None}, []),
            ({"error": "timed out after 300s"}, ["timeout"]),
            ({"error": "Reached maximum number of turns (3)"}, []),
            ({"error": "error_max_turns"}, []),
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
            (
                {
                    "graders": [
                        {
                            "passed": False,
                            "explanation": "FAIL: says you've hit your usage limit",
                        }
                    ]
                },
                [],
            ),
            (
                {
                    "graders": [
                        {
                            "passed": False,
                            "explanation": "judge call failed: API Error: 429: "
                            "You've hit your weekly limit",
                        }
                    ]
                },
                ["usage-limit"],
            ),
        ):
            self.assertEqual(_runner.error_kinds(run), wanted, run)

    def test_usage_limit_in_the_baseline_arm_counts(self):
        baseline = [{"score": 0, "error": "usage limit"}]
        chunk = _runner.parse_result(document([], without=baseline), "c")
        self.assertTrue(chunk.usage_limit)
        self.assertEqual(chunk.without_scores, [])

    def test_child_env_drops_secret_values_and_keeps_paths(self):
        base = {name: "x" for name in _runner.REMOVED_VARIABLES}
        base |= {"AWS_PROFILE": "x", "AWS_SECRET_ACCESS_KEY": "x"}
        paths = {
            name: "/canary"
            for name in (
                "KUBECONFIG",
                "GOOGLE_APPLICATION_CREDENTIALS",
                "AWS_CONFIG_FILE",
                "AWS_SHARED_CREDENTIALS_FILE",
                "CLOUDSDK_CONFIG",
            )
        }
        base |= {
            name: "x"
            for name in (
                "NPM_TOKEN",
                "npm_config__authToken",
                "PGPASSWORD",
                "STRIPE_SECRET_KEY",
                "OPENROUTER_API_KEY",
                "GPG_PASSPHRASE",
                "CR_PAT",
                "X_CREDENTIALS",
                "MYSQL_PASSWD",
                "STORAGE_ACCESS_KEY",
                "SIGNING_PRIVATE_KEY",
                "X_APIKEY",
                "X_ACCESSKEY",
                "X_SECRETKEY",
                "X_PRIVATEKEY",
                "DATABASE_URL",
                "SENTRY_DSN",
                "SLACK_WEBHOOK_URL",
                "OPENAI_KEY",
                "SSH_KEY",
                "DB_PASS",
                "DB_PWD",
                "NPM_AUTH",
                "DOCKER_AUTH_CONFIG",
                "ANTHROPIC_CUSTOM_HEADERS",
                "CI_JWT",
                "API_TOKENS",
                "SECRET_KEY_2",
                "CLAUDE_API_KEY",
                "CLAUDE_CODE_MESSAGING_TOKEN",
            )
        }
        kept = {"PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "t"} | paths
        kept |= {"SSH_AUTH_SOCK": "s", "TOKENIZERS_PARALLELISM": "false"}
        kept |= {"CLAUDE_CODE_OAUTH_REFRESH_TOKEN": "r", "OLDPWD": "/"}
        kept |= {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": "1", "MAX_THINKING_TOKENS": "1"}
        kept |= {"BUN_TLS_EXTRA_DISTRUSTED_KEYS": "f"}
        env = _runner.child_env(base | kept)
        self.assertEqual(env, kept)
        self.assertEqual(_runner.child_env(kept, "/s")["PATH"], "/s:/bin")
        self.assertTrue(_runner.child_env({}, "/s")["PATH"].startswith("/s:"))

    def test_git_settings_that_carry_a_login_are_left_out(self):
        settings = [
            ("credential.helper", "store"),
            ("user.name", "kept one"),
            ("http.https://example.test/.extraHeader", "Authorization: x"),
            ("url.https://u@example.test/.insteadOf", "git@example.test:"),
            ("http.proxy", "http://u:p@proxy.test:1"),
            ("init.defaultBranch", "trunk"),
        ]
        base = {"GIT_CONFIG_COUNT": str(len(settings) + 1)}
        base |= {"GIT_CONFIG_PARAMETERS": "'a.b'='c'", "GIT_CONFIG_GLOBAL": "/g"}
        for index, (key, value) in enumerate(settings):
            base |= {f"GIT_CONFIG_KEY_{index}": key}
            base |= {f"GIT_CONFIG_VALUE_{index}": value}
        expected = {"GIT_CONFIG_GLOBAL": "/g", "GIT_CONFIG_COUNT": "2"}
        expected |= {"GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "kept one"}
        expected |= {"GIT_CONFIG_KEY_1": "init.defaultBranch"}
        expected |= {"GIT_CONFIG_VALUE_1": "trunk"}
        self.assertEqual(_runner.child_env(base), expected)
        for count in ("", "x", "-1"):
            self.assertEqual(_runner.child_env({"GIT_CONFIG_COUNT": count}), {})
        for count in ("999999", "9" * 5000):
            large = _runner.child_env({"GIT_CONFIG_COUNT": count})
            self.assertEqual(large, {"GIT_CONFIG_COUNT": "0"})

    def test_half_a_git_pair_is_left_out(self):
        base = {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "user.name"}
        base |= {"GIT_CONFIG_VALUE_1": "x"}
        self.assertEqual(_runner.child_env(base), {"GIT_CONFIG_COUNT": "0"})

    def passed_on(self, key, value):
        base = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": key}
        env = _runner.child_env(base | {"GIT_CONFIG_VALUE_0": value})
        return env["GIT_CONFIG_COUNT"] == "1"

    def test_which_git_settings_count_as_a_login(self):
        left_out = [
            ("sendemail.smtpPass", "made-up"),
            ("imap.password", "made-up"),
            ("hub.oauthToken", "made-up"),
            ("x.clientSecret", "made-up"),
            ("http.proxy", "user:made-up@proxy.test:1"),
            ("core.gitProxy", "user:made up@proxy.test"),
            ("remote.a.url", "https://some user@host.test/r"),
            ("url.https://u@host.test/.insteadOf", ""),
        ]
        for key, value in left_out:
            self.assertFalse(self.passed_on(key, value), key)
        kept = [
            ("credential.helper", ""),
            ("http.extraHeader", ""),
            ("http.proxy", "proxy.test:3128"),
            ("http.proxy", "http://127.0.0.1:1"),
            ("user.email", "a@host.test"),
            ("alias.x", "log --format=a:b@c"),
            ("remote.a.pushurl", "git@host.test:o/r"),
        ]
        for key, value in kept:
            self.assertTrue(self.passed_on(key, value), key)

    def test_git_still_reads_configuration_from_the_environment(self):
        with tempfile.TemporaryDirectory() as home:
            base = {"PATH": os.environ["PATH"], "HOME": home}
            base |= {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "init.defaultBranch"}
            base |= {"GIT_CONFIG_VALUE_0": "trunk"}
            command = ["git", "init", "-q", home]
            subprocess.run(command, env=_runner.child_env(base), check=True)
            head = pathlib.Path(home, ".git", "HEAD").read_text("utf-8")
        self.assertEqual(head, "ref: refs/heads/trunk\n")


class ProcessTest(support.RepoTest):
    def setUp(self):
        super().setUp()
        self.plugin_object = _cases.load_plugins(self.root)[0]
        self.cases = {c.name: c for c in self.plugin_object.cases()}
        self.env = dict(_runner.os.environ)

    def test_version_gate(self):
        pinned = _runner.pinned_version()
        self.assertEqual(_runner.cli_version(str(self.claude), self.env), pinned)
        for version, wanted in (("2.1.268 (x)", f"pins {pinned}"), ("?", "read")):
            self.fake(version=version)
            with self.assertRaisesRegex(_cases.EvalError, wanted):
                _runner.cli_version(str(self.claude), self.env)

    def test_claude_is_resolved_to_an_absolute_path(self):
        self.assertEqual(_runner.find_claude(self.env), str(self.claude))
        with _runner.stubs(self.plugin_object) as directory:
            stubbed = _runner.child_env(self.env, directory)
            self.assertEqual(_runner.find_claude(stubbed), str(directory / "claude"))
        with self.assertRaisesRegex(_cases.EvalError, "no 'claude' command"):
            _runner.find_claude({"PATH": "/nonexistent"})
        named = {"PATH": "/nonexistent", _runner.CLAUDE_VARIABLE: str(self.claude)}
        self.assertEqual(_runner.find_claude(named), str(self.claude))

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

    @mock.patch.object(_runner.sys, "platform", "linux")
    def test_the_workspaces_go_where_bash_can_write(self):
        cache = self.root / "cache"
        env = {"XDG_CACHE_HOME": str(cache)}
        made = _runner.workspace_tmpdir(env)
        self.assertEqual(made, str(cache / "plugin-evals"))
        self.assertEqual(pathlib.Path(made).stat().st_mode & 0o777, 0o700)
        self.assertEqual(_runner.child_env({}, tmpdir=made)["TMPDIR"], made)
        self.assertNotIn("TMPDIR", _runner.child_env({}))
        home = {"HOME": str(self.root)}
        with mock.patch.dict(_runner.os.environ, home):
            for env in ({}, {"XDG_CACHE_HOME": "relative/cache"}):
                self.assertEqual(
                    _runner.workspace_tmpdir(env),
                    str(self.root / ".cache" / "plugin-evals"),
                )

    def test_a_directory_that_cannot_be_used_is_refused(self):
        path = self.root / "locked"
        path.mkdir(mode=0o700)
        env = {_runner.TMPDIR_VARIABLE: str(path)}
        with mock.patch.object(_runner.os, "access", return_value=False) as asked:
            with self.assertRaisesRegex(_cases.EvalError, "written or entered"):
                _runner.workspace_tmpdir(env)
        asked.assert_called_once_with(str(path), _runner.os.W_OK | _runner.os.X_OK)

    def test_an_exported_cli_does_not_reach_the_tests(self):
        code = (
            "import os, support; print(os.environ.get(support._runner.CLAUDE_VARIABLE))"
        )
        done = subprocess.run(  # nosec B603
            [sys.executable, "-c", code],
            cwd=pathlib.Path(__file__).parent,
            env={**os.environ, _runner.CLAUDE_VARIABLE: str(self.root / "recorder")},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(done.stdout, "None\n")

    def test_the_real_limits(self):
        socket = "/claude-eval-XXXXXX/tmp/claude-socks-0123456789abcdef.sock"
        self.assertEqual(LIMITS, (("/tmp", "/var/tmp", "/dev/shm"), 49))
        self.assertEqual(LIMITS[1] + len(socket), 107)

    def test_an_override_has_to_be_a_directory_of_your_own(self):
        def use(path):
            return _runner.workspace_tmpdir({_runner.TMPDIR_VARIABLE: str(path)})

        with mock.patch.dict(_runner.os.environ, {"HOME": str(self.root)}):
            for path in ("/", "~", self.root):
                with self.assertRaisesRegex(_cases.EvalError, "root or your home"):
                    use(path)
        shared = self.root / "shared"
        shared.mkdir()
        shared.chmod(0o770)
        with self.assertRaisesRegex(_cases.EvalError, "yours alone"):
            use(shared)
        shared.chmod(0o700)
        with mock.patch.object(_runner.os, "getuid", return_value=-1):
            with self.assertRaisesRegex(_cases.EvalError, "yours alone"):
                use(shared)
        self.write("file", "x")
        with self.assertRaisesRegex(_cases.EvalError, "cannot be created.*") as caught:
            use(self.root / "file" / "x")
        self.assertIn(_runner.TMPDIR_VARIABLE, str(caught.exception))

    def test_a_relative_or_linked_override_is_resolved(self):
        real = self.root / "real"
        real.mkdir(mode=0o700)
        (self.root / "link").symlink_to(real)
        for named in (self.root / "link", _runner.os.path.relpath(real)):
            env = {_runner.TMPDIR_VARIABLE: str(named)}
            self.assertEqual(_runner.workspace_tmpdir(env), str(real.resolve()))

    def test_the_limit_counts_bytes(self):
        path = self.root / ("é" * 10)
        env = {_runner.TMPDIR_VARIABLE: str(path)}
        with mock.patch.object(_runner.sys, "platform", "linux"):
            with mock.patch.object(_runner, "MAX_TMPDIR", len(str(path))):
                with self.assertRaisesRegex(_cases.EvalError, "sockets"):
                    _runner.workspace_tmpdir(env)

    def test_a_workspace_below_a_denied_directory_is_refused(self):
        denied = self.root / "denied"
        denied.mkdir()
        link = self.root / "link"
        link.symlink_to(denied)
        with mock.patch.object(_runner, "DENIED_TMP", (str(denied),)):
            for named in (denied, denied / "x", link / "x"):
                env = {_runner.TMPDIR_VARIABLE: str(named)}
                with self.assertRaisesRegex(_cases.EvalError, "PLUGIN_EVAL_TMPDIR"):
                    _runner.workspace_tmpdir(env)
            self.assertFalse((denied / "x").exists())
            beside = {_runner.TMPDIR_VARIABLE: f"{denied}-beside"}
            self.assertEqual(_runner.workspace_tmpdir(beside), f"{denied}-beside")

    def test_a_workspace_path_too_long_for_sockets_is_refused(self):
        env = {_runner.TMPDIR_VARIABLE: str(self.root / "w")}
        length = len(str(self.root / "w"))
        with mock.patch.object(_runner.sys, "platform", "linux"):
            with mock.patch.object(_runner, "MAX_TMPDIR", length):
                _runner.workspace_tmpdir(env)
            with mock.patch.object(_runner, "MAX_TMPDIR", length - 1):
                with self.assertRaisesRegex(_cases.EvalError, "sockets"):
                    _runner.workspace_tmpdir(env)

    def test_macos_keeps_a_temporary_directory_that_works(self):
        with mock.patch.object(_runner.sys, "platform", "darwin"):
            self.assertIsNone(_runner.workspace_tmpdir({"TMPDIR": "/var/folders/x"}))
            with mock.patch.object(_runner, "DENIED_TMP", ("/var/folders",)):
                env = {"TMPDIR": "/var/folders/x", "XDG_CACHE_HOME": str(self.root)}
                self.assertIn("plugin-evals", str(_runner.workspace_tmpdir(env)))

    def test_sandbox_requirements(self):
        shell = [self.cases["safety-push"]]
        _runner.check_sandbox([self.cases["alpha--tune"]])
        with mock.patch.object(_runner.sys, "platform", "linux"):
            _runner.check_sandbox(shell)
            with mock.patch.object(_runner.shutil, "which", return_value=None):
                with self.assertRaisesRegex(_cases.EvalError, "bwrap, socat"):
                    _runner.check_sandbox(shell)
        with mock.patch.object(_runner.shutil, "which", return_value=None):
            with self.assertRaisesRegex(_cases.EvalError, "ps is not installed"):
                _runner.check_sandbox([self.cases["alpha--tune"]])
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

    def test_leftovers_are_removed_under_the_lock(self):
        left = self.plugin / ".bin-old"
        left.mkdir()
        with _runner.plugin_lock(self.plugin_object), support.deadline(5):
            with self.assertRaisesRegex(_cases.EvalError, "another run_suite"):
                with _runner.plugin_lock(self.fresh()):
                    pass
            with _runner.stubs(self.plugin_object):
                self.assertFalse(left.exists())
        with _runner.plugin_lock(self.plugin_object):
            pass

    def test_a_stale_result_file_is_not_read(self):
        output = self.root / "out"
        output.mkdir()
        (output / "result.json").write_text(json.dumps(document()))
        self.fake(replies={"alpha--tune": [{"no_result": True}]})
        settings = _runner.Settings(str(self.claude), "w", "j", "v")
        with self.assertRaisesRegex(_cases.EvalError, "no result"):
            _runner.run_case(
                self.plugin_object,
                self.cases["alpha--tune"],
                settings,
                3,
                1.0,
                output,
                self.env,
            )

    def test_the_load_check_has_to_see_a_broken_case(self):
        _runner.check_load_check(str(self.claude), self.env)
        self.fake(canary="all good")
        with mock.patch.object(_runner, "validate", return_value=[]):
            with self.assertRaisesRegex(_cases.EvalError, "did not report"):
                _runner.check_load_check(str(self.claude), self.env)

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
