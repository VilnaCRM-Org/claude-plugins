"""Tests for tools/review-gate/sync.py."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

SYNC = Path(__file__).resolve().parents[1] / "sync.py"
SPEC = importlib.util.spec_from_file_location("review_gate_sync", SYNC)
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


def put(path: Path, text: str = "x\n", mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mode is not None:
        path.chmod(mode)
    return path


class FakeRepo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shared = self.root / "shared/review-gate"
        skill = shared / "skills/review-gate"
        put(skill / "SKILL.md", "skill\n")
        put(skill / "references/record-format.md", "fmt\n")
        put(skill / "scripts/check.py", "#!/usr/bin/env python3\n", 0o755)
        put(skill / "scripts/__pycache__/junk.pyc", "junk")
        for name in sync.GATE_AGENTS:
            put(shared / "agents" / name, "agent\n")
        put(shared / "agents/notes.txt", "ignored\n")
        self.shared = shared
        self.plugin = self.make_plugin("alpha")

    def make_plugin(self, name: str) -> Path:
        plugin = self.root / "plugins" / name
        put(plugin / ".claude-plugin/plugin.json", "{}")
        return plugin

    def add_lenses(self, plugin: Path) -> Path:
        return put(plugin / sync.LENSES, "own lenses\n")

    def run_sync(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sync.main([*argv, "--root", str(self.root)])
        return code, out.getvalue()


class WriteTests(FakeRepo):
    def test_write_copies_everything_and_preserves_exec_bit(self):
        code, out = self.run_sync("--write")
        self.assertEqual(code, 0)
        skill = self.plugin / "skills/review-gate"
        self.assertEqual((skill / "SKILL.md").read_text(), "skill\n")
        self.assertEqual((skill / "references/record-format.md").read_text(), "fmt\n")
        self.assertTrue(os.access(skill / "scripts/check.py", os.X_OK))
        self.assertTrue((self.plugin / "agents/gate-code-reviewer.md").is_file())
        self.assertFalse((self.plugin / "agents/notes.txt").exists())
        self.assertFalse((skill / "scripts/__pycache__").exists())
        self.assertIn("wrote alpha/skills/review-gate/SKILL.md", out)

    def test_write_is_idempotent(self):
        self.run_sync("--write")
        code, out = self.run_sync("--write")
        self.assertEqual(code, 0)
        self.assertNotIn("wrote", out)

    def test_write_fixes_drift_and_lost_exec_bit(self):
        self.run_sync("--write")
        skill = self.plugin / "skills/review-gate"
        (skill / "SKILL.md").write_text("edited\n")
        (skill / "scripts/check.py").chmod(0o644)
        _, out = self.run_sync("--write")
        self.assertEqual((skill / "SKILL.md").read_text(), "skill\n")
        self.assertTrue(os.access(skill / "scripts/check.py", os.X_OK))
        self.assertIn("SKILL.md", out)
        self.assertIn("check.py", out)

    def test_write_never_touches_lenses(self):
        lenses = self.add_lenses(self.plugin)
        self.run_sync("--write")
        self.assertEqual(lenses.read_text(), "own lenses\n")

    def test_write_removes_stale_files_but_keeps_lenses(self):
        lenses = self.add_lenses(self.plugin)
        stale_skill = put(self.plugin / "skills/review-gate/old.md")
        other = put(self.plugin / "agents/own-agent.md")
        _, out = self.run_sync("--write")
        self.assertFalse(stale_skill.exists())
        self.assertTrue(other.exists())
        self.assertTrue(lenses.exists())
        self.assertIn("old.md (removed)", out)

    def test_dirs_without_manifest_are_ignored(self):
        (self.root / "plugins/not-a-plugin").mkdir()
        self.run_sync("--write")
        self.assertFalse((self.root / "plugins/not-a-plugin/skills").exists())

    def test_no_plugins_dir(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.assertEqual(sync.plugin_dirs(empty), [])


class OwnershipTests(FakeRepo):
    def test_plugin_owned_gate_prefixed_agent_is_untouched(self):
        own = put(self.plugin / "agents/gate-custom.md", "mine\n")
        self.add_lenses(self.plugin)
        self.run_sync("--write")
        self.assertEqual(own.read_text(), "mine\n")
        self.assertEqual(self.run_sync("--check")[0], 0)

    def test_only_the_six_gate_agents_are_managed(self):
        put(self.shared / "agents/gate-extra-reviewer.md")
        self.run_sync("--write")
        self.assertFalse((self.plugin / "agents/gate-extra-reviewer.md").exists())
        self.assertEqual(len(list((self.plugin / "agents").glob("*.md"))), 6)


class SourceRefusalTests(FakeRepo):
    def refused(self, expected: str):
        for mode in ("--write", "--check"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code, _ = self.run_sync(mode)
            self.assertEqual(code, 2)
            self.assertIn(expected, err.getvalue())
        self.assertFalse((self.plugin / "skills").exists())

    def test_missing_skill_md(self):
        (self.shared / "skills/review-gate/SKILL.md").unlink()
        self.refused("lacks skills/review-gate/SKILL.md")

    def test_missing_agent(self):
        (self.shared / "agents" / sync.GATE_AGENTS[0]).unlink()
        self.refused(f"lacks agents/{sync.GATE_AGENTS[0]}")

    def test_no_agents_at_all(self):
        for name in sync.GATE_AGENTS:
            (self.shared / "agents" / name).unlink()
        self.refused("lacks agents/")

    def test_shared_lens_map_rejected(self):
        put(self.shared / "skills/review-gate/references/plugin-lenses.md")
        self.refused("must not contain plugin-owned")

    def test_symlinked_source_file_rejected(self):
        link = self.shared / "skills/review-gate/link.md"
        link.symlink_to(self.shared / "skills/review-gate/SKILL.md")
        self.refused("is a symlink")


class SymlinkTests(FakeRepo):
    def setUp(self):
        super().setUp()
        self.outside = self.root / "outside"
        self.outside.mkdir()

    def test_symlinked_skill_directory_is_drift_and_never_written(self):
        (self.plugin / "skills").mkdir()
        (self.plugin / "skills/review-gate").symlink_to(self.outside)
        code, out = self.run_sync("--check", "--allow-missing-lenses")
        self.assertEqual(code, 1)
        self.assertIn("SKILL.md: symlinked path", out)
        code, out = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertIn("refused alpha/skills/review-gate/SKILL.md", out)
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_symlinked_destination_file_not_written_through(self):
        target = put(self.outside / "target.md", "keep\n")
        agents = self.plugin / "agents"
        agents.mkdir()
        (agents / sync.GATE_AGENTS[0]).symlink_to(target)
        code, out = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertEqual(target.read_text(), "keep\n")
        self.assertIn("incomplete", out)

    def test_symlinked_agents_directory(self):
        (self.plugin / "agents").symlink_to(self.outside)
        self.assertEqual(self.run_sync("--write")[0], 1)
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_stale_symlink_is_not_followed_or_removed_when_dir(self):
        self.run_sync("--write")
        link = self.plugin / "skills/review-gate/extra"
        link.symlink_to(self.outside)
        code, out = self.run_sync("--check", "--allow-missing-lenses")
        self.assertEqual(code, 1)
        self.assertIn("review-gate/extra: symlinked path", out)
        code, out = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertIn("refused alpha/skills/review-gate/extra: symlinked path", out)
        self.assertIn("incomplete", out)
        self.assertTrue(link.is_symlink())
        self.assertTrue(self.outside.is_dir())

    def test_stale_symlink_to_file_is_refused_not_silently_skipped(self):
        self.run_sync("--write")
        link = self.plugin / "skills/review-gate/old.md"
        link.symlink_to(put(self.outside / "t.md", "keep\n"))
        code, out = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertNotIn("done", out)
        self.assertTrue(link.is_symlink())

    def test_directory_at_destination_refused_not_crash(self):
        (self.plugin / "skills/review-gate/SKILL.md").mkdir(parents=True)
        code, out = self.run_sync("--check", "--allow-missing-lenses")
        self.assertEqual(code, 1)
        self.assertIn("SKILL.md: not a regular file", out)
        code, out = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertIn("refused alpha/skills/review-gate/SKILL.md: not a regular", out)
        self.assertTrue((self.plugin / "skills/review-gate/SKILL.md").is_dir())
        self.assertTrue((self.plugin / "skills/review-gate/references").is_dir())

    def test_file_where_parent_directory_belongs_refused(self):
        put(self.plugin / "agents", "not a dir\n")
        code, out = self.run_sync("--check", "--allow-missing-lenses")
        self.assertEqual(code, 1)
        self.assertIn("parent is not a directory", out)
        code, out = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertIn("refused alpha/agents/", out)
        self.assertEqual((self.plugin / "agents").read_text(), "not a dir\n")

    def test_symlinked_plugin_directory_refused(self):
        real = self.root / "real"
        real.mkdir()
        (self.root / "plugins/beta").symlink_to(real)
        put(real / ".claude-plugin/plugin.json", "{}")
        code, _ = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertFalse((real / "skills").exists())

    def test_symlinked_plugins_directory_refused(self):
        moved = self.root / "moved"
        (self.root / "plugins").rename(moved)
        (self.root / "plugins").symlink_to(moved)
        code, _ = self.run_sync("--write")
        self.assertEqual(code, 1)
        self.assertFalse((moved / "alpha/skills").exists())


class AtomicWriteTests(FakeRepo):
    def test_write_uses_replace_and_leaves_no_temp_files(self):
        calls = []
        real = os.replace

        def spy(src, dst):
            calls.append(Path(dst).name)
            return real(src, dst)

        os.replace = spy
        try:
            self.run_sync("--write")
        finally:
            os.replace = real
        self.assertIn("SKILL.md", calls)
        leftovers = list(self.plugin.rglob(".sync-*"))
        self.assertEqual(leftovers, [])

    def test_failed_replace_cleans_temp_file(self):
        real = os.replace

        def boom(src, dst):
            raise OSError("disk full")

        os.replace = boom
        try:
            with self.assertRaises(OSError):
                self.run_sync("--write")
        finally:
            os.replace = real
        self.assertEqual(list(self.plugin.rglob(".sync-*")), [])


class CheckTests(FakeRepo):
    def synced(self):
        self.add_lenses(self.plugin)
        self.run_sync("--write")

    def test_in_sync(self):
        self.synced()
        code, out = self.run_sync("--check")
        self.assertEqual(code, 0)
        self.assertIn("in sync", out)

    def test_missing_files_reported(self):
        self.add_lenses(self.plugin)
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("alpha/skills/review-gate/SKILL.md: missing", out)
        self.assertIn("alpha/agents/gate-code-reviewer.md: missing", out)
        self.assertIn("sync.py --write", out)

    def test_drift_reported(self):
        self.synced()
        (self.plugin / "agents/gate-code-reviewer.md").write_text("edited\n")
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("alpha/agents/gate-code-reviewer.md: drifted", out)

    def test_lost_exec_bit_reported(self):
        self.synced()
        (self.plugin / "skills/review-gate/scripts/check.py").chmod(0o644)
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("check.py: not executable", out)

    def test_stale_file_reported(self):
        self.synced()
        put(self.plugin / "skills/review-gate/old.md")
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("review-gate/old.md: stale", out)

    def test_missing_lenses_fails_by_default(self):
        self.run_sync("--write")
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("plugin-lenses.md: missing (plugin-owned)", out)

    def test_allow_missing_lenses(self):
        self.run_sync("--write")
        code, _ = self.run_sync("--check", "--allow-missing-lenses")
        self.assertEqual(code, 0)

    def test_check_never_modifies_anything(self):
        self.run_sync("--write")
        before = sorted(p for p in self.plugin.rglob("*"))
        self.run_sync("--check")
        self.assertEqual(before, sorted(p for p in self.plugin.rglob("*")))

    def test_lenses_content_is_not_compared(self):
        self.synced()
        (self.plugin / sync.LENSES).write_text("anything\n")
        self.assertEqual(self.run_sync("--check")[0], 0)

    def test_second_plugin_checked_independently(self):
        self.synced()
        self.make_plugin("beta")
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("beta/", out)
        self.assertNotIn("alpha/", out)


class SafetyRulesTests(FakeRepo):
    def setUp(self):
        super().setUp()
        self.source = self.root / "shared/safety-rules/hooks"
        put(self.source / "hooks.json", "{}\n")
        put(self.source / "safety-core.md", "core\n")
        self.add_lenses(self.plugin)
        self.own = put(self.plugin / sync.SAFETY_PLUGIN, "own rules\n")

    def core(self, plugin: Path) -> Path:
        return plugin / sync.SAFETY_CORE

    def test_write_copies_to_a_plugin_with_its_own_part(self):
        self.assertEqual(self.run_sync("--write")[0], 0)
        for rel in sync.SAFETY_FILES:
            self.assertEqual(
                (self.plugin / rel).read_text(),
                (self.root / "shared/safety-rules" / rel).read_text(),
            )
        self.assertEqual(self.own.read_text(), "own rules\n")
        self.assertEqual(self.run_sync("--check")[0], 0)

    def test_a_plugin_without_its_own_part_is_skipped(self):
        beta = self.make_plugin("beta")
        self.add_lenses(beta)
        kept = put(beta / "hooks/hooks.json", "beta's own\n")
        self.assertEqual(self.run_sync("--write")[0], 0)
        self.assertEqual(kept.read_text(), "beta's own\n")
        self.assertFalse(self.core(beta).exists())
        self.assertEqual(self.run_sync("--check")[0], 0)

    def test_drift_and_missing_copy_are_reported(self):
        self.run_sync("--write")
        put(self.core(self.plugin), "weaker\n")
        (self.plugin / "hooks/hooks.json").unlink()
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("alpha/hooks/safety-core.md: drifted", out)
        self.assertIn("alpha/hooks/hooks.json: missing", out)

    def test_core_left_without_the_plugin_part_is_reported(self):
        self.run_sync("--write")
        self.own.unlink()
        for mode in ("--check", "--write"):
            code, out = self.run_sync(mode)
            self.assertEqual(code, 1)
            self.assertIn("alpha/hooks/safety-plugin.md: missing", out)

    def test_symlinked_plugin_part_is_refused(self):
        target = put(self.root / "elsewhere.md")
        self.own.unlink()
        self.own.symlink_to(target)
        for mode in ("--check", "--write"):
            code, out = self.run_sync(mode)
            self.assertEqual(code, 1)
            self.assertIn("alpha/hooks/safety-plugin.md: symlinked path", out)

    def test_another_hook_file_is_reported_and_kept(self):
        self.run_sync("--write")
        extra = put(self.plugin / "hooks/extra.sh")
        for mode in ("--check", "--write"):
            code, out = self.run_sync(mode)
            self.assertEqual(code, 1)
            self.assertIn("alpha/hooks/extra.sh: not part of the safety rules", out)
        self.assertTrue(extra.exists())

    def test_hooks_in_the_manifest_are_reported(self):
        self.run_sync("--write")
        manifest = self.plugin / sync.MANIFEST
        for text in ('{"hooks": {}}', "[]", "not json"):
            manifest.write_text(text)
            code, out = self.run_sync("--check")
            self.assertEqual(code, 1, text)
            self.assertIn("declares hooks or is unreadable", out)

    def test_incomplete_source_is_refused(self):
        (self.source / "safety-core.md").unlink()
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.run_sync("--check")[0], 2)
        self.assertIn("lacks hooks/safety-core.md", err.getvalue())

    def test_symlinked_source_is_refused(self):
        (self.source / "safety-core.md").unlink()
        (self.source / "safety-core.md").symlink_to(put(self.root / "other.md"))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.run_sync("--write")[0], 2)
        self.assertIn("symlink: hooks/safety-core.md", err.getvalue())


class RepositorySafetyRulesTests(unittest.TestCase):
    PLUGINS = ("devops-sdlc", "php-backend-sdlc", "rust-backend-sdlc")

    def test_each_text_stays_within_its_limit(self):
        for name in self.PLUGINS:
            plugin = sync.default_root() / "plugins" / name
            own = (plugin / sync.SAFETY_PLUGIN).read_text(encoding="utf-8")
            core = (plugin / sync.SAFETY_CORE).read_text(encoding="utf-8")
            self.assertLessEqual(len(own), 800, name)
            self.assertLessEqual(len(core + own), 2200, name)


class CliTests(unittest.TestCase):
    def test_requires_a_mode(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                sync.main([])
        self.assertEqual(ctx.exception.code, 2)

    def test_default_root_is_repository_root(self):
        root = sync.default_root()
        self.assertTrue((root / "shared/review-gate").is_dir())

    def test_runs_as_main_script(self):
        import runpy

        saved = sys.argv
        sys.argv = [str(SYNC)]
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    runpy.run_path(str(SYNC), run_name="__main__")
        finally:
            sys.argv = saved
        self.assertEqual(ctx.exception.code, 2)

    def test_default_root_used_when_root_omitted(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sync.main(["--check", "--allow-missing-lenses"])
        self.assertIn(code, (0, 1))


if __name__ == "__main__":
    unittest.main()
