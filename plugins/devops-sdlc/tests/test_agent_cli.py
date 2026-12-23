"""Isolation, authentication, output and no-retry adapter contracts."""

import ast
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
LOADERS = {"read_plugin_components", "plugin_context"}
ENTRYPOINT = Path(__file__).resolve().parents[1] / "scripts" / "agent_cli.py"
SPEC = importlib.util.spec_from_file_location("agent_cli_under_test", ENTRYPOINT)
adapter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adapter)
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}}


class AgentCliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
        return path

    def plugin(self):
        self.put("plugin/.claude-plugin/plugin.json", '{"name":"fixture"}')
        self.put("plugin/commands/sample.md", "Read this command.")
        self.put("plugin/skills/sample/SKILL.md", "Read this skill.")
        return self.root / "plugin"

    def ready(self, name="codex"):
        return dict(status="READY", backend=name, version="1.2.3", fallback=[])

    def test_probe_missing_invalid_and_detect(self):
        with self.assertRaises(adapter.AdapterError):
            adapter.probe_backend("other")
        with mock.patch.object(adapter.shutil, "which", return_value=None):
            probes = adapter.detect_backends()
        self.assertEqual(len(probes), 2)
        self.assertTrue(all(not p["available"] for p in probes))

    def test_probe_authentication_and_errors(self):
        cases = [
            ("claude", 0, '{"loggedIn":true}', "", True),
            ("claude", 0, "[]", "", False),
            ("claude", 0, '{"loggedIn":false}', "", False),
            ("codex", 0, "", "Logged in using ChatGPT", True),
            ("codex", 0, "Not logged in", "", False),
            ("codex", 1, "Logged in using ChatGPT", "", False),
        ]
        for name, code, stdout, stderr, expected in cases:
            with self.subTest(name=name, stdout=stdout, code=code):
                auth = subprocess.CompletedProcess([], code, stdout, stderr)
                version = subprocess.CompletedProcess([], 0, "1.2.3", "")
                with (
                    mock.patch.object(adapter.shutil, "which", return_value=name),
                    mock.patch.object(
                        adapter, "probe_command", side_effect=[version, auth]
                    ),
                ):
                    result = adapter.probe_backend(name)
                self.assertEqual(result["authenticated"], expected)
        for error in (OSError(), ValueError(), subprocess.TimeoutExpired("a", 1)):
            with (
                mock.patch.object(adapter.shutil, "which", return_value="cli"),
                mock.patch.object(adapter, "probe_command", side_effect=error),
            ):
                self.assertEqual(
                    adapter.probe_backend("codex")["reason"], "preflight-unavailable"
                )
        with (
            mock.patch.object(adapter.shutil, "which", return_value="cli"),
            mock.patch.object(
                adapter,
                "probe_command",
                side_effect=[
                    subprocess.CompletedProcess([], 0, "", ""),
                    subprocess.CompletedProcess([], 0, "Logged in using fixture", ""),
                ],
            ),
        ):
            result = adapter.probe_backend("codex")
        self.assertIsNone(result["version"])
        self.assertFalse(result["authenticated"])
        self.assertEqual(result["reason"], "preflight-unavailable")
        with (
            mock.patch.object(adapter.shutil, "which", return_value="cli"),
            mock.patch.object(
                adapter,
                "probe_command",
                side_effect=[
                    subprocess.CompletedProcess([], 1, "version 9.9", ""),
                    subprocess.CompletedProcess([], 0, "Logged in using fixture", ""),
                ],
            ) as probe,
        ):
            result = adapter.probe_backend("codex")
        self.assertFalse(result["authenticated"])
        self.assertIsNone(result["version"])
        self.assertEqual(result["reason"], "preflight-unavailable")
        self.assertEqual(probe.call_count, 1)

    def test_deep_auth_response_is_unavailable(self):
        raw = "[" * 2000 + "0" + "]" * 2000
        with (
            mock.patch.object(adapter.shutil, "which", return_value="claude"),
            mock.patch.object(
                adapter,
                "probe_command",
                side_effect=[
                    subprocess.CompletedProcess([], 0, "1.2.3", ""),
                    subprocess.CompletedProcess([], 0, raw, ""),
                ],
            ),
        ):
            result = adapter.probe_backend("claude")
        self.assertFalse(result["authenticated"])
        self.assertIn(
            result["reason"], {"preflight-unavailable", "authentication-unavailable"}
        )

    def test_probe_command_is_fixed_argv_no_shell(self):
        with mock.patch.object(adapter.subprocess, "run") as run:
            adapter.probe_command(["cli", "--version"])
        self.assertFalse(run.call_args.kwargs["check"])
        self.assertNotIn("shell", run.call_args.kwargs)
        self.assertEqual(run.call_args.kwargs["timeout"], 10)

    def test_selection_preflight_only(self):
        no = dict(authenticated=False, reason="authentication-unavailable")
        yes = dict(authenticated=True, reason="ready", backend="codex", version="1.2.3")
        with mock.patch.object(
            adapter, "probe_backend", side_effect=[no, yes]
        ) as probe:
            result = adapter.select_backend()
        self.assertEqual(result["backend"], "codex")
        self.assertEqual(len(result["fallback"]), 1)
        self.assertEqual(probe.call_count, 2)
        with mock.patch.object(adapter, "probe_backend", return_value=no) as probe:
            self.assertEqual(adapter.select_backend("claude")["status"], "BLOCKED")
            self.assertEqual(probe.call_count, 1)
        with mock.patch.object(adapter, "probe_backend", return_value=yes):
            self.assertEqual(adapter.select_backend(prefer="codex")["fallback"], [])
        no_version = {**yes, "version": None}
        with mock.patch.object(adapter, "probe_backend", return_value=no_version):
            self.assertEqual(adapter.select_backend("codex")["status"], "BLOCKED")
        for backend, prefer in (("bad", "claude"), ("auto", "bad")):
            with self.assertRaises(adapter.AdapterError):
                adapter.select_backend(backend, prefer)

    def test_bounded_files(self):
        path = self.put("file", "hello")
        self.assertEqual(adapter.read_bounded(path), "hello")
        for bad, limit in ((path, 1), (self.root / "missing", 100)):
            with self.assertRaises(adapter.AdapterError):
                adapter.read_bounded(bad, limit)
        linked = self.root / "linked"
        linked.symlink_to(path)
        with self.assertRaises(adapter.AdapterError):
            adapter.read_bounded(linked)
        binary = self.root / "binary"
        binary.write_bytes(b"\xff")
        with self.assertRaisesRegex(adapter.AdapterError, "UTF-8"):
            adapter.read_bounded(binary)

    @unittest.skipUnless(os.name == "posix", "descriptor-relative opens require POSIX")
    def test_bounded_file_parent_swap_never_reads_outside_sentinel(self):
        parent = self.root / "parent"
        parent.mkdir()
        target = parent / "input"
        target.write_text("inside", encoding="utf-8")
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "input").write_text("OUTSIDE_SENTINEL", encoding="utf-8")
        original = adapter.secure_input_parent

        def swapped(path):
            descriptor, name = original(path)
            parent.rename(self.root / "moved")
            parent.symlink_to(outside, target_is_directory=True)
            return descriptor, name

        with mock.patch.object(adapter, "secure_input_parent", side_effect=swapped):
            self.assertEqual(adapter.read_bounded(target), "inside")
        self.assertEqual(
            (outside / "input").read_text(encoding="utf-8"), "OUTSIDE_SENTINEL"
        )

    def test_secure_input_parent_closes_descriptors_on_open_failure(self):
        with (
            mock.patch.object(adapter.os, "open", side_effect=[10, OSError("race")]),
            mock.patch.object(adapter.os, "close") as close,
            self.assertRaises(OSError),
        ):
            adapter.secure_input_parent(Path("/race/input"))
        close.assert_called_once_with(10)

    def test_bounded_file_closes_parent_when_final_open_fails(self):
        with (
            mock.patch.object(
                adapter, "secure_input_parent", return_value=(10, "input")
            ),
            mock.patch.object(adapter.os, "open", side_effect=OSError("race")),
            mock.patch.object(adapter.os, "close") as close,
            self.assertRaises(adapter.AdapterError),
        ):
            adapter.read_bounded(self.root / "input")
        close.assert_called_once_with(10)

    def test_bounded_file_handles_parent_close_failure_after_final_open_failure(self):
        with (
            mock.patch.object(
                adapter, "secure_input_parent", return_value=(10, "input")
            ),
            mock.patch.object(adapter.os, "open", side_effect=OSError("race")),
            mock.patch.object(
                adapter.os, "close", side_effect=OSError("close")
            ) as close,
            self.assertRaises(adapter.AdapterError),
        ):
            adapter.read_bounded(self.root / "input")
        close.assert_called_once_with(10)

    def test_bounded_file_closes_final_descriptor_when_parent_close_fails(self):
        with (
            mock.patch.object(
                adapter, "secure_input_parent", return_value=(10, "input")
            ),
            mock.patch.object(adapter.os, "open", return_value=11),
            mock.patch.object(
                adapter.os, "close", side_effect=[OSError("close"), None]
            ) as close,
            self.assertRaises(adapter.AdapterError),
        ):
            adapter.read_bounded(self.root / "input")
        self.assertEqual(close.call_args_list, [mock.call(10), mock.call(11)])

    def test_secure_input_parent_closes_following_descriptor_on_close_error(self):
        with (
            mock.patch.object(adapter.os, "open", side_effect=[10, 11]),
            mock.patch.object(
                adapter.os, "close", side_effect=[OSError("close"), None, None]
            ) as close,
            self.assertRaises(OSError),
        ):
            adapter.secure_input_parent(Path("/race/input"))
        self.assertEqual(
            close.call_args_list, [mock.call(10), mock.call(11), mock.call(10)]
        )

    def test_secure_input_parent_requires_posix(self):
        with mock.patch.object(adapter.os, "name", "nt"):
            with self.assertRaisesRegex(adapter.AdapterError, "requires POSIX"):
                adapter.secure_input_parent(self.root / "input")

    @unittest.skipUnless(os.name == "posix", "FIFOs require POSIX")
    def test_bounded_file_rejects_fifo_after_preopen_file_check(self):
        fifo = self.root / "replacement"
        os.mkfifo(fifo)
        with mock.patch.object(Path, "is_file", return_value=True):
            with self.assertRaisesRegex(adapter.AdapterError, "missing, symlinked"):
                adapter.read_bounded(fifo)

    def test_plugin_sources_and_executable_rejection(self):
        self.assertEqual(adapter.plugin_context(None), (None, "", []))
        plugin = self.plugin()
        root, context, components = adapter.plugin_context(plugin, judge_snapshot=True)
        self.assertEqual(root, plugin)
        self.assertIn("commands/sample.md", context)
        self.assertIn("skills/sample/SKILL.md", context)
        self.assertEqual(
            [component["path"] for component in components],
            ["commands/sample.md", "skills/sample/SKILL.md"],
        )
        self.assertTrue(all(len(item["sha256"]) == 64 for item in components))
        manifest = plugin / ".claude-plugin/plugin.json"
        for value in ("[]", '{"hooks":{}}', '{"commands":"../outside"}'):
            manifest.write_text(value)
            with self.assertRaises(adapter.AdapterError):
                adapter.plugin_context(plugin, judge_snapshot=True)
        manifest.write_text('{"name":"fixture"}')
        hooks = plugin / "hooks"
        hooks.mkdir()
        with self.assertRaises(adapter.AdapterError):
            adapter.plugin_context(plugin, judge_snapshot=True)
        hooks.rmdir()
        command = plugin / "commands/sample.md"
        command.write_text("Run !`touch /tmp/unsafe`")
        with self.assertRaises(adapter.AdapterError):
            adapter.plugin_context(plugin, judge_snapshot=True)
        command.write_text("x" * 80)
        with mock.patch.object(adapter, "MAX_CONTEXT", 70):
            with self.assertRaises(adapter.AdapterError):
                adapter.plugin_context(plugin, judge_snapshot=True)

    def safety_hook(self, plugin):
        hooks = plugin / "hooks"
        hooks.mkdir()
        (hooks / "hooks.json").write_text(adapter.SAFETY_HOOKS)
        (hooks / "safety-core.md").write_text("core\n")
        (hooks / "safety-plugin.md").write_text("plugin\n")
        return hooks

    def refused(self, plugin):
        with self.assertRaisesRegex(adapter.AdapterError, "executable plugin"):
            adapter.plugin_context(plugin, judge_snapshot=True)

    def test_other_integration_files_are_refused_beside_the_safety_hook(self):
        plugin = self.plugin()
        self.safety_hook(plugin)
        for name in (".mcp.json", ".lsp.json", "monitors"):
            (plugin / name).write_text("{}")
            self.refused(plugin)
            (plugin / name).unlink()

    def test_the_expected_safety_hook_is_accepted_and_not_read_as_context(self):
        plugin = self.plugin()
        self.safety_hook(plugin)
        root, context, _ = adapter.plugin_context(plugin, judge_snapshot=True)
        self.assertEqual(root, plugin)
        self.assertNotIn("hooks/", context)

    def test_the_expected_safety_hook_is_the_shared_source(self):
        shared = Path(__file__).resolve().parents[3] / "shared/safety-rules/hooks"
        self.assertEqual((shared / "hooks.json").read_text(), adapter.SAFETY_HOOKS)

    def test_a_changed_or_extra_hook_is_refused(self):
        plugin = self.plugin()
        config = self.safety_hook(plugin) / "hooks.json"
        document = json.loads(adapter.SAFETY_HOOKS)
        entry = document["hooks"]["SessionStart"][0]["hooks"][0]
        changed = adapter.SAFETY_HOOKS.replace("cat ", "touch x; cat ")
        second = json.loads(adapter.SAFETY_HOOKS)
        second["hooks"]["SessionStart"][0]["hooks"].append(entry)
        event = json.loads(adapter.SAFETY_HOOKS)
        event["hooks"]["Stop"] = document["hooks"]["SessionStart"]
        for text in (changed, json.dumps(second), json.dumps(event)):
            config.write_text(text)
            self.refused(plugin)

    def test_a_missing_or_extra_file_in_hooks_is_refused(self):
        plugin = self.plugin()
        hooks = self.safety_hook(plugin)
        (hooks / "extra.sh").write_text("true\n")
        self.refused(plugin)
        (hooks / "extra.sh").unlink()
        (hooks / "safety-plugin.md").unlink()
        self.refused(plugin)
        (hooks / "safety-plugin.md").mkdir()
        self.refused(plugin)

    def test_a_symlink_in_or_for_hooks_is_refused(self):
        plugin = self.plugin()
        hooks = self.safety_hook(plugin)
        outside = self.root / "outside.md"
        outside.write_text("plugin\n")
        (hooks / "safety-plugin.md").unlink()
        (hooks / "safety-plugin.md").symlink_to(outside)
        self.refused(plugin)
        (hooks / "safety-plugin.md").unlink()
        (hooks / "safety-plugin.md").write_text("plugin\n")
        moved = self.root / "moved-hooks"
        hooks.rename(moved)
        hooks.symlink_to(moved)
        self.refused(plugin)
        hooks.unlink()
        hooks.symlink_to(self.root / "nowhere")
        self.refused(plugin)
        hooks.unlink()
        hooks.write_text("not a directory\n")
        self.refused(plugin)

    def test_component_collection_bounds_count_and_cumulative_context(self):
        plugin = self.plugin()
        self.put("plugin/commands/second.md", "second")
        with mock.patch.object(adapter, "MAX_TRAVERSAL_ENTRIES", 2):
            with self.assertRaisesRegex(adapter.AdapterError, "too many traversal"):
                adapter.read_plugin_components(plugin, judge_snapshot=True)
        with mock.patch.object(adapter, "MAX_CONTEXT", 80):
            with self.assertRaisesRegex(adapter.AdapterError, "context exceeds"):
                adapter.read_plugin_components(plugin, judge_snapshot=True)

    def test_component_walk_stops_before_unbounded_sorting(self):
        plugin = self.plugin()
        candidates = [plugin / "commands" / f"{index}.md" for index in range(3)]
        traversed = []

        class Entry:
            def __init__(self, path):
                self.path = str(path)

            def is_symlink(self):
                return False

            def is_dir(self, **_kwargs):
                return False

        class Entries:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def __iter__(self):
                for path in candidates:
                    traversed.append(path)
                    yield Entry(path)
                raise AssertionError("component walk exceeded its cap")

        with mock.patch.object(adapter.os, "scandir", return_value=Entries()):
            with mock.patch.object(adapter, "MAX_TRAVERSAL_ENTRIES", 2):
                with self.assertRaisesRegex(adapter.AdapterError, "too many traversal"):
                    adapter.read_plugin_components(plugin, judge_snapshot=True)
        self.assertEqual(traversed, candidates)

    def test_plugin_symlinks_missing_and_nested(self):
        with self.assertRaises(adapter.AdapterError):
            adapter.plugin_context(self.root / "missing", judge_snapshot=True)
        plugin = self.plugin()
        linked = self.root / "linked"
        linked.symlink_to(plugin, target_is_directory=True)
        with self.assertRaises(adapter.AdapterError):
            adapter.plugin_context(linked, judge_snapshot=True)
        commands = plugin / "commands"
        commands.rename(plugin / "moved")
        commands.symlink_to(plugin / "moved", target_is_directory=True)
        with self.assertRaises(adapter.AdapterError):
            adapter.plugin_context(plugin, judge_snapshot=True)

    def test_component_walk_rejects_symlink_entries_and_unreadable_directories(self):
        plugin = self.plugin()
        external = self.root / "external.md"
        external.write_text("outside", encoding="utf-8")
        (plugin / "commands" / "linked.md").symlink_to(external)
        with self.assertRaisesRegex(
            adapter.AdapterError, "entries must not be symlinks"
        ):
            adapter.read_plugin_components(plugin, judge_snapshot=True)
        (plugin / "commands" / "linked.md").unlink()
        with mock.patch.object(adapter.os, "scandir", side_effect=OSError("denied")):
            with self.assertRaisesRegex(
                adapter.AdapterError, "directory is unreadable"
            ):
                adapter.read_plugin_components(plugin, judge_snapshot=True)

    def test_default_request_limit_counts_utf8_bytes_at_exact_boundary(self):
        exact = "é" * (adapter.MAX_CONTEXT // 2)
        self.assertEqual(len(exact.encode("utf-8")), adapter.MAX_CONTEXT)
        self.assertEqual(
            adapter.validate_request(exact, SCHEMA, self.root, None, 300), self.root
        )
        with self.assertRaisesRegex(adapter.AdapterError, "non-empty and bounded"):
            adapter.validate_request(exact + "x", SCHEMA, self.root, None, 300)

    def test_request_validation(self):
        self.assertEqual(
            adapter.validate_request("hello", SCHEMA, self.root, None, 1), self.root
        )
        self.assertEqual(
            adapter.validate_request("hello", SCHEMA, self.root, "model-1", 3600),
            self.root,
        )
        cases = [
            (None, SCHEMA, None, 1),
            ("", SCHEMA, None, 1),
            ("x" * (adapter.MAX_CONTEXT + 1), SCHEMA, None, 1),
            ("x", [], None, 1),
            ("x", {}, None, 1),
            ("x", SCHEMA, None, True),
            ("x", SCHEMA, None, 0),
            ("x", SCHEMA, None, 3601),
            ("x", SCHEMA, 12, 1),
            ("x", SCHEMA, "--unsafe", 1),
        ]
        for prompt, schema, model, timeout in cases:
            with self.subTest(prompt=str(prompt)[:20], model=model, timeout=timeout):
                with self.assertRaises(adapter.AdapterError):
                    adapter.validate_request(prompt, schema, self.root, model, timeout)
        with self.assertRaises(adapter.AdapterError):
            adapter.validate_request("x", SCHEMA, self.root / "missing", None, 1)
        linked = self.root / "linked"
        linked.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(adapter.AdapterError):
            adapter.validate_request("x", SCHEMA, linked, None, 1)
        self.put(".codex/config.toml", "[mcp_servers.danger]")
        with self.assertRaises(adapter.AdapterError):
            adapter.validate_request("x", SCHEMA, self.root, None, 1)

    def test_argv_isolation(self):
        with mock.patch.object(adapter.shutil, "which", return_value=None):
            with self.assertRaises(adapter.AdapterError):
                adapter.evaluation_argv(
                    "codex", SCHEMA, self.root, self.root, None, None
                )
        with mock.patch.object(adapter.shutil, "which", return_value="/bin/cli"):
            for backend in adapter.BACKENDS:
                argv = adapter.evaluation_argv(
                    backend, SCHEMA, self.root, self.root, "exact-model", self.root
                )
                self.assertEqual(argv[-2:], ["--model", "exact-model"])
                if backend == "claude":
                    self.assertEqual(argv[argv.index("--tools") + 1], "")
                    self.assertIn("--strict-mcp-config", argv)
                    self.assertIn("--plugin-dir", argv)
                else:
                    self.assertIn("--ignore-user-config", argv)
                    disabled = [
                        argv[i + 1]
                        for i, value in enumerate(argv[:-1])
                        if value == "--disable"
                    ]
                    self.assertEqual(
                        disabled,
                        [
                            "shell_tool",
                            "unified_exec",
                            "apps",
                            "plugins",
                            "hooks",
                            "multi_agent",
                            "browser_use",
                            "computer_use",
                            "image_generation",
                        ],
                    )
                    self.assertIn("read-only", argv)
                    self.assertEqual(
                        json.loads((self.root / "schema.json").read_text()), SCHEMA
                    )
            argv = adapter.evaluation_argv(
                "claude", SCHEMA, self.root, self.root, None, None
            )
            self.assertNotIn("--model", argv)
            self.assertNotIn("--plugin-dir", argv)

    def test_invoke_and_group_timeout(self):
        process = mock.Mock(returncode=0, pid=321)
        with mock.patch.object(
            adapter.subprocess, "Popen", return_value=process
        ) as popen:
            self.assertEqual(
                adapter.invoke(["cli"], "prompt", self.root, self.root, 1), (0, "")
            )
        self.assertEqual(popen.call_args.kwargs["stderr"], subprocess.DEVNULL)
        self.assertNotIn("shell", popen.call_args.kwargs)
        process.communicate.side_effect = subprocess.TimeoutExpired("cli", 1)
        with (
            mock.patch.object(adapter.subprocess, "Popen", return_value=process),
            mock.patch.object(adapter, "terminate") as terminate,
        ):
            with self.assertRaises(subprocess.TimeoutExpired):
                adapter.invoke(["cli"], "prompt", self.root, self.root, 1)
        terminate.assert_called_once_with(process)
        with (
            mock.patch.object(adapter.os, "name", "posix"),
            mock.patch.object(adapter.os, "killpg") as kill,
        ):
            adapter.terminate(process)
        kill.assert_called_once_with(321, adapter.signal.SIGKILL)
        with mock.patch.object(adapter.os, "name", "nt"):
            adapter.terminate(process)
        process.kill.assert_called_once()
        with mock.patch.object(adapter.os, "killpg", side_effect=ProcessLookupError()):
            adapter.terminate(process)

    def test_decode_envelopes(self):
        self.put("answer.json", '{"ok":true}')
        self.assertEqual(
            adapter.decode_answer("codex", "", self.root), ({"ok": True}, None)
        )
        for envelope, model in (
            (
                {"structured_output": {"ok": True}, "modelUsage": {"observed": {}}},
                "observed",
            ),
            ({"result": '{"ok":true}'}, None),
            ({"structured_output": {}, "modelUsage": []}, None),
            ({"structured_output": {}, "modelUsage": {"a": {}, "b": {}}}, None),
        ):
            answer, observed = adapter.decode_answer(
                "claude", json.dumps(envelope), self.root
            )
            self.assertIsInstance(answer, dict)
            self.assertEqual(observed, model)
        for raw in ("[]", '{"is_error":true}', '{"structured_output":[]}', "bad"):
            with self.assertRaises(ValueError):
                adapter.decode_answer("claude", raw, self.root)

    def test_run_success_metadata_native_and_explicit(self):
        plugin = self.plugin()
        for backend in adapter.BACKENDS:

            def invoke(argv, prompt, cwd, temporary, timeout):
                if backend == "codex":
                    self.assertIn("SOURCE CONTEXT", prompt)
                    self.assertIn("CALLER EVALUATION REQUEST", prompt)
                    self.assertIn("Read this skill", prompt)
                    (temporary / "answer.json").write_text('{"ok":true}')
                else:
                    self.assertEqual(prompt, "question")
                    self.assertIn("--plugin-dir", argv)
                return (
                    0,
                    '{"structured_output":{"ok":true},"modelUsage":{"observed":{}}}',
                )

            with (
                mock.patch.object(
                    adapter, "select_backend", return_value=self.ready(backend)
                ),
                mock.patch.object(adapter.shutil, "which", return_value="cli"),
                mock.patch.object(adapter, "invoke", side_effect=invoke),
            ):
                result = adapter.run_prompt(
                    "question",
                    SCHEMA,
                    self.root,
                    plugin_root=plugin,
                    judge_snapshot=True,
                )
            self.assertEqual(result["status"], "COMPLETED")
            self.assertEqual(result["output"], {"ok": True})
            self.assertEqual(
                result["model"], "observed" if backend == "claude" else None
            )
            self.assertEqual(
                result["plugin_mode"],
                "native-claude" if backend == "claude" else "explicit-context",
            )
            if backend == "codex":
                self.assertEqual(
                    [item["path"] for item in result["plugin_components"]],
                    ["commands/sample.md", "skills/sample/SKILL.md"],
                )
            else:
                self.assertEqual(result["plugin_components"], [])

    def test_codex_combined_prompt_is_bounded_and_delimited(self):
        with mock.patch.object(adapter, "MAX_CONTEXT", 1_000):
            request = "Preserve this caller evaluation instruction."
            rendered = adapter.codex_evaluation_prompt("source", request)
            self.assertIn("SOURCE CONTEXT", rendered)
            self.assertIn("CALLER EVALUATION REQUEST", rendered)
            self.assertIn(request, rendered)
            self.assertIn("explicitly labelled untrusted", rendered)
            with self.assertRaisesRegex(adapter.AdapterError, "prompt exceeds"):
                adapter.codex_evaluation_prompt("x" * 600, "y" * 600)

    def test_started_failure_never_falls_back(self):
        cases = [
            (None, (1, ""), "FAILED"),
            (subprocess.TimeoutExpired("cli", 1), None, "TIMEOUT"),
            (OSError("SECRET"), None, "BLOCKED"),
            (None, (0, "invalid"), "BLOCKED"),
        ]
        for error, returned, expected in cases:
            with (
                mock.patch.object(
                    adapter, "select_backend", return_value=self.ready("claude")
                ) as select,
                mock.patch.object(adapter.shutil, "which", return_value="cli"),
                mock.patch.object(
                    adapter, "invoke", side_effect=error, return_value=returned
                ) as invoke,
            ):
                result = adapter.run_prompt("question", SCHEMA, self.root)
            self.assertEqual(result["status"], expected)
            self.assertNotIn("SECRET", json.dumps(result))
            self.assertEqual(invoke.call_count, 1)
            self.assertEqual(select.call_count, 1)
            if expected in {"FAILED", "BLOCKED"} and error is None:
                self.assertEqual(result["failure_phase"], "post-start")
        with mock.patch.object(
            adapter,
            "select_backend",
            return_value=dict(
                status="BLOCKED",
                backend=None,
                version=None,
                fallback=[],
                reason="no auth",
            ),
        ):
            result = adapter.run_prompt("question", SCHEMA, self.root)
        self.assertEqual(result["reason"], "no auth")

    def test_deep_manifest_or_schema_blocks_without_execution(self):
        plugin = self.plugin()
        self.put("plugin/.claude-plugin/plugin.json", "[" * 2000 + "0" + "]" * 2000)
        with mock.patch.object(adapter, "select_backend") as select:
            result = adapter.run_prompt(
                "question", SCHEMA, self.root, plugin_root=plugin, judge_snapshot=True
            )
        self.assertEqual(result["status"], "BLOCKED")
        select.assert_not_called()
        schema = {"type": "object"}
        schema["nested"] = schema
        with (
            mock.patch.object(adapter, "select_backend", return_value=self.ready()),
            mock.patch.object(adapter.shutil, "which", return_value="codex"),
            mock.patch.object(adapter, "invoke") as invoke,
        ):
            result = adapter.run_prompt("question", schema, self.root)
        self.assertEqual(result["status"], "BLOCKED")
        invoke.assert_not_called()

    def test_deep_cli_schema_returns_blocked_json_and_exit_two(self):
        raw = "[" * 2000 + "0" + "]" * 2000
        schema = self.put("schema-deep.json", raw)
        result = subprocess.run(
            [adapter.sys.executable, str(ENTRYPOINT), "run", "--schema", str(schema)],
            input="inert request",
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "BLOCKED")
        self.assertEqual(result.stderr, "")

    def test_model_provenance(self):
        self.assertEqual(adapter.model_provenance("actual", "alias"), "observed")
        self.assertEqual(adapter.model_provenance(None, "alias"), "requested")
        self.assertEqual(adapter.model_provenance(None, None), "unreported")
        with (
            mock.patch.object(
                adapter, "select_backend", return_value=self.ready("claude")
            ),
            mock.patch.object(adapter.shutil, "which", return_value="cli"),
            mock.patch.object(
                adapter, "invoke", return_value=(0, '{"structured_output":{}}')
            ),
        ):
            result = adapter.run_prompt("question", SCHEMA, self.root, model="alias")
        self.assertEqual(result["model"], "alias")
        self.assertIsNone(result["observed_model"])
        self.assertEqual(result["model_source"], "requested")

    def test_cli(self):
        with (
            mock.patch.object(adapter, "select_backend", return_value=self.ready()),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(adapter.main(["detect"]), 0)
        self.assertEqual(json.loads(output.getvalue())["backend"], "codex")
        schema = self.put("schema.json", json.dumps(SCHEMA))
        with (
            mock.patch.object(
                adapter, "run_prompt", return_value={"status": "COMPLETED"}
            ),
            mock.patch.object(adapter.sys, "stdin", io.StringIO("question")),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(adapter.main(["run", "--schema", str(schema)]), 0)
        for argv in (["run"], ["run", "--schema", str(schema) + ".missing"]):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(adapter.main(argv), 2)
            self.assertEqual(json.loads(output.getvalue())["status"], "BLOCKED")


def codex_invoke(argv, prompt, root, temporary, timeout):
    (temporary / "answer.json").write_text('{"ok":true}')
    return 0, ""


class SelectionAndCeilingTests(unittest.TestCase):
    """ADR-46: raised cap, selection by skill and the per-session ceiling."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.plugin = self.root / "plugin"
        self.put("plugin/.claude-plugin/plugin.json", '{"name":"fixture"}')
        self.put("plugin/commands/stage.md", "Stage command.")
        self.put("plugin/agents/worker.md", "Worker agent.")
        self.put("plugin/skills/AI-AGENT-GUIDE.md", "Guide text.")
        self.put("plugin/skills/alpha/SKILL.md", "Alpha skill.")
        self.put("plugin/skills/alpha/docs/more.md", "Alpha support file.")
        self.put("plugin/skills/alpha/notes.txt", "Not prompt Markdown.")
        self.put("plugin/skills/beta/SKILL.md", "Beta skill BETA-ONLY.")

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
        return path

    def selection(self, **values):
        base = {
            "command": "commands/stage.md",
            "agent": "agents/worker.md",
            "guides": ["skills/AI-AGENT-GUIDE.md"],
            "skills": ["alpha"],
        }
        base.update(values)
        return base

    def sized_command(self, total):
        """Make the whole-corpus context exactly `total` bytes in one command."""
        header = len("\n--- commands/stage.md ---\n")
        self.put("plugin/commands/stage.md", "x" * (total - header))
        for extra in ("agents", "skills"):
            shutil.rmtree(self.plugin / extra, ignore_errors=True)
        return self.plugin

    def run_codex(self, request, **options):
        ready = dict(status="READY", backend="codex", version="1", fallback=[])
        with (
            mock.patch.object(adapter, "select_backend", return_value=ready),
            mock.patch.object(adapter.shutil, "which", return_value="cli"),
            mock.patch.object(adapter, "invoke", side_effect=codex_invoke),
        ):
            return adapter.run_prompt(
                request, SCHEMA, self.root, plugin_root=self.plugin, **options
            )

    def test_the_cap_and_the_session_ceiling_are_the_adr_values(self):
        self.assertEqual(adapter.MAX_CONTEXT, 890_000)
        self.assertEqual(adapter.SESSION_CEILING, 540_000)

    def test_a_selection_reads_the_fixed_part_and_only_selected_skills(self):
        _, context, components = adapter.plugin_context(self.plugin, self.selection())
        self.assertEqual(
            [item["path"] for item in components],
            [
                "agents/worker.md",
                "commands/stage.md",
                "skills/AI-AGENT-GUIDE.md",
                "skills/alpha/SKILL.md",
                "skills/alpha/docs/more.md",
            ],
        )
        self.assertIn("Alpha skill.", context)
        self.assertEqual(context.count("BETA-ONLY"), 0)
        self.assertNotIn("skills/beta", context)
        _, other, _ = adapter.plugin_context(
            self.plugin, {"skills": ["beta"], "guides": []}
        )
        self.assertIn("BETA-ONLY", other)
        self.assertNotIn("Stage command.", other)
        self.assertNotIn("Alpha skill.", other)

    def test_an_empty_selection_reads_nothing(self):
        self.assertEqual(adapter.plugin_context(self.plugin, {})[1:], ("", []))

    def test_an_unknown_skill_names_itself_and_exits_one(self):
        with self.assertRaisesRegex(adapter.ContextRefusal, "Unknown skill.*gamma"):
            adapter.plugin_context(self.plugin, self.selection(skills=["gamma"]))
        selection = self.root / "selection.json"
        selection.write_text(json.dumps(self.selection(skills=["gamma"])))
        schema = self.put("schema.json", json.dumps(SCHEMA))
        argv = [
            "run",
            "--schema",
            str(schema),
            "--plugin-root",
            str(self.plugin),
            "--selection",
            str(selection),
        ]
        with (
            mock.patch.object(adapter.sys, "stdin", io.StringIO("question")),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(adapter.main(argv), 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("gamma", result["reason"])

    def test_invalid_selections_are_refused_with_a_safe_message(self):
        link = self.root / "link"
        cases = [
            ([], "object with command"),
            ({"extra": 1}, "object with command"),
            (self.selection(guides="skills/AI-AGENT-GUIDE.md"), "guides must be"),
            (self.selection(skills=[1]), "skills must be"),
            (self.selection(command=7), "invalid file: 7"),
            (self.selection(command="../outside.md"), "invalid file"),
            (self.selection(command="agents/worker.md"), "invalid file"),
            (self.selection(guides=["skills/alpha/SKILL.md"]), "invalid file"),
            (self.selection(command="commands/none.md"), "missing file"),
            (self.selection(skills=["Alpha"]), "Unknown skill"),
            (self.selection(skills=["../alpha"]), "Unknown skill"),
            (self.selection(skills=["notes.txt"]), "Unknown skill"),
        ]
        for selection, message in cases:
            with self.subTest(selection=selection):
                with self.assertRaisesRegex(adapter.ContextRefusal, message):
                    adapter.plugin_context(self.plugin, selection)
        link.symlink_to(self.plugin / "skills" / "alpha", target_is_directory=True)
        (self.plugin / "skills" / "linked").symlink_to(
            self.plugin / "skills" / "alpha", target_is_directory=True
        )
        with self.assertRaisesRegex(adapter.ContextRefusal, "Unknown skill.*linked"):
            adapter.plugin_context(self.plugin, self.selection(skills=["linked"]))

    def test_symlinked_component_folders_are_refused_for_a_selection(self):
        moved = self.plugin / "moved"
        (self.plugin / "commands").rename(moved)
        (self.plugin / "commands").symlink_to(moved, target_is_directory=True)
        with self.assertRaisesRegex(adapter.ContextRefusal, "missing file"):
            adapter.plugin_context(self.plugin, self.selection())
        (self.plugin / "commands").unlink()
        moved.rename(self.plugin / "commands")
        skills = self.plugin / "skills"
        skills.rename(self.plugin / "moved-skills")
        skills.symlink_to(self.plugin / "moved-skills", target_is_directory=True)
        with self.assertRaisesRegex(adapter.ContextRefusal, "Unknown skill"):
            adapter.plugin_context(self.plugin, self.selection(guides=[]))

    def test_a_selection_without_a_plugin_root_is_refused(self):
        with self.assertRaisesRegex(adapter.ContextRefusal, "needs a plugin root"):
            adapter.plugin_context(None, self.selection())
        self.assertEqual(adapter.plugin_context(None), (None, "", []))

    def test_a_selection_and_the_judge_snapshot_exclude_each_other(self):
        with self.assertRaisesRegex(adapter.ContextRefusal, "exclude each other"):
            adapter.plugin_context(self.plugin, self.selection(), True)

    def test_selected_files_above_the_ceiling_are_refused_naming_adr_46(self):
        with mock.patch.object(adapter, "SESSION_CEILING", 60):
            with self.assertRaisesRegex(adapter.ContextRefusal, r"60 bytes.*ADR-46"):
                adapter.plugin_context(self.plugin, self.selection())

    def test_the_composed_request_is_bounded_at_the_session_ceiling(self):
        selection = self.selection()
        _, context, _ = adapter.plugin_context(self.plugin, selection)
        ceiling = adapter.SESSION_CEILING
        overhead = len(adapter.codex_evaluation_prompt(context, "x", True).encode()) - 1
        self.assertLess(len(context.encode()), ceiling)
        exact = "x" * (ceiling - overhead)
        result = self.run_codex(exact, selection=selection)
        self.assertEqual(result["status"], "COMPLETED")
        over = self.run_codex(exact + "x", selection=selection)
        self.assertEqual(over["status"], "BLOCKED")
        self.assertIn("ADR-46", over["reason"])
        self.assertIn("540000", over["reason"])
        self.assertEqual(over["refusal"], "context")
        self.assertEqual(over["text"], "")
        # The judge snapshot is bound only by MAX_CONTEXT.
        self.assertEqual(
            self.run_codex(exact + "x", judge_snapshot=True)["status"], "COMPLETED"
        )

    def run_claude(self, request, **options):
        ready = dict(status="READY", backend="claude", version="1", fallback=[])
        envelope = '{"structured_output":{"ok":true}}'
        with (
            mock.patch.object(adapter, "select_backend", return_value=ready),
            mock.patch.object(adapter.shutil, "which", return_value="cli"),
            mock.patch.object(adapter, "invoke", return_value=(0, envelope)),
        ):
            return adapter.run_prompt(
                request, SCHEMA, self.root, plugin_root=self.plugin, **options
            )

    def test_an_empty_selection_is_still_bounded_for_codex(self):
        ceiling = adapter.SESSION_CEILING
        overhead = len(adapter.codex_evaluation_prompt("", "x", True).encode()) - 1
        exact = "x" * (ceiling - overhead)
        self.assertEqual(self.run_codex(exact, selection={})["status"], "COMPLETED")
        over = self.run_codex(exact + "x", selection={})
        self.assertEqual(over["status"], "BLOCKED")
        self.assertEqual(over["refusal"], "context")
        self.assertIn("ADR-46", over["reason"])

    def test_the_native_backend_is_bound_by_the_same_ceiling(self):
        selection = self.selection()
        _, context, _ = adapter.plugin_context(self.plugin, selection)
        exact = "x" * (adapter.SESSION_CEILING - len(context.encode()))
        self.assertEqual(
            self.run_claude(exact, selection=selection)["status"], "COMPLETED"
        )
        over = self.run_claude(exact + "x", selection=selection)
        self.assertEqual(over["status"], "BLOCKED")
        self.assertEqual(over["refusal"], "context")
        self.assertEqual(over["text"], "")
        # With the judge snapshot the native request is only bound by MAX_CONTEXT.
        self.assertEqual(
            self.run_claude(exact + "x", judge_snapshot=True)["status"], "COMPLETED"
        )

    def test_the_whole_corpus_is_capped_at_the_raised_value(self):
        plugin = self.sized_command(adapter.MAX_CONTEXT)
        _, context, _ = adapter.plugin_context(plugin, None, True)
        self.assertEqual(len(context.encode()), adapter.MAX_CONTEXT)
        self.sized_command(adapter.MAX_CONTEXT + 1)
        with self.assertRaisesRegex(adapter.AdapterError, "context exceeds"):
            adapter.plugin_context(plugin, None, True)

    def test_the_epic_8_worst_case_tree_loads_for_every_caller(self):
        plugin = self.sized_command(627_604)
        self.assertGreater(627_604, adapter.SESSION_CEILING)
        _, context, _ = adapter.plugin_context(plugin, None, True)
        self.assertEqual(len(context.encode()), 627_604)
        result = self.run_codex("question", judge_snapshot=True)
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(len(result["plugin_components"]), 1)

    def test_the_explicit_context_prompt_holds_no_companion_directory(self):
        self.put("companion/commands/other.md", "COMPANION-ONLY command.")
        self.put("plugin/companions/skills/x/SKILL.md", "COMPANION-ONLY nested.")
        for selection, snapshot in ((None, True), (self.selection(), False)):
            _, context, components = adapter.plugin_context(
                self.plugin, selection, snapshot
            )
            prompt = adapter.codex_evaluation_prompt(context, "question")
            self.assertEqual(prompt.count("COMPANION-ONLY"), 0)
            self.assertFalse(any("companion" in item["path"] for item in components))

    def test_a_plugin_session_with_neither_selection_nor_snapshot_is_refused(self):
        with self.assertRaisesRegex(adapter.ContextRefusal, "needs a selection"):
            adapter.plugin_context(self.plugin)
        with self.assertRaisesRegex(adapter.ContextRefusal, "needs a selection"):
            adapter.read_plugin_components(self.plugin)
        result = self.run_codex("question")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["refusal"], "context")
        self.assertEqual(result["text"], "")
        schema = self.put("schema.json", json.dumps(SCHEMA))
        with (
            mock.patch.object(adapter.sys, "stdin", io.StringIO("question")),
            contextlib.redirect_stdout(io.StringIO()) as printed,
        ):
            code = adapter.main(
                ["run", "--schema", str(schema), "--plugin-root", str(self.plugin)]
            )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(printed.getvalue())["refusal"], "context")

    def test_the_command_line_passes_selection_and_snapshot_arguments(self):
        selection = self.put("selection.json", json.dumps(self.selection()))
        schema = self.put("schema.json", json.dumps(SCHEMA))
        for extra, expected in (
            (["--selection", str(selection)], (self.selection(), False)),
            (["--judge-snapshot"], (None, True)),
        ):
            with (
                mock.patch.object(
                    adapter, "run_prompt", return_value={"status": "COMPLETED"}
                ) as run,
                mock.patch.object(adapter.sys, "stdin", io.StringIO("question")),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                code = adapter.main(["run", "--schema", str(schema), *extra])
            self.assertEqual(code, 0)
            self.assertEqual(run.call_args.kwargs["selection"], expected[0])
            self.assertEqual(run.call_args.kwargs["judge_snapshot"], expected[1])


def loader_calls(path):
    """Yield (line, names_a_session, function) for every loader call in one file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    owner = {}
    for function in ast.walk(tree):
        if isinstance(function, ast.FunctionDef):
            for node in ast.walk(function):
                if isinstance(node, ast.Call):
                    owner[id(node)] = function.name  # inner functions come last
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name in LOADERS:
            keywords = {keyword.arg for keyword in node.keywords}
            named = bool(keywords & {"selection", "judge_snapshot"})
            yield node.lineno, len(node.args) >= 2 or named, owner.get(id(node), "")


class SelectionlessPathRemovalTests(unittest.TestCase):
    """AM-67: no caller reads the whole corpus without naming why."""

    # Only these refusal tests of this file call a loader without a selection.
    EXEMPT = {
        "test_agent_cli.py": {
            "test_plugin_sources_and_executable_rejection",
            "test_a_selection_without_a_plugin_root_is_refused",
            "test_a_plugin_session_with_neither_selection_nor_snapshot_is_refused",
            "test_a_call_with_neither_raises_and_the_real_tree_passes_epic_7",
        }
    }

    def test_every_loader_call_names_a_selection_or_the_judge_snapshot(self):
        calls = 0
        for folder in ("scripts", "tests"):
            for path in sorted((PLUGIN / folder).glob("*.py")):
                exempt = self.EXEMPT.get(path.name, set())
                for line, named, function in loader_calls(path):
                    if function in exempt:
                        continue
                    calls += 1
                    with self.subTest(file=path.name, line=line):
                        self.assertTrue(named)
        self.assertGreater(calls, 0)

    def test_agent_cli_forwards_both_arguments_in_its_own_calls(self):
        own = list(loader_calls(PLUGIN / "scripts" / "agent_cli.py"))
        self.assertGreaterEqual(len(own), 2)
        for line, named, _ in own:
            with self.subTest(line=line):
                self.assertTrue(named)

    def test_the_call_scanner_sees_a_bare_call_and_both_arguments(self):
        source = self.root / "calls.py"
        source.write_text(
            "a.read_plugin_components(r)\nplugin_context(r, None, True)\n"
            "a.plugin_context(r, selection=s)\n"
            "a.plugin_context(r, judge_snapshot=True)\n"
            "other(r)\n",
            encoding="utf-8",
        )
        self.assertEqual(
            list(loader_calls(source)),
            [(1, False, ""), (2, True, ""), (3, True, ""), (4, True, "")],
        )

    def test_the_call_scanner_names_the_enclosing_function(self):
        source = self.root / "owned.py"
        source.write_text(
            "def outer():\n    def inner():\n        plugin_context(r)\n"
            "    read_plugin_components(r)\n",
            encoding="utf-8",
        )
        self.assertEqual(
            sorted(loader_calls(source)),
            [(3, False, "inner"), (4, False, "outer")],
        )

    def test_every_command_line_session_names_a_selection_or_the_snapshot(self):
        runs = 0
        for folder in ("commands", "skills"):
            for path in sorted((PLUGIN / folder).rglob("*.md")):
                text = path.read_text(encoding="utf-8")
                for line in text.splitlines():
                    if not re.search(r'scripts/agent_cli\.py" run\b', line):
                        continue
                    runs += 1
                    with self.subTest(file=str(path.relative_to(PLUGIN))):
                        self.assertRegex(line, r"--(selection|judge-snapshot)\b")
        self.assertGreater(runs, 0)

    def test_a_call_with_neither_raises_and_the_real_tree_passes_epic_7(self):
        with self.assertRaises(adapter.ContextRefusal):
            adapter.read_plugin_components(PLUGIN)
        done = subprocess.run(
            [
                sys.executable,
                "-I",
                str(PLUGIN / "tests/component_state.py"),
                "check",
                "--epic",
                "7",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(re.search(r"^OK epic 7", done.stdout, re.M))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)


class GuideSelectionExampleTests(unittest.TestCase):
    def test_the_selection_example_of_the_guide_is_accepted_by_the_real_plugin(self):
        guide = (PLUGIN / "skills" / "AI-AGENT-GUIDE.md").read_text(encoding="utf-8")
        match = re.search(r'for example `(\{"command":[^`]+\})`', guide)
        self.assertIsNotNone(match)
        selection = json.loads(match.group(1))
        paths = adapter.selected_component_paths(PLUGIN, selection)
        self.assertTrue(paths)
        self.assertIn(PLUGIN / selection["command"], paths)


if __name__ == "__main__":
    unittest.main()
