"""Tests of the pinned companion check and the triage list (Story 8.28)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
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

    def test_special_entry_in_an_allowed_skill_is_refused(self) -> None:
        fifo = self.tree / "skills/review/pipe.md"
        os.mkfifo(fifo)
        self.assert_unavailable("skills/review/pipe.md")
        with self.assertRaises(OSError):
            companion_check.tree_hash(self.tree, ["review"])

    def test_tree_hash_refuses_a_symlinked_allowed_file(self) -> None:
        os.symlink(
            self.tree / "skills/other/SKILL.md", self.tree / "skills/review/l.md"
        )
        with self.assertRaises(OSError):
            companion_check.tree_hash(self.tree, ["review"])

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
            context, components = agent_cli.read_plugin_components(
                root, judge_snapshot=True
            )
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


class NoticesTests(unittest.TestCase):
    """The notices file and its match with the adapted blocks (Story 8.50, FR-74)."""

    FILE = PLUGIN / "THIRD_PARTY_NOTICES.md"
    ALLOWED = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"}
    CASE_BY_CASE = {"MPL-2.0", "CC-BY-4.0"}
    SOURCES = ("X-07", "X-09", "X-12", "X-13", "X-17", "X-18", "X-21")
    HEADER = re.compile(
        r"<!-- Adapted from (?P<url>\S+)(?: \([^)]*\))?, commit (?P<sha>[0-9a-f]{40}),"
        r" licence (?P<licence>[\w.-]+)\. Change: (?P<change>.+?) -->"
    )
    RECORD = re.compile(r"\bSource (X-\d+)\b")
    PLACEHOLDER = re.compile(
        r"held by the authors|\btbd\b|\bto be added\b"
        r"|^\s*`?(?:copyright\s*)?(?:\(c\)\s*)?\[yyyy\]\s*\[name of copyright owner\]",
        re.I,
    )
    REASON = re.compile(r"not recorded, because\s+\S")
    ENTRY = re.compile(r"^## (X-\d+) (\S+)\s*$", re.M)
    FIELD = re.compile(r"^- ([A-Za-z ]+): (.*)$", re.M)
    CANDIDATE = re.compile(r"<!--\s*adapted from.*?-->", re.I | re.S)
    # A line is a prohibition only when it opens with a negation (after list or
    # table marks); a marker or a "never" later in a sentence does not excuse the
    # command in front of it.
    PROHIBITION = re.compile(
        r"^[\s>*|\-]*(?:never|refused|do not|must not|no)\b",
        re.I,
    )
    # The one descriptive form allowed anywhere in a line: it states that no
    # command remains, and no command may stand in front of it.
    STATEMENT = re.compile(r"\bno apply or `pulumi up` instruction remains\b", re.I)
    # `pulumi up` is a command wherever it stands; `pulumi preview` is one when
    # backticked or led by a verb, so the noun "Pulumi preview JSON" stays allowed.
    PULUMI = re.compile(
        r"pulumi up\b"
        r"|`pulumi preview\b"
        r"|\b(?:run|runs|execute|call|use|invoke)\s+pulumi preview\b"
        r"|pulumi-delegation",
        re.I,
    )

    @classmethod
    def entries(cls, text: str) -> dict[str, dict[str, str]]:
        """Entries of a notices text by source id, each with its fields."""
        found: dict[str, dict[str, str]] = {}
        matches = list(cls.ENTRY.finditer(text))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            body = text[match.end() : end].split("\n## ", 1)[0]
            fields = {k.lower(): v for k, v in cls.FIELD.findall(body)}
            fields["repo"] = match.group(2)
            found.setdefault(match.group(1), fields)
        return found

    @classmethod
    def duplicates(cls, text: str) -> list[str]:
        """Source ids that head more than one entry."""
        seen: set[str] = set()
        out: list[str] = []
        for match in cls.ENTRY.finditer(text):
            ident = match.group(1)
            if ident in seen and ident not in out:
                out.append(ident)
            seen.add(ident)
        return out

    @classmethod
    def blocks(cls, skills: Path) -> tuple[list[dict[str, str]], set[str]]:
        """Header comments and the source ids of the adapted source records."""
        headers: list[dict[str, str]] = []
        records: set[str] = set()
        for path in sorted(skills.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            headers += [m.groupdict() for m in cls.HEADER.finditer(text)]
            parts = text.split("## Adapted source record")[1:]
            for part in parts:
                section = re.split(r"^## ", part, maxsplit=1, flags=re.M)[0]
                records.update(cls.RECORD.findall(section))
        return headers, records

    @classmethod
    def malformed(cls, skills: Path) -> list[str]:
        """Adapted header comments that the strict pattern does not fully match."""
        out: list[str] = []
        for path in sorted(skills.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            out += [
                f"malformed adapted header in {path.parent.name}/{path.name}: "
                f"{found.group(0)[:60]}"
                for found in cls.CANDIDATE.finditer(text)
                if not cls.HEADER.fullmatch(found.group(0))
            ]
        return out

    @classmethod
    def problems(cls, notices_text: str, skills: Path) -> list[str]:
        """Every mismatch between the notices and the adapted blocks, both ways."""
        entries = cls.entries(notices_text)
        headers, records = cls.blocks(skills)
        urls = {e.get("source", "").strip("<>"): i for i, e in entries.items()}
        out: list[str] = cls.malformed(skills)
        out += [f"{i}: duplicate source heading" for i in cls.duplicates(notices_text)]
        used: set[str] = set(records)
        for header in headers:
            if header["licence"] not in cls.ALLOWED | cls.CASE_BY_CASE:
                out.append(
                    f"header licence {header['licence']} is not on the allow-list"
                )
            ident = urls.get(header["url"])
            if ident is None:
                out.append(f"header without a notice entry: {header['url']}")
                continue
            used.add(ident)
            entry = entries[ident]
            if entry.get("commit", "") != header["sha"]:
                out.append(f"{ident}: header commit differs from the notice")
            if entry.get("licence", "").split(",")[0] != header["licence"]:
                out.append(f"{ident}: header licence differs from the notice")
            if header["licence"] in cls.CASE_BY_CASE:
                out.append(f"{ident}: a case-by-case licence is a link only")
        for ident in sorted(records - set(entries)):
            out.append(f"source record without a notice entry: {ident}")
        for ident, entry in sorted(entries.items()):
            out += cls.entry_problems(ident, entry, notices_text)
            if ident not in used:
                out.append(f"{ident}: notice entry without an adapted block")
        return out

    @classmethod
    def entry_problems(cls, ident: str, entry: dict[str, str], text: str) -> list[str]:
        out: list[str] = []
        licence = entry.get("licence", "").split(",")[0]
        commit = entry.get("commit", "")
        if not re.fullmatch(r"[0-9a-f]{40}", commit) and not cls.REASON.match(commit):
            out.append(f"{ident}: no commit and no reason for its absence")
        if licence in cls.CASE_BY_CASE:
            if not entry.get("reason"):
                out.append(f"{ident}: {licence} needs a written reason")
            if entry.get("use", "").strip() != "link only":
                out.append(f"{ident}: {licence} is used as a link only")
        elif licence not in cls.ALLOWED:
            out.append(f"{ident}: licence {licence!r} is not on the allow-list")
        elif f"## Licence text: {licence}" not in text:
            out.append(f"{ident}: the text of {licence} is missing")
        notice = entry.get("copyright notice", "")
        if not notice:
            out.append(f"{ident}: no copyright notice")
        elif cls.PLACEHOLDER.search(notice):
            out.append(f"{ident}: the copyright notice is a placeholder")
        return out

    def test_notices_file_matches_the_adapted_blocks(self) -> None:
        text = self.FILE.read_text(encoding="utf-8")
        self.assertEqual(self.problems(text, PLUGIN / "skills"), [])

    def test_every_source_has_an_entry_and_the_licence_texts(self) -> None:
        text = self.FILE.read_text(encoding="utf-8")
        self.assertEqual(tuple(sorted(self.entries(text))), self.SOURCES)
        self.assertIn("Apache License", text)
        self.assertIn("Version 2.0, January 2004", text)
        self.assertIn("Permission is hereby granted, free of charge", text)

    def test_the_pinned_sources_carry_their_commit(self) -> None:
        entries = self.entries(self.FILE.read_text(encoding="utf-8"))
        for ident in self.SOURCES:
            self.assertRegex(entries[ident]["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(
            entries["X-18"]["commit"], "3a8e52688150d4a6988345abe5491675b5f4f4b2"
        )
        self.assertIn("NOTICE text", self.FILE.read_text(encoding="utf-8"))
        headers, _ = self.blocks(PLUGIN / "skills")
        self.assertEqual(len(headers), 1)
        self.assertEqual(headers[0]["sha"], entries["X-09"]["commit"])

    def test_used_in_lists_every_skill_whose_record_names_the_source(self) -> None:
        entries = self.entries(self.FILE.read_text(encoding="utf-8"))
        for folder in sorted((PLUGIN / "skills").iterdir()):
            if not folder.is_dir():
                continue
            _, records = self.blocks(folder)
            for ident in records:
                self.assertIn(
                    f"skills/{folder.name}",
                    entries[ident].get("used in", ""),
                    f"{ident} is read by {folder.name}",
                )

    def fixture(self, header: str, entry: str) -> list[str]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        skills = Path(tmp.name)
        (skills / "one").mkdir()
        (skills / "one" / "SKILL.md").write_text(header, encoding="utf-8")
        text = "# Notices\n" + entry + "\n## Licence text: MIT\n\nterms\n"
        return self.problems(text, skills)

    SHA = "a" * 40
    GOOD_HEADER = (
        f"<!-- Adapted from https://example.org/x/y (skill s), commit {SHA}, "
        "licence MIT. Change: rewritten. -->\n"
    )
    GOOD_ENTRY = (
        "\n## X-99 x/y\n\n- Source: <https://example.org/x/y>\n"
        f"- Commit: {SHA}\n- Licence: MIT\n"
        "- Copyright notice: Copyright 2025 Example Authors\n"
    )

    def test_a_matching_pair_passes(self) -> None:
        self.assertEqual(self.fixture(self.GOOD_HEADER, self.GOOD_ENTRY), [])

    def test_a_block_with_no_notice_fails(self) -> None:
        found = self.fixture(self.GOOD_HEADER, "")
        self.assertEqual(
            found, ["header without a notice entry: https://example.org/x/y"]
        )

    def test_a_record_with_no_notice_fails(self) -> None:
        record = "## Adapted source record\n\nSource X-98, thing.\n"
        self.assertEqual(
            self.fixture(record, ""),
            ["source record without a notice entry: X-98"],
        )

    def test_a_notice_with_no_block_fails(self) -> None:
        found = self.fixture("no adapted text\n", self.GOOD_ENTRY)
        self.assertEqual(found, ["X-99: notice entry without an adapted block"])

    def test_a_record_section_ends_at_the_next_heading(self) -> None:
        text = "## Adapted source record\n\nnone\n\n## Next\n\nSource X-97 here\n"
        self.assertEqual(self.fixture(text, self.GOOD_ENTRY)[0][:4], "X-99")

    def test_header_and_notice_must_agree(self) -> None:
        header = self.GOOD_HEADER.replace(self.SHA, "b" * 40)
        self.assertIn(
            "X-99: header commit differs from the notice",
            self.fixture(header, self.GOOD_ENTRY),
        )
        header = self.GOOD_HEADER.replace("licence MIT", "licence ISC")
        self.assertIn(
            "X-99: header licence differs from the notice",
            self.fixture(header, self.GOOD_ENTRY),
        )

    def test_a_missing_commit_needs_a_reason(self) -> None:
        entry = self.GOOD_ENTRY.replace(self.SHA, "not recorded")
        self.assertIn(
            "X-99: no commit and no reason for its absence",
            self.fixture(self.GOOD_HEADER.replace(self.SHA, "a" * 40), entry),
        )
        ok = self.GOOD_ENTRY.replace(self.SHA, "not recorded, because none was read")
        found = self.fixture(
            "Source X-99 record\n## Adapted source record\n\nSource X-99\n", ok
        )
        self.assertEqual(found, [])

    def test_an_empty_reason_for_a_missing_commit_fails(self) -> None:
        for commit in ("not recorded, because ", "not recorded, because   "):
            entry = self.GOOD_ENTRY.replace(self.SHA, commit)
            self.assertIn(
                "X-99: no commit and no reason for its absence",
                self.fixture(self.GOOD_HEADER, entry),
            )

    def test_a_duplicate_source_heading_is_reported(self) -> None:
        found = self.fixture(self.GOOD_HEADER, self.GOOD_ENTRY + self.GOOD_ENTRY)
        self.assertEqual(found, ["X-99: duplicate source heading"])
        triple = self.GOOD_ENTRY * 3
        self.assertEqual(
            self.fixture(self.GOOD_HEADER, triple), ["X-99: duplicate source heading"]
        )

    def test_a_licence_off_the_list_fails_and_a_missing_text_fails(self) -> None:
        entry = self.GOOD_ENTRY.replace("Licence: MIT", "Licence: GPL-3.0")
        found = self.fixture(self.GOOD_HEADER, entry)
        self.assertIn("X-99: licence 'GPL-3.0' is not on the allow-list", found)
        entry = self.GOOD_ENTRY.replace("Licence: MIT", "Licence: ISC")
        found = self.fixture(self.GOOD_HEADER.replace("MIT", "ISC"), entry)
        self.assertIn("X-99: the text of ISC is missing", found)

    def test_a_malformed_header_is_reported_not_skipped(self) -> None:
        bad = {
            "short sha": self.GOOD_HEADER.replace(self.SHA, "abc123"),
            "no licence": self.GOOD_HEADER.replace(" licence MIT", ""),
            "uppercase sha": self.GOOD_HEADER.replace(self.SHA, "A" * 40),
            "lowercase opener": self.GOOD_HEADER.replace("Adapted", "adapted"),
            "evil": "<!-- Adapted from https://evil.example/x, commit abc123, "
            "licence GPL-3.0. Change: copied. -->\n",
        }
        for name, header in bad.items():
            found = self.fixture(header, "")
            self.assertTrue(
                any(f.startswith("malformed adapted header") for f in found),
                f"{name}: {found}",
            )

    def test_a_well_formed_header_with_a_licence_off_the_list_fails(self) -> None:
        header = self.GOOD_HEADER.replace("licence MIT", "licence GPL-3.0")
        found = self.fixture(header, self.GOOD_ENTRY)
        self.assertIn("header licence GPL-3.0 is not on the allow-list", found)

    def test_a_placeholder_copyright_notice_fails(self) -> None:
        entry = self.GOOD_ENTRY.replace(
            "Copyright 2025 Example Authors",
            "Copyright held by the authors of the source",
        )
        self.assertIn(
            "X-99: the copyright notice is a placeholder",
            self.fixture(self.GOOD_HEADER, entry),
        )

    def test_the_bare_template_placeholder_fails_but_a_mention_passes(self) -> None:
        template = "Copyright [yyyy] [name of copyright owner]"
        for notice in (template, f"`{template}`", f"{template}, as in the LICENSE"):
            entry = self.GOOD_ENTRY.replace("Copyright 2025 Example Authors", notice)
            self.assertIn(
                "X-99: the copyright notice is a placeholder",
                self.fixture(self.GOOD_HEADER, entry),
            )
        mention = f"Attributed to Example, whose LICENSE keeps the line `{template}`."
        entry = self.GOOD_ENTRY.replace("Copyright 2025 Example Authors", mention)
        self.assertEqual(self.fixture(self.GOOD_HEADER, entry), [])

    def test_prose_lines_of_the_notices_stay_within_400_characters(self) -> None:
        text = self.FILE.read_text(encoding="utf-8").split("## Licence text:")[0]
        for number, line in enumerate(text.splitlines(), 1):
            self.assertLessEqual(len(line), 400, f"line {number}")

    def test_a_missing_copyright_notice_fails(self) -> None:
        entry = self.GOOD_ENTRY.replace(
            "- Copyright notice: Copyright 2025 Example Authors\n", ""
        )
        self.assertIn(
            "X-99: no copyright notice", self.fixture(self.GOOD_HEADER, entry)
        )

    def test_a_case_by_case_licence_needs_a_reason_and_is_a_link_only(self) -> None:
        for licence in ("MPL-2.0", "CC-BY-4.0"):
            entry = self.GOOD_ENTRY.replace("Licence: MIT", f"Licence: {licence}")
            record = "## Adapted source record\n\nSource X-99\n"
            found = self.fixture(record, entry)
            self.assertIn(f"X-99: {licence} needs a written reason", found)
            self.assertIn(f"X-99: {licence} is used as a link only", found)
            fixed = entry + "- Reason: the owner approved it\n- Use: link only\n"
            self.assertEqual(self.fixture(record, fixed), [])

    def test_a_case_by_case_licence_is_never_copied_text(self) -> None:
        entry = self.GOOD_ENTRY.replace("Licence: MIT", "Licence: MPL-2.0")
        entry += "- Reason: approved\n- Use: link only\n- Copied text: three lines\n"
        header = self.GOOD_HEADER.replace("licence MIT", "licence MPL-2.0")
        self.assertIn(
            "X-99: a case-by-case licence is a link only", self.fixture(header, entry)
        )

    def test_a_case_by_case_header_is_copied_text_without_a_copied_field(self) -> None:
        entry = self.GOOD_ENTRY.replace("Licence: MIT", "Licence: MPL-2.0")
        entry += "- Reason: ok\n- Use: link only\n"
        header = self.GOOD_HEADER.replace("licence MIT", "licence MPL-2.0")
        self.assertIn(
            "X-99: a case-by-case licence is a link only", self.fixture(header, entry)
        )

    def test_a_use_that_only_contains_link_only_fails(self) -> None:
        entry = self.GOOD_ENTRY.replace("Licence: MIT", "Licence: MPL-2.0")
        entry += "- Reason: ok\n- Use: not link only, copied\n"
        record = "## Adapted source record\n\nSource X-99\n"
        self.assertIn(
            "X-99: MPL-2.0 is used as a link only", self.fixture(record, entry)
        )

    def test_the_last_entry_stops_at_the_licence_texts(self) -> None:
        entries = self.entries(
            "## X-01 a/b\n\n- Licence: MIT\n\n## Licence text: MIT\n- Foo: bar\n"
        )
        self.assertEqual(entries["X-01"], {"licence": "MIT", "repo": "a/b"})

    @classmethod
    def excused(cls, line: str) -> bool:
        """True for a prohibition line, or a statement with no command around it."""
        # The statement is cut out first, so its own opening "no" cannot excuse a
        # command written before or after it.
        rest = cls.STATEMENT.sub(" ", line)
        return bool(cls.PROHIBITION.search(rest)) or not cls.PULUMI.search(rest)

    def test_no_pulumi_command_or_delegation_outside_prohibition_lines(self) -> None:
        found = []
        for path in sorted((PLUGIN / "skills").rglob("*.md")):
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                if self.PULUMI.search(line) and not self.excused(line):
                    found.append(f"{path.relative_to(PLUGIN)}:{number}")
        self.assertEqual(found, [])

    def flagged(self, line: str) -> bool:
        return bool(self.PULUMI.search(line)) and not self.excused(line)

    def test_the_scan_finds_a_planted_command(self) -> None:
        for line in (
            "run pulumi up now",
            "Run Pulumi up now",
            "Run `pulumi up` on the stack; it should never fail.",
            "Then `PULUMI PREVIEW` shows the diff.",
            "Run pulumi preview on the stack.",
            "Hand the work to pulumi-delegation.",
        ):
            self.assertTrue(self.flagged(line), line)

    def test_a_command_after_the_statement_is_still_flagged(self) -> None:
        for line in (
            "No apply or `pulumi up` instruction remains; run `pulumi up` now.",
            "The text says no apply or `pulumi up` instruction remains, "
            "then run `pulumi up`.",
        ):
            self.assertTrue(self.flagged(line), line)

    def test_a_marker_after_the_command_does_not_excuse_it(self) -> None:
        for line in (
            "Run `pulumi up` on the stack, not by the agent.",
            "Run `pulumi up` here; this is not a prohibition line.",
            "Run `pulumi up`; no apply or `pulumi up` instruction remains.",
        ):
            self.assertTrue(self.flagged(line), line)

    def test_the_scan_excuses_a_prohibition_and_the_noun(self) -> None:
        for line in (
            "Never run `pulumi up`",
            "- Never run `pulumi preview`, `pulumi up` or `pulumi destroy`.",
            "| No | `pulumi up` is refused |",
            "Refused: `pulumi up` on a node.",
            "G7 | conftest on the Pulumi preview JSON of the head commit.",
            "CI uploaded no Pulumi preview for the head commit.",
            "no apply or `pulumi up` instruction remains outside a prohibition line.",
        ):
            self.assertFalse(self.flagged(line), line)

    def test_no_apply_instruction_in_the_skills(self) -> None:
        import test_skill_apply_rules

        self.assertEqual(test_skill_apply_rules.scan_tree(PLUGIN / "skills"), [])

    def test_the_notices_file_is_the_one_hashed_notices_component(self) -> None:
        manifest = json.loads(
            (PLUGIN / "tests/component_manifest.json").read_text(encoding="utf-8")
        )
        notices = [
            c["path"] for c in manifest["deliverables"] if c["kind"] == "notices"
        ]
        self.assertEqual(notices, ["THIRD_PARTY_NOTICES.md"])
        self.assertTrue(self.FILE.is_file())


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
