"""Text test: no version literal in skills, the catalog and delta docs (Story 8.8).

A skill, the component catalog and the docs of the infrastructure delta never carry a
version number, an image tag or a digest of a component; they name the file that holds
it (FR-45, NFR-24). The one exception is the allow list
``tests/fixtures/version-literals.allow``: one entry for each line, the exact matched
text, then `` -- ``, then the reason. An entry may be scoped to one file with the form
``<path below the plugin>::<text>``, so a literal that one skill keeps does not pass in
any other file. The scan is plain regular expressions over text.
"""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
SKILLS = PLUGIN / "skills"
CATALOG = PLUGIN / "contract" / "component-catalog.yml"
ALLOW = PLUGIN / "tests" / "fixtures" / "version-literals.allow"
# Docs written for the infrastructure delta; a doc that is not on disk yet is skipped.
# The component catalog doc, the org plan findings (Story 8.51) and the Epic 8
# measurements (Story 8.53) are scanned as soon as the stories that write them land.
DELTA_DOCS = (
    PLUGIN / "docs" / "companions.md",
    PLUGIN / "docs" / "component-catalog.md",
    PLUGIN / "docs" / "org-plan-findings.md",
    PLUGIN / "docs" / "testing" / "epic-8-measurements.md",
)
URL_SPAN = re.compile(r"\b[a-z][a-z0-9+.\-]*://[^\s<>()\[\]\"'`]+", re.I)
SEPARATOR = " -- "
SCOPE = "::"

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "semantic version",
        re.compile(r"(?<![\w.])v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?(?!\w)"),
    ),
    ("version with a v prefix", re.compile(r"(?<![\w.])v\d+\.\d+\b(?!\.\d)")),
    (
        "API version",
        re.compile(
            r"(?<![\w.\-/])(?:[a-z0-9][a-z0-9.\-]*/)?"
            r"v\d+(?:(?:alpha|beta)\d+)?(?!\w|\.\d)"
        ),
    ),
    (
        "version key",
        re.compile(r"\b\w*version\w*\s*[:=]\s*[\"']?\d+"),
    ),
    (
        "digest",
        re.compile(r"\b(?:sha256|sha512):[0-9a-f]{16,}|\b[0-9a-f]{64}\b"),
    ),
    (
        "image tag",
        re.compile(
            # A name with a path takes any tag of the Docker tag grammar; a bare name
            # takes a numeric tag, "latest" or a tag that moves (so a metric name or an
            # action name such as "service:rate" is not read as an image).
            r"\b[a-z][a-z0-9._\-]*(?:/[a-z0-9._\-]+)+:[A-Za-z0-9_][\w.\-]{0,127}\b"
            r"|\b[a-z][a-z0-9._\-]*:(?:latest|v?\d[\w.\-]*"
            r"|(?:stable|prod|production|beta|alpha|edge|nightly|canary|main|master"
            r"|dev|rc)\b)"
        ),
    ),
)


def parse_allow(text: str) -> tuple[dict[str, str], list[str]]:
    """Return the allowed literals with their reasons and the problems of the file."""
    allowed: dict[str, str] = {}
    problems: list[str] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        literal, sep, reason = line.partition(SEPARATOR)
        literal, reason = literal.strip(), reason.strip()
        if not sep or not literal or not reason:
            problems.append(f"allow entry on line {number} has no reason: {raw!r}")
        elif literal in allowed:
            problems.append(f"allow entry on line {number} is a duplicate: {literal!r}")
        else:
            allowed[literal] = reason
    return allowed, problems


def find_literals(text: str) -> list[tuple[int, str, str]]:
    """Return (line, kind, text) for each version-shaped literal of the text."""
    found: list[tuple[int, str, str]] = []
    for number, line in enumerate(text.splitlines(), 1):
        # A URL path such as https://example.com/api:release is a link, not an image.
        bare = URL_SPAN.sub(lambda m: " " * len(m.group(0)), line)
        for kind, pattern in PATTERNS:
            subject = bare if kind == "image tag" else line
            found.extend((number, kind, m.group(0)) for m in pattern.finditer(subject))
    return found


def scan_text(name: str, text: str, allowed: dict[str, str]) -> list[str]:
    """Findings of one text, each naming the file, the line and the literal."""
    return [
        f"{name}:{number}: {kind} {literal!r} is not on the allow list"
        for number, kind, literal in find_literals(text)
        if literal not in allowed and f"{name}{SCOPE}{literal}" not in allowed
    ]


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def scan_files(files: list[Path], root: Path, allowed: dict[str, str]) -> list[str]:
    """Scan every readable text file and return the findings in path order."""
    out: list[str] = []
    for path in sorted(files):
        text = _read(path)
        if text is not None:
            out.extend(scan_text(str(path.relative_to(root)), text, allowed))
    return out


def shipped_files() -> list[Path]:
    """The skills tree, the catalog and the delta docs that are on disk."""
    tree = [
        p
        for p in SKILLS.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    ]
    return [*tree, CATALOG, *(d for d in DELTA_DOCS if d.is_file())]


class AllowListTests(unittest.TestCase):
    def test_every_shipped_entry_has_a_reason(self) -> None:
        allowed, problems = parse_allow(ALLOW.read_text(encoding="utf-8"))
        self.assertEqual(problems, [])
        self.assertTrue(allowed)
        self.assertTrue(all(reason for reason in allowed.values()))

    def test_the_contract_and_api_versions_are_listed(self) -> None:
        allowed, _ = parse_allow(ALLOW.read_text(encoding="utf-8"))
        self.assertIn("catalog_version: 1", allowed)
        self.assertIn("apps/v1", allowed)

    def test_an_entry_without_a_reason_fails(self) -> None:
        for text in ("apps/v1", "apps/v1 -- ", " -- reason", "apps/v1 --reason"):
            with self.subTest(text=text):
                allowed, problems = parse_allow(text)
                self.assertEqual(allowed, {})
                self.assertEqual(len(problems), 1)

    def test_a_duplicate_entry_fails(self) -> None:
        _, problems = parse_allow("apps/v1 -- one\napps/v1 -- two\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("duplicate", problems[0])

    def test_comments_and_blank_lines_are_ignored(self) -> None:
        allowed, problems = parse_allow("# note\n\napps/v1 -- reason\n")
        self.assertEqual(allowed, {"apps/v1": "reason"})
        self.assertEqual(problems, [])


class FixtureTests(unittest.TestCase):
    def scan(self, text: str, allowed: dict[str, str] | None = None) -> list[str]:
        return scan_text("fixture.md", text, allowed or {})

    def test_a_semantic_version_fails(self) -> None:
        findings = self.scan("Install the v1.2.3 chart.")
        self.assertEqual(len(findings), 1)
        self.assertIn("fixture.md:1", findings[0])
        self.assertIn("semantic version", findings[0])
        self.assertTrue(self.scan("Pin 10.20.30-rc.1 for now."))

    def test_an_image_tag_fails(self) -> None:
        self.assertTrue(self.scan("image: ghcr.io/vilnacrm/relay:latest"))
        self.assertTrue(self.scan("Use valkey:8-alpine as the cache image."))
        self.assertTrue(self.scan("image: example/app:2"))

    def test_a_moving_or_named_image_tag_fails(self) -> None:
        for text in (
            "image: example/app:stable",
            "image: ghcr.io/org/app:prod",
            "Use app:beta here.",
            "image: example/app:release_candidate-1",
        ):
            with self.subTest(text=text):
                self.assertTrue(self.scan(text))
        for text in ("rule service:http_error_ratio", "iam:PassRole is allowed"):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), [])

    def test_a_url_path_is_not_an_image_tag(self) -> None:
        self.assertEqual(self.scan("See https://example.com/api:release for it."), [])
        self.assertEqual(self.scan("Link (http://example.com/a/b:stable)."), [])
        self.assertTrue(self.scan("see https://example.com/x and ghcr.io/org/app:prod"))

    def test_a_core_api_version_fails_without_matching_a_semantic_version(self) -> None:
        for text in ("apiVersion: v1", "apiVersion: v1beta1", "kind v2alpha3 only"):
            with self.subTest(text=text):
                self.assertEqual(len(self.scan(text)), 1)
        self.assertEqual(self.scan("v1.2.3")[0].split("'")[1], "v1.2.3")
        self.assertEqual(len(self.scan("v1.2.3")), 1)
        self.assertEqual(len(self.scan("A v1.")), 1)

    def test_a_digest_fails(self) -> None:
        digest = "sha256:" + "ab" * 32
        self.assertTrue(self.scan(f"chart digest {digest}"))
        self.assertTrue(self.scan("raw " + "cd" * 32))

    def test_a_version_key_and_an_api_version_fail_until_allowed(self) -> None:
        self.assertEqual(len(self.scan("catalog_version: 1")), 1)
        self.assertEqual(len(self.scan("apiVersion: apps/v1")), 1)
        allowed = {"catalog_version: 1": "contract", "apps/v1": "api group"}
        self.assertEqual(
            self.scan("catalog_version: 1\napiVersion: apps/v1", allowed), []
        )
        self.assertTrue(self.scan("apiVersion: apps/v2", allowed))

    def test_a_pointer_to_the_pin_file_passes(self) -> None:
        for text in (
            "Read the pin from `platform/versions.yaml`.",
            "Rehearsal first, main two weeks later, 14 days old, 60% of memory.",
            "Run N1 (Y): files; Proof: G1, G2 at 10:30 each Monday.",
            "A 90-day rule and a 2.5 times factor are not versions.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), [])

    def test_a_literal_on_the_allow_list_passes(self) -> None:
        self.assertEqual(self.scan("label v4.2.2 here", {"v4.2.2": "reason"}), [])
        self.assertTrue(self.scan("label v4.2.3 here", {"v4.2.2": "reason"}))

    def test_a_scoped_entry_passes_in_its_file_only(self) -> None:
        allowed = {"skills/a/SKILL.md::v4.2.2": "reason"}
        text = "label v4.2.2 here"
        self.assertEqual(scan_text("skills/a/SKILL.md", text, allowed), [])
        self.assertTrue(scan_text("skills/b/SKILL.md", text, allowed))

    def test_the_shipped_literal_is_scoped_to_one_file(self) -> None:
        allowed, _ = parse_allow(ALLOW.read_text(encoding="utf-8"))
        self.assertNotIn("v4.2.2", allowed)
        self.assertIn("skills/gitops-promotion/SKILL.md::v4.2.2", allowed)

    def test_the_line_number_is_reported(self) -> None:
        findings = self.scan("clean\nclean\nbad 1.2.3\n")
        self.assertIn("fixture.md:3", findings[0])


class FileScanTests(unittest.TestCase):
    def test_files_are_scanned_and_binary_files_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.md").write_text("bad 1.2.3\n", encoding="utf-8")
            (root / "b.md").write_text("clean\n", encoding="utf-8")
            (root / "c.bin").write_bytes(b"\xff\xfe\x00 1.2.3")
            files = [root / "a.md", root / "b.md", root / "c.bin"]
            findings = scan_files(files, root, {})
        self.assertEqual(len(findings), 1)
        self.assertIn("a.md:1", findings[0])


class ShippedTreeTests(unittest.TestCase):
    def test_skills_catalog_and_delta_docs_have_no_version_literal(self) -> None:
        allowed, problems = parse_allow(ALLOW.read_text(encoding="utf-8"))
        self.assertEqual(problems, [])
        files = shipped_files()
        self.assertIn(CATALOG, files)
        findings = scan_files(files, PLUGIN, allowed)
        self.assertEqual(findings, [], "\n".join(findings))


if __name__ == "__main__":
    sys.exit(unittest.main())
