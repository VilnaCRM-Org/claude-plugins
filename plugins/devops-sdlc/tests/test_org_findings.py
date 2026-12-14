"""Tests of the org plan ids that the component catalog cites (Story 8.6, NFR-22)."""

from __future__ import annotations

import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import component_catalog  # noqa: E402

ORG_IDS = PLUGIN / "tests" / "fixtures" / "org-plan-ids.txt"
FINDINGS = PLUGIN / "docs" / "org-plan-findings.md"
SKILLS = PLUGIN / "skills"
CATALOG_DOC = PLUGIN / "docs" / "component-catalog.md"
ID_SHAPE = re.compile(r"(?:N?FR-[0-9]+|ADR-[0-9]+|E[0-9]+|S[0-9]+\.[0-9]+)")


def run_validate(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = component_catalog.main(["validate", *arguments])
    return code, out.getvalue(), err.getvalue()


ROW_ID = re.compile(r"`([^`]+)`")
SKILL_PATH = re.compile(r"`(skills/[a-z0-9-]+/SKILL\.md)`")
FINDING_NAMES = (
    "Operating-system upgrade gap",
    "Edge replica counts",
    "Kafka mode",
    "Valkey mode",
)
SUPERSEDED = ("ADR-5", "ADR-18")
ONE_BROKER = re.compile(
    r"\b(?:one|single|1|a lone|lone)\s+(?:[\w-]+\s+){0,2}brokers?\b", re.I
)
SPARE_CONTEXT = re.compile(r"\b(?:test|rehearsal)\b", re.I)
PRODUCTION = re.compile(r"\b(?:production|prod|hosted|live)\b", re.I)
POST_VERB = re.compile(
    r"\b(?:post|comment|push|edit|write|create|open an issue|file an issue"
    r"|send a pull request|gh issue|gh pr)\b",
    re.I,
)
PROHIBITION = re.compile(
    r"^\W*(?:never|no|not|do not|does not|cannot|refus\w*)\s+(?:\w+\s+){0,2}"
    r"(?:post|comment|push|edit|open|file|send|write|create)\w*"
    r"|\b(?:never|cannot|refuses?|without|nor)\s+(?:\w+\s+){0,2}"
    r"(?:post|comment|push|edit|open|file|send|write|create)\w*"
    r"|\bhas no instruction to\b"
    r"|\b(?:the plugin|it|agent)\s+(?:never|does not|cannot|refuses)\b"
    r"|\b(?:post|comment|push|edit|write)\w*\s+(?:is|are)\s+(?:refused|prohibited)",
    re.I,
)
DATE_ID = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


GUIDE_MARKER = re.compile(r"every verdict recorded, no silent skips", re.I)


def guide_text() -> str:
    return (SKILLS / "SKILL-DECISION-GUIDE.md").read_text(encoding="utf-8")


def guide_link_problems(guide: str) -> list[str]:
    """Missing guide links; not run before Story 5.4 wrote the marker."""
    if not GUIDE_MARKER.search(guide):
        return []
    return [
        f"decision guide does not link {name}"
        for name in ("docs/component-catalog.md", "docs/org-plan-findings.md")
        if name not in guide
    ]


def table_rows(text: str, heading: str) -> list[list[str]]:
    """The body rows of the first table under the heading, cells stripped."""
    section = text.split(heading, 1)[1]
    rows: list[list[str]] = []
    for line in section.splitlines()[1:]:
        if line.startswith("## "):
            break
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if not set("".join(cells)) <= set("- "):
                rows.append(cells)
    return rows[1:]


def check_findings(text: str, skills: Path) -> list[str]:
    """Findings of the findings file against the skills; an empty list is a pass."""
    out: list[str] = []
    rows = {cells[0]: cells for cells in table_rows(text, "## Open findings")}
    for name in FINDING_NAMES:
        cells = rows.get(name)
        if cells is None:
            out.append(f"finding missing: {name}")
            continue
        ids = ROW_ID.findall(cells[1])
        if len(ids) < 2:
            out.append(f"{name}: both ids are required, found {ids}")
        paths = SKILL_PATH.findall(cells[-1])
        if not paths:
            out.append(f"{name}: no skill cites the resolution")
        for path in paths:
            skill = skills.parent / path
            body = skill.read_text(encoding="utf-8") if skill.is_file() else ""
            out += [
                f"{name}: {path} does not state {token}"
                for token in ids
                if token not in body and not DATE_ID.fullmatch(token)
            ]
    done = {
        cells[0].strip("`"): cells
        for cells in table_rows(text, "## Already superseded")
    }
    for org_id in SUPERSEDED:
        cells = done.get(org_id)
        if cells is None or "no finding to send" not in cells[-1]:
            out.append(f"{org_id}: not listed as already superseded")
    return out + one_broker_findings(skills)


def one_broker_findings(skills: Path) -> list[str]:
    """A skill that states one Kafka broker for production breaks ADR-45 (ADR-6)."""
    out: list[str] = []
    for path in sorted(skills.glob("*/SKILL.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "kafka" not in line.lower():
                continue
            for clause in re.split(r"[;,]", line):
                if ONE_BROKER.search(clause) and not (
                    SPARE_CONTEXT.search(clause) and not PRODUCTION.search(clause)
                ):
                    out.append(
                        f"Kafka mode: {path.parent.name}:{number} states one broker "
                        "(org ADR-6 against ADR-45)"
                    )
    return out


def is_write_instruction(line: str) -> bool:
    """A line that tells the reader to post, push or edit without a negation."""
    return bool(POST_VERB.search(line)) and not PROHIBITION.search(line)


class OrgFindings(unittest.TestCase):
    def setUp(self) -> None:
        self.text = FINDINGS.read_text(encoding="utf-8")

    def test_the_shipped_findings_pass(self) -> None:
        self.assertEqual(check_findings(self.text, SKILLS), [])

    def test_the_superseded_statuses_are_quoted(self) -> None:
        self.assertIn("Amended on 2026-12-12 by ADR-43", self.text)
        self.assertIn("superseded in part on 2026-12-12 by ADR-46", self.text)
        marker = "already superseded in the org plan, no finding to send"
        self.assertEqual(self.text.count(marker), 2)

    def test_the_two_decisions_are_recorded(self) -> None:
        self.assertIn("`data_state`", self.text)
        self.assertIn("written by setup", self.text)
        self.assertIn("(ADR-60)", self.text)

    def test_a_missing_finding_is_named(self) -> None:
        lines = [x for x in self.text.splitlines() if not x.startswith("| Kafka mode")]
        found = check_findings("\n".join(lines), SKILLS)
        self.assertIn("finding missing: Kafka mode", found)

    def test_a_row_with_one_id_and_no_skill_fails(self) -> None:
        text = self.text.replace("| `ADR-6`, `ADR-45` |", "| `ADR-6` |").replace(
            "`skills/messaging-and-cache/SKILL.md` |", "none |"
        )
        found = check_findings(text, SKILLS)
        self.assertIn("Kafka mode: both ids are required, found ['ADR-6']", found)
        self.assertIn("Kafka mode: no skill cites the resolution", found)

    def test_a_missing_superseded_row_fails(self) -> None:
        text = self.text.replace("| `ADR-18` |", "| `ADR-19` |")
        found = check_findings(text, SKILLS)
        self.assertIn("ADR-18: not listed as already superseded", found)

    def test_a_cited_skill_must_state_the_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for rel in SKILL_PATH.findall(self.text):
                target = Path(tmp) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("states nothing\n", encoding="utf-8")
            found = check_findings(self.text, Path(tmp) / "skills")
        self.assertIn(
            "Kafka mode: skills/messaging-and-cache/SKILL.md does not state ADR-45",
            found,
        )

    def test_a_skill_with_one_kafka_broker_fails_naming_the_finding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skills" / "messaging-and-cache" / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text(
                "Kafka runs one broker in KRaft combined mode in production.\n"
                "Kafka runs three brokers in production, test runs one broker.\n",
                encoding="utf-8",
            )
            found = one_broker_findings(Path(tmp) / "skills")
            full = check_findings(self.text, Path(tmp) / "skills")
        expected = (
            "Kafka mode: messaging-and-cache:1 states one broker "
            "(org ADR-6 against ADR-45)"
        )
        self.assertEqual(found, [expected])
        self.assertIn(expected, full)

    def test_a_lone_broker_is_flagged_and_a_controller_count_is_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skills" / "messaging-and-cache" / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text(
                "Kafka runs a lone broker in production.\n"
                "Kafka has one controller and three brokers in production.\n",
                encoding="utf-8",
            )
            found = one_broker_findings(Path(tmp) / "skills")
        self.assertEqual(len(found), 1)
        self.assertIn("messaging-and-cache:1", found[0])

    def test_a_clause_naming_test_and_production_is_still_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skills" / "messaging-and-cache" / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text(
                "Kafka runs a single broker in test and production.\n"
                "Kafka runs three brokers in production; the rehearsal node runs "
                "a single broker.\n",
                encoding="utf-8",
            )
            found = one_broker_findings(Path(tmp) / "skills")
        self.assertEqual(len(found), 1)
        self.assertIn("messaging-and-cache:1", found[0])


class NoOrgPlanWrites(unittest.TestCase):
    def test_no_text_tells_the_plugin_to_write_to_the_org_plan(self) -> None:
        offenders: list[str] = []
        for folder in ("skills", "commands", "agents", "docs"):
            for path in sorted((PLUGIN / folder).rglob("*.md")):
                lines = path.read_text(encoding="utf-8").splitlines()
                for number, line in enumerate(lines, 1):
                    if not re.search(r"org[ -]plan", line, re.I):
                        continue
                    if is_write_instruction(line):
                        offenders.append(f"{path.relative_to(PLUGIN)}:{number}")
        self.assertEqual(offenders, [])

    def test_the_scan_flags_an_instruction_to_post(self) -> None:
        for line in (
            "Post the finding to the org plan repository.",
            "Push the fix to the org plan; do not wait for review.",
            "Edit the org plan, the maintainer will not mind.",
            "Create an issue on the org plan repository.",
            "Use gh issue create against the org plan repository.",
            "No maintainer is needed: push the finding to the org plan.",
            "Write the finding into the org plan repository.",
        ):
            self.assertTrue(is_write_instruction(line), line)

    def test_the_scan_excuses_a_governing_negation(self) -> None:
        for line in (
            "Never post to the org plan.",
            "- No comment on the org plan is written.",
            "The plugin never writes to the org plan and does not push.",
            "The agent cannot edit the org plan.",
            "It refuses to post to the org plan.",
            "Pushing to the org plan is refused.",
            "The plugin has no instruction to post, comment or push to the org plan.",
        ):
            self.assertFalse(is_write_instruction(line), line)

    def test_the_findings_file_states_the_prohibition(self) -> None:
        text = FINDINGS.read_text(encoding="utf-8")
        self.assertIn("never writes to it", text)
        self.assertIn("posts nothing to the org plan repository", text)


class CatalogDoc(unittest.TestCase):
    def test_the_guide_covers_the_required_topics(self) -> None:
        text = CATALOG_DOC.read_text(encoding="utf-8")
        for heading in (
            "## What an entry holds",
            "## Selection",
            "## The owning-skill rule",
            "## Proofs",
            "## Add a 38th component in one pull request",
        ):
            self.assertIn(heading, text)

    def test_both_docs_are_linked_from_the_readme(self) -> None:
        text = (PLUGIN / "README.md").read_text(encoding="utf-8")
        self.assertIn("docs/component-catalog.md", text)
        self.assertIn("docs/org-plan-findings.md", text)

    def test_the_decision_guide_links_both_docs_once_story_5_4_wrote_it(self) -> None:
        # Story 5.4 owns the guide (component_state refuses an earlier rewrite) and
        # carries the link as an acceptance criterion in .ralph/@fix_plan.md; the
        # check runs once the guide holds the marker sentence, as the FR-68 gate does.
        self.assertRegex(guide_text(), GUIDE_MARKER)
        self.assertEqual(guide_link_problems(guide_text()), [])

    def test_the_guide_link_check_is_gated_and_names_each_missing_link(self) -> None:
        self.assertEqual(guide_link_problems("an old guide\n"), [])
        marker = "every verdict recorded, no silent skips\n"
        self.assertEqual(
            guide_link_problems(marker),
            [
                "decision guide does not link docs/component-catalog.md",
                "decision guide does not link docs/org-plan-findings.md",
            ],
        )
        both = (
            marker
            + "[a](../docs/component-catalog.md) [b](../docs/org-plan-findings.md)\n"
        )
        self.assertEqual(guide_link_problems(both), [])

    def test_prose_lines_of_both_docs_stay_within_400_characters(self) -> None:
        for doc in (CATALOG_DOC, FINDINGS):
            for number, line in enumerate(
                doc.read_text(encoding="utf-8").splitlines(), 1
            ):
                self.assertLessEqual(len(line), 400, f"{doc.name}:{number}")

    def test_every_relative_link_of_both_docs_resolves(self) -> None:
        for doc in (CATALOG_DOC, FINDINGS):
            text = doc.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)#]+\.md)\)", text):
                self.assertTrue(
                    (doc.parent / target).is_file(), f"{doc.name}: {target}"
                )


class OrgIds(unittest.TestCase):
    def test_every_listed_id_has_an_org_shape(self) -> None:
        rows = [
            line.strip()
            for line in ORG_IDS.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        ]
        self.assertGreater(len(rows), 500)
        self.assertEqual(len(rows), len(set(rows)))
        for row in rows:
            self.assertIsNotNone(ID_SHAPE.fullmatch(row), row)

    def test_the_id_shape_is_a_full_match(self) -> None:
        for good in ("FR-1", "NFR-20", "ADR-5", "E3", "S1.1"):
            self.assertIsNotNone(ID_SHAPE.fullmatch(good), good)
        for bad in ("FR-1-extra", "xFR-1", "S1.1.2", "E3 ", "FR-"):
            self.assertIsNone(ID_SHAPE.fullmatch(bad), bad)

    def test_the_shipped_catalog_cites_only_listed_ids(self) -> None:
        code, out, err = run_validate("--org-export", str(ORG_IDS))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.strip(), "VALID: 37 components, 8 layers")

    def test_an_invented_story_id_is_named(self) -> None:
        text = component_catalog.CATALOG.read_text(encoding="utf-8")
        self.assertIn("- S1.1\n", text)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "catalog.yml"
            copy.write_text(text.replace("- S1.1\n", "- S77.77\n", 1), encoding="utf-8")
            code, _, err = run_validate(
                "--catalog", str(copy), "--org-export", str(ORG_IDS)
            )
        self.assertEqual(code, 1)
        self.assertIn("C-01: org id S77.77 is not in the org plan export", err)


if __name__ == "__main__":
    unittest.main()
