"""Tests for the managed governance block (Story 1.7)."""

from __future__ import annotations

import io
import os
import runpy
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import inject_governance as gov  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures" / "governance"
BLOCK = gov.render_block("\n")


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = gov.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class BlockTextTests(unittest.TestCase):
    def test_block_states_the_seven_rules(self):
        for phrase in (
            "no silent skips",
            "Repository rules first",
            "Tighten-only quality bars",
            "Execution through make",
            "type(#issue): subject",
            "never bypassed",
            "escalated to a maintainer with the approval label",
            "/do-sdlc-setup",
            "/do-sdlc-finish-pr",
            "Review gate required before finish",
            "/do-sdlc-review-gate",
        ):
            self.assertIn(phrase, BLOCK)
        self.assertTrue(BLOCK.startswith(gov.BEGIN + "\n"))
        self.assertTrue(BLOCK.endswith(gov.END + "\n"))

    def test_block_has_no_forbidden_words(self):
        for word in ("subagent", "sub-agent", "main agent", "Agent tool"):
            self.assertNotIn(word, BLOCK)
        self.assertTrue(all(len(line) <= 400 for line in BLOCK.splitlines()))


class ApplyBlockTests(unittest.TestCase):
    def test_absent_file_holds_only_the_block(self):
        self.assertEqual(gov.apply_block(None), BLOCK)

    def test_append_after_one_blank_line(self):
        result = gov.apply_block(fixture("plain.md"))
        self.assertEqual(result, fixture("plain.md") + "\n" + BLOCK)

    def test_append_adds_missing_newline_and_trims_blank_tail(self):
        self.assertEqual(gov.apply_block("text"), "text\n\n" + BLOCK)
        self.assertEqual(gov.apply_block("text\n\n\n\n"), "text\n\n" + BLOCK)

    def test_append_to_empty_file(self):
        self.assertEqual(gov.apply_block(""), BLOCK)

    def test_crlf_files_keep_crlf(self):
        result = gov.apply_block("one\r\ntwo\r\n")
        self.assertEqual(result.count("\n"), result.count("\r\n"))
        self.assertEqual(gov.apply_block(result), result)

    def test_edited_block_is_replaced_outside_text_untouched(self):
        result = gov.apply_block(fixture("edited.md"))
        self.assertEqual(result.count(gov.BEGIN), 1)
        self.assertNotIn("stale edited block", result)
        self.assertTrue(result.startswith("# Project\n\nIntro text.\n\n" + gov.BEGIN))
        self.assertTrue(result.endswith(gov.END + "\n\nTrailing notes.\n"))

    def test_three_runs_are_byte_identical(self):
        first = gov.apply_block(fixture("edited.md"))
        second = gov.apply_block(first)
        third = gov.apply_block(second)
        self.assertEqual(first, second)
        self.assertEqual(second, third)

    def test_duplicate_pairs_and_orphans_are_removed(self):
        text = (
            f"{gov.END}\nkeep a\n{gov.BEGIN}\nold one\n{gov.END}\nkeep b\n"
            f"{gov.BEGIN}\nold two\n{gov.END}\n{gov.BEGIN}\ndangling\n"
        )
        result = gov.apply_block(text)
        self.assertEqual(result.count(gov.BEGIN), 1)
        self.assertEqual(result.count(gov.END), 1)
        self.assertNotIn("old two", result)
        self.assertEqual(result.count("dangling"), 1)
        self.assertIn("keep a\n", result)
        self.assertIn("keep b\n", result)
        self.assertEqual(gov.apply_block(result), result)

    def test_double_begin_drops_first_orphan(self):
        text = f"{gov.BEGIN}\nlost\n{gov.BEGIN}\nx\n{gov.END}\n"
        result = gov.apply_block(text)
        self.assertEqual(result.count(gov.BEGIN), 1)
        self.assertIn("lost\n", result)

    def test_markers_inside_fences_are_ignored(self):
        text = f"```md\n{gov.BEGIN}\nexample\n{gov.END}\n```\n"
        result = gov.apply_block(text)
        self.assertTrue(result.startswith(text))
        self.assertEqual(result.count(gov.BEGIN), 2)

    def test_fence_closing_rules(self):
        shorter = f"````\n```\n{gov.BEGIN}\n{gov.END}\n````\n"
        self.assertEqual(gov.find_markers(shorter.splitlines(True)), [])
        other = f"~~~\n```\n{gov.BEGIN}\n~~~\n{gov.BEGIN}\n{gov.END}\n"
        self.assertEqual(len(gov.find_markers(other.splitlines(True))), 2)
        with_info = f"```\n```md\n{gov.BEGIN}\n"
        self.assertEqual(gov.find_markers(with_info.splitlines(True)), [])
        short_run = f"``\n{gov.BEGIN}\n{gov.END}\n"
        self.assertEqual(len(gov.find_markers(short_run.splitlines(True))), 2)


class UnclosedFenceAndTrailingTextTests(unittest.TestCase):
    def assert_stable(self, text):
        first = gov.apply_block(text)
        second = gov.apply_block(first)
        third = gov.apply_block(second)
        self.assertEqual(first.count(gov.BEGIN), 1)
        self.assertEqual(first.count(gov.END), 1)
        self.assertEqual((first, second), (second, third))
        return first

    def test_unclosed_fence_is_closed_before_the_block(self):
        result = self.assert_stable("# T\n\n```\nunclosed\n")
        self.assertEqual(result, "# T\n\n```\nunclosed\n```\n\n" + BLOCK)

    def test_unclosed_long_tilde_fence_is_closed_with_the_same_run(self):
        result = self.assert_stable("~~~~\ntext")
        self.assertEqual(result, "~~~~\ntext\n~~~~\n\n" + BLOCK)

    def test_unclosed_fence_cli_is_idempotent_and_check_passes(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for file in gov.FILES:
                (root / file).write_text("# T\n\n```\nunclosed\n", encoding="utf-8")
            self.assertEqual(run("--root", name)[0], 0)
            self.assertEqual(run("--root", name)[1].count("UNCHANGED"), 2)
            self.assertEqual(run("--root", name)[1].count("UNCHANGED"), 2)
            self.assertEqual(run("--root", name, "--check")[0], 0)
            self.assertEqual((root / "CLAUDE.md").read_text().count(gov.BEGIN), 1)

    def test_end_marker_with_trailing_text_is_a_marker(self):
        text = f"top\n{gov.BEGIN}\nold\n{gov.END} trailing\nbottom\n"
        result = self.assert_stable(text)
        self.assertNotIn("old\n", result)
        self.assertEqual(result, f"top\n{BLOCK}trailing\nbottom\n")

    def test_begin_marker_with_trailing_text_keeps_the_text(self):
        text = f"  {gov.BEGIN} note\nold\n{gov.END}\n"
        result = self.assert_stable(text)
        self.assertEqual(result, f"note\n{BLOCK}")

    def test_marker_prefix_without_space_is_not_a_marker(self):
        text = f"{gov.BEGIN}x\n"
        self.assertEqual(gov.find_markers([text]), [])


class CliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_creates_both_files_then_is_stable(self):
        code, out, _ = run("--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(out, "CREATED: CLAUDE.md\nCREATED: AGENTS.md\n")
        code, out, _ = run("--root", str(self.root))
        self.assertEqual(out, "UNCHANGED: CLAUDE.md\nUNCHANGED: AGENTS.md\n")
        before = (self.root / "CLAUDE.md").read_bytes()
        run("--root", str(self.root))
        self.assertEqual((self.root / "CLAUDE.md").read_bytes(), before)

    def test_updates_edited_block_keeps_mode(self):
        path = self.root / "CLAUDE.md"
        path.write_text(fixture("edited.md"), encoding="utf-8")
        path.chmod(0o640)
        (self.root / "AGENTS.md").write_text(fixture("plain.md"), encoding="utf-8")
        code, out, _ = run("--root", str(self.root))
        self.assertEqual(out, "UPDATED: CLAUDE.md\nUPDATED: AGENTS.md\n")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        self.assertEqual(path.read_text(encoding="utf-8").count(gov.BEGIN), 1)

    def test_check_reports_differing_without_writing(self):
        path = self.root / "CLAUDE.md"
        path.write_text(fixture("edited.md"), encoding="utf-8")
        code, out, _ = run("--root", str(self.root), "--check")
        self.assertEqual(code, 1)
        self.assertEqual(out, "CLAUDE.md\nAGENTS.md\n")
        self.assertEqual(path.read_text(encoding="utf-8"), fixture("edited.md"))
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_check_passes_when_current(self):
        run("--root", str(self.root))
        code, out, _ = run("--root", str(self.root), "--check")
        self.assertEqual((code, out), (0, ""))

    def test_missing_root_is_usage_error(self):
        code, _, err = run("--root", str(self.root / "absent"))
        self.assertEqual(code, 2)
        self.assertIn("not a directory", err)

    def test_symlink_and_fifo_targets_are_refused(self):
        (self.root / "real.md").write_text("x", encoding="utf-8")
        os.symlink(self.root / "real.md", self.root / "CLAUDE.md")
        code, _, err = run("--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("cannot read CLAUDE.md", err)
        (self.root / "CLAUDE.md").unlink()
        os.mkfifo(self.root / "CLAUDE.md")
        code, _, err = run("--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("not a regular file", err)
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_bad_second_target_leaves_the_first_untouched(self):
        (self.root / "CLAUDE.md").write_text("keep\n", encoding="utf-8")
        (self.root / "real.md").write_text("x", encoding="utf-8")
        os.symlink(self.root / "real.md", self.root / "AGENTS.md")
        code, _, err = run("--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("cannot read AGENTS.md", err)
        kept = (self.root / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertEqual(kept, "keep\n")

    def test_failed_write_leaves_no_temporary_file(self):
        with mock.patch.object(gov.os, "replace", side_effect=OSError("disk full")):
            code, _, err = run("--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("disk full", err)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_script_runs_as_isolated_program(self):
        script = PLUGIN / "scripts" / "inject_governance.py"
        result = subprocess.run(
            [sys.executable, "-I", str(script), "--root", str(self.root)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        agents = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(agents.startswith(gov.BEGIN))

    def test_main_guard_exits_with_status(self):
        script = PLUGIN / "scripts" / "inject_governance.py"
        with mock.patch.object(sys, "argv", ["x", "--root", str(self.root)]):
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    runpy.run_path(str(script), run_name="__main__")
        self.assertEqual(raised.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
