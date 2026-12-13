"""Tests of the pinned companion check and the triage list (Story 8.28)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import runpy
import shutil
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import agent_cli  # noqa: E402
import allowlist  # noqa: E402
import companion_check  # noqa: E402

SCRIPT = PLUGIN / "scripts" / "companion_check.py"
FIXTURE_PROFILE = PLUGIN / "tests/fixtures/profiles/companions/valid.yml"
NOW = "2026-12-20"


def expected_hash(files: dict[str, bytes]) -> str:
    text = "".join(
        f"{name}\n{hashlib.sha256(files[name]).hexdigest()}\n" for name in sorted(files)
    )
    return hashlib.sha256(text.encode()).hexdigest()


def profile_text(entries: list[tuple[str, str, list[str], str]]) -> str:
    lines = ["companions:"]
    for name, digest, skills, reviewed in entries:
        lines += [
            f"  - name: {name}",
            f"    tree_sha256: {digest}",
            f"    skills_allow: [{', '.join(skills)}]",
            f'    reviewed_on: "{reviewed}"',
        ]
    return "\n".join(lines) + "\n"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = companion_check.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    FILES = {
        "skills/review/SKILL.md": b"# Review\nbody\n",
        "skills/review/notes/extra.md": b"more\n",
        "skills/other/SKILL.md": b"not allowed\n",
    }

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.root = self.dir / "trees"
        self.tree = self.root / "kube"
        for name, data in self.FILES.items():
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.digest = expected_hash(
            {k: v for k, v in self.FILES.items() if k.startswith("skills/review/")}
        )
        self.profile = self.dir / "profile.yml"
        self.write_profile(self.digest)

    def write_profile(self, digest: str, reviewed: str = "2026-12-12") -> None:
        self.profile.write_text(
            profile_text([("kube", digest, ["review"], reviewed)]), encoding="utf-8"
        )

    def verify(self, *extra: str) -> tuple[int, str, str]:
        return run(
            "verify", "--profile", str(self.profile), "--root", str(self.root), *extra
        )


class VerifyTests(Base):
    def test_match_exits_zero(self) -> None:
        code, out, _ = self.verify()
        self.assertEqual(code, 0)
        self.assertIn("OK kube", out)
        self.assertNotIn("ESCALATION", out)

    def test_changed_byte(self) -> None:
        (self.tree / "skills/review/SKILL.md").write_bytes(b"# Review\nbodY\n")
        self.assert_unavailable("hash does not match")

    def test_added_allowed_file(self) -> None:
        (self.tree / "skills/review/new.md").write_bytes(b"x")
        self.assert_unavailable("hash does not match")

    def test_removed_allowed_file(self) -> None:
        (self.tree / "skills/review/notes/extra.md").unlink()
        self.assert_unavailable("hash does not match")

    def test_wrong_pin(self) -> None:
        self.write_profile("0" * 64)
        self.assert_unavailable("hash does not match")

    def test_unreadable_allowed_file_is_unavailable_with_an_escalation(self) -> None:
        real = Path.read_bytes

        def deny(path: Path) -> bytes:
            if path.name == "extra.md":
                raise PermissionError(13, "Permission denied")
            return real(path)

        record = self.dir / "record.json"
        with unittest.mock.patch.object(Path, "read_bytes", deny):
            code, out, _ = self.verify("--record", str(record))
        self.assertEqual(code, 1)
        self.assertIn("UNAVAILABLE kube: the companion tree cannot be read", out)
        self.assertIn("ESCALATION", out)
        self.assertEqual(len(json.loads(record.read_text(encoding="utf-8"))), 1)

    def test_missing_tree(self) -> None:
        (self.root / "kube").rename(self.root / "other")
        self.assert_unavailable("missing")

    def test_file_outside_allow_changes_hash_unchanged(self) -> None:
        (self.tree / "skills/other/SKILL.md").write_bytes(b"changed\n")
        (self.tree / "README.md").write_bytes(b"readme")
        code, out, _ = self.verify()
        self.assertEqual(code, 0)
        self.assertIn("OK kube", out)

    def test_git_directory_is_skipped(self) -> None:
        (self.tree / ".git" / "hooks").mkdir(parents=True)
        code, _, _ = self.verify()
        self.assertEqual(code, 0)

    def test_forbidden_paths_name_the_path(self) -> None:
        cases = [
            ("hooks/h.sh", "hooks", "hooks"),
            ("bin/x", "bin", "bin"),
            ("monitors", "monitors", "monitors"),
            (".mcp.json", ".mcp.json", ".mcp.json"),
            (".lsp.json", ".lsp.json", ".lsp.json"),
            ("skills/review/bin/tool", "skills/review/bin", "skills/review/bin"),
            ("settings.json", "settings.json", "settings.json"),
            ("a/b/settings.local.json", "a/b/settings.local.json", "a"),
        ]
        for case, reported, cleanup in cases:
            with self.subTest(case=case):
                path = self.tree / case
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"{}")
                code, out, _ = self.verify()
                self.assertEqual(code, 1)
                self.assertIn("UNAVAILABLE kube", out)
                self.assertIn(f"hold: {reported}\n", out)
                self.assertIn("ESCALATION", out)
                target = self.tree / cleanup
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()

    def test_forbidden_names_match_case_insensitively(self) -> None:
        for case in ("Hooks/h.md", "BIN/x", ".MCP.json", "Settings.JSON"):
            with self.subTest(case=case):
                path = self.tree / case
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"{}")
                code, out, _ = self.verify()
                self.assertEqual(code, 1)
                top = self.tree / case.split("/")[0]
                self.assertIn(top.name, out)
                if top.is_dir():
                    shutil.rmtree(top)
                else:
                    top.unlink()

    def test_unreadable_directory_is_unavailable(self) -> None:
        def deny(top: object, **kwargs: object) -> object:
            kwargs["onerror"](PermissionError(13, "Permission denied", "x"))  # type: ignore[operator]
            return iter(())

        with unittest.mock.patch("os.walk", deny):
            code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("cannot be read: Permission denied", out)

    def test_missing_allowed_skill_directory_is_unavailable(self) -> None:
        shutil.rmtree(self.tree / "skills" / "review")
        self.write_profile(hashlib.sha256(b"").hexdigest())
        code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("allowed skill directory is missing", out)

    def test_executable_and_non_markdown_skill_files_are_refused(self) -> None:
        run_sh = self.tree / "skills/review/run.sh"
        run_sh.write_bytes(b"#!/bin/sh\n")
        self.assert_unavailable("skills/review/run.sh")
        run_sh.unlink()
        md = self.tree / "skills/review/SKILL.md"
        md.chmod(0o755)
        self.assert_unavailable("skills/review/SKILL.md")

    def test_symlink_is_refused(self) -> None:
        os.symlink(self.tree / "skills/other/SKILL.md", self.tree / "link.md")
        self.assert_unavailable("link.md")

    def test_record_file_and_escalation_keys(self) -> None:
        self.write_profile("0" * 64)
        record = self.dir / "esc.json"
        code, out, _ = self.verify("--record", str(record))
        self.assertEqual(code, 1)
        data = json.loads(record.read_text())
        self.assertEqual(len(data), 1)
        self.assertEqual(
            sorted(data[0]),
            [
                "blocking_finding",
                "exit_condition",
                "owner",
                "recommended_action",
                "stage",
            ],
        )
        self.assertIn("kube", data[0]["blocking_finding"])
        line = [x for x in out.splitlines() if x.startswith("ESCALATION ")][0]
        self.assertEqual(json.loads(line[len("ESCALATION ") :]), data[0])

    def test_record_file_empty_on_success(self) -> None:
        record = self.dir / "esc.json"
        code, _, _ = self.verify("--record", str(record))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(record.read_text()), [])

    def test_record_unwritable(self) -> None:
        code, _, err = self.verify("--record", str(self.dir / "no" / "esc.json"))
        self.assertEqual(code, 2)
        self.assertIn("cannot write the record", err)

    def test_age_warns_and_exits_zero(self) -> None:
        self.write_profile(self.digest, "2026-09-20")
        code, out, err = self.verify("--max-age-days", "90", "--now", NOW)
        self.assertEqual((code, "OK kube" in out), (0, True))
        self.assertIn("WARNING kube: reviewed 91 days ago", err)

    def test_age_within_limit_is_quiet(self) -> None:
        self.write_profile(self.digest, "2026-09-21")
        code, _, err = self.verify("--max-age-days", "90", "--now", NOW)
        self.assertEqual((code, err), (0, ""))

    def test_age_defaults_to_today(self) -> None:
        self.write_profile(self.digest, "2020-01-01")
        code, _, err = self.verify("--max-age-days", "90")
        self.assertEqual(code, 0)
        self.assertIn("WARNING", err)

    def test_bad_now(self) -> None:
        code, _, err = self.verify("--max-age-days", "90", "--now", "soon")
        self.assertEqual(code, 2)
        self.assertIn("--now", err)

    def test_bad_reviewed_on(self) -> None:
        self.write_profile(self.digest, "yesterday")
        code, _, err = self.verify("--max-age-days", "90", "--now", NOW)
        self.assertEqual(code, 2)
        self.assertIn("reviewed_on", err)

    def test_reviewed_on_is_ignored_without_max_age(self) -> None:
        self.write_profile(self.digest, "yesterday")
        code, _, _ = self.verify()
        self.assertEqual(code, 0)

    def assert_unavailable(self, reason: str) -> None:
        code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("UNAVAILABLE kube", out)
        self.assertIn(reason, out)
        self.assertIn("ESCALATION", out)


class ProfileTests(Base):
    def run_profile(self, text: str, command: str = "list") -> tuple[int, str, str]:
        self.profile.write_text(text, encoding="utf-8")
        return run(command, "--profile", str(self.profile))

    def test_unreadable_profile(self) -> None:
        code, _, err = run("list", "--profile", str(self.dir / "absent.yml"))
        self.assertEqual(code, 2)
        self.assertIn("cannot read the profile", err)

    def test_invalid_yaml(self) -> None:
        code, _, err = self.run_profile("a: [unclosed\n")
        self.assertEqual(code, 2)
        self.assertIn("ERROR", err)

    def test_no_companions_key(self) -> None:
        self.assertEqual(self.run_profile("schema_version: 2\n"), (0, "", ""))
        self.assertEqual(self.run_profile("- a\n"), (0, "", ""))

    def test_verify_without_companions(self) -> None:
        self.profile.write_text("x: 1\n", encoding="utf-8")
        code, out, _ = self.verify()
        self.assertEqual((code, out), (0, ""))

    def test_bad_shapes(self) -> None:
        base = "companions:\n  - name: kube\n    tree_sha256: abc\n"
        cases = {
            "companions: 3\n": "must be a list",
            "companions:\n  - plain\n": "must be a mapping",
            base + "    reviewed_on: x\n": "lacks the key skills_allow",
            "companions:\n  - name: ../x\n    tree_sha256: a\n"
            "    skills_allow: [a]\n    reviewed_on: x\n": "bare name",
            "companions:\n  - name: 3\n    tree_sha256: a\n"
            "    skills_allow: [a]\n    reviewed_on: x\n": "bare name",
            "companions:\n  - name: a..b\n    tree_sha256: a\n"
            "    skills_allow: [a]\n    reviewed_on: x\n": "bare name",
            base + "    skills_allow: a\n    reviewed_on: x\n": "skills_allow",
            base + "    skills_allow: [../a]\n    reviewed_on: x\n": "skills_allow",
            base + "    skills_allow: [1]\n    reviewed_on: x\n": "skills_allow",
            "companions:\n  - name: kube\n    tree_sha256: 7\n"
            "    skills_allow: [a]\n    reviewed_on: x\n": "tree_sha256",
        }
        for text, message in cases.items():
            with self.subTest(text=text):
                code, _, err = self.run_profile(text)
                self.assertEqual(code, 2)
                self.assertIn(message, err)


class ListTests(Base):
    def test_list_one_line_per_skill(self) -> None:
        self.profile.write_text(
            profile_text(
                [
                    ("kube", "a", ["review", "audit"], "2026-12-12"),
                    ("net", "b", ["probe"], "2026-12-12"),
                ]
            ),
            encoding="utf-8",
        )
        code, out, _ = run("list", "--profile", str(self.profile))
        self.assertEqual(code, 0)
        self.assertEqual(
            out.splitlines(),
            [
                "kube/review: interactive only",
                "kube/audit: interactive only",
                "net/probe: interactive only",
            ],
        )

    def test_list_of_the_fixture_profile(self) -> None:
        code, out, _ = run("list", "--profile", str(FIXTURE_PROFILE))
        self.assertEqual(code, 0)
        self.assertEqual(
            out, "example-kube-skills/kubernetes-review: interactive only\n"
        )

    def test_triage_rows(self) -> None:
        code, out, _ = run("triage-rows", "--profile", str(FIXTURE_PROFILE))
        self.assertEqual(code, 0)
        row = out.splitlines()[0]
        self.assertTrue(row.startswith("| example-kube-skills/kubernetes-review |"))
        self.assertIn("interactive only", row)
        self.assertIn("NOT APPLICABLE", row)

    def test_triage_rows_error(self) -> None:
        code, _, err = run("triage-rows", "--profile", str(self.dir / "absent.yml"))
        self.assertEqual(code, 2)
        self.assertIn("ERROR", err)


class HeadlessTests(unittest.TestCase):
    def test_explicit_context_holds_no_companion_bytes(self) -> None:
        marker = "COMPANION-SECRET-INSTRUCTION"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "plugin"
            (root / ".claude-plugin").mkdir(parents=True)
            (root / ".claude-plugin/plugin.json").write_text(
                json.dumps({"name": "p", "version": "1"}), encoding="utf-8"
            )
            (root / "skills/own").mkdir(parents=True)
            (root / "skills/own/SKILL.md").write_text("# Own skill\n", encoding="utf-8")
            companion = root / "companions/kube/skills/review"
            companion.mkdir(parents=True)
            (companion / "SKILL.md").write_text(f"# {marker}\n", encoding="utf-8")
            (root / "skills/own/companions").mkdir()
            context, components = agent_cli.read_plugin_components(root)
            self.assertIn("Own skill", context)
            self.assertNotIn(marker, context)
            self.assertEqual(len(components), 1)
            self.assertEqual(sum(marker in item["path"] for item in components), 0)
            self.assertEqual(
                len(context.encode()),
                len(
                    agent_cli.component_chunk(
                        root, root / "skills/own/SKILL.md", "# Own skill\n"
                    ).encode()
                ),
            )


class PerformanceTests(unittest.TestCase):
    def test_twenty_companions_verify_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entries = []
            for number in range(20):
                name = f"comp{number}"
                files = {}
                for skill in ("a", "b"):
                    path = base / "trees" / name / "skills" / skill / "SKILL.md"
                    path.parent.mkdir(parents=True)
                    data = f"# {name} {skill}\n".encode() * 50
                    path.write_bytes(data)
                    files[f"skills/{skill}/SKILL.md"] = data
                entries.append((name, expected_hash(files), ["a", "b"], "2026-12-12"))
            profile = base / "p.yml"
            profile.write_text(profile_text(entries), encoding="utf-8")
            started = time.monotonic()
            code, out, _ = run(
                "verify", "--profile", str(profile), "--root", str(base / "trees")
            )
            self.assertLess(time.monotonic() - started, 2)
            self.assertEqual(code, 0)
            self.assertEqual(out.count("OK comp"), 20)


class CompanionDocumentTests(unittest.TestCase):
    """The companion document and the pin rules of Story 8.29."""

    DOC = PLUGIN / "docs/companions.md"
    PROFILES = PLUGIN / "tests/fixtures/profiles/companions"

    def test_document_explains_the_pin_and_its_limits(self) -> None:
        text = self.DOC.read_text(encoding="utf-8")
        for needle in (
            "## The pin",
            "## Refresh by pull request",
            "## The 90-day review",
            "never gets a write path",
            "never becomes a gate",
            "interactive sessions only",
            "needs network access",
        ):
            self.assertIn(needle, text)

    def test_document_records_the_rubric_result_without_a_pin(self) -> None:
        text = self.DOC.read_text(encoding="utf-8")
        self.assertIn("| X-17 kubernetes-skill |", text)
        self.assertIn("REFERENCE (gate M), no pin", text)
        self.assertIn("2026-12-13", text)
        for entry in self.PROFILES.glob("*.yml"):
            self.assertNotIn("kubernetes-skill", entry.read_text(encoding="utf-8"))

    def test_branch_name_instead_of_commit_is_refused(self) -> None:
        import validate_profile

        text = (self.PROFILES / "valid.yml").read_text(encoding="utf-8")
        pin = "commit: 0123456789abcdef0123456789abcdef01234567"
        self.assertIn(pin, text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.yml"
            path.write_text(text.replace(pin, "commit: release-next"), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = validate_profile.main(["--profile", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("commit", out.getvalue())


class EntrypointTests(unittest.TestCase):
    def test_main_guard(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            old = sys.argv
            sys.argv = ["companion_check.py", "list", "--profile", str(FIXTURE_PROFILE)]
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    runpy.run_path(str(SCRIPT), run_name="__main__")
            finally:
                sys.argv = old
        self.assertEqual(caught.exception.code, 0)

    def test_allowlist_admits_the_script(self) -> None:
        decision = allowlist.decide(
            ["python3", "-I", str(SCRIPT), "list", "--profile", "profile.yml"],
            None,
            None,
        )
        self.assertTrue(decision.allowed, decision.reason)


if __name__ == "__main__":
    unittest.main()
