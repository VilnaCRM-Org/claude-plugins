"""Statements of the skill edge-gateway (Story 8.40, FR-45, FR-55, FR-70, NFR-33).

This module is a needed addition of wave W21: the story lists only the SKILL.md files
in its Files list, and the statement rows that its criteria assign to
``test_skill_apply_rules.py`` live in this file with the size bound of the skill. It
also holds the two-fixture check of the E26 decision record for C-14.
"""

from __future__ import annotations

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "scripts"))

import component_catalog  # noqa: E402

SKILL = PLUGIN / "skills" / "edge-gateway" / "SKILL.md"
BOUND = 12_500
EDGE_VALUES = "platform/addons/edge-gateway/values.yaml"
RECORD = "docs/decisions/E26-edge-gateway.md"


def read() -> str:
    return " ".join(SKILL.read_text(encoding="utf-8").split())


def select(root: pathlib.Path, *extra: str) -> dict:
    changes = root / "changes.txt"
    changes.write_text(EDGE_VALUES + "\n", encoding="utf-8")
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = component_catalog.main(
            ["select", "--changes", str(changes), "--root", str(root), *extra]
        )
    assert code == 0
    return json.loads(out.getvalue())["components"][0]


class EdgeGatewayTests(unittest.TestCase):
    def test_file_is_within_its_bound_and_starts_with_the_profile_keys(self) -> None:
        raw = SKILL.read_text(encoding="utf-8")
        self.assertLessEqual(len(raw.encode("utf-8")), BOUND)
        first_h2 = next(ln for ln in raw.splitlines() if ln.startswith("## "))
        self.assertEqual(first_h2, "## Profile keys consumed")

    def test_description_follows_the_trigger_pattern(self) -> None:
        head = SKILL.read_text(encoding="utf-8").split("---")[1]
        for needle in ("Use when", "(C-14, C-15)", "NOT for", "(use "):
            self.assertIn(needle, head)

    def test_states_the_gateway_and_certificate_rules(self) -> None:
        text = read()
        for needle in (
            "agentgateway, then Traefik as the fallback",
            "Coraza",
            "the choice of agentgateway or the Traefik fallback is the E26",
            "Ingress is the Tunnel first (org ADR-43 over ADR-5",
            "the DNS-01 solver uses the Cloudflare zone token",
            "the staging one in test and the production one in prod",
        ):
            self.assertIn(needle, text)

    def test_e26_gate_escalates_and_names_the_maintainer(self) -> None:
        text = read()
        self.assertIn("`after_spike` component (E26", text)
        self.assertIn("file name that starts with `E26`", text)
        self.assertIn("ends `ESCALATED`, names E26 and names the maintainer", text)
        self.assertIn("a timeout value in the shared route", text)

    def test_skip_path_and_human_steps_are_documented(self) -> None:
        text = read()
        self.assertIn("Skip path:", text)
        self.assertIn("ends in a pull request plus the human step", text)
        self.assertIn("never applies, never seals, never merges", text)

    def test_two_fixtures_without_and_with_the_e26_record(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            blocked = select(root)
            self.assertEqual(blocked["id"], "C-14")
            self.assertEqual(
                blocked["blocked_by_spike"], {"owner": "maintainer", "spike": "E26"}
            )
            # Independence is declared per id: naming another id keeps the block.
            other = select(root, "--independent", "C-15")
            self.assertEqual(other["id"], "C-14")
            self.assertIsNotNone(other["blocked_by_spike"])
            # A timeout change in the shared route does not depend on the choice.
            self.assertIsNone(select(root, "--independent", "C-14")["blocked_by_spike"])
            record = root / RECORD
            record.parent.mkdir(parents=True)
            record.write_text("# Edge\n\nStatus: accepted\n", encoding="utf-8")
            self.assertIsNone(select(root, "--decisions", RECORD)["blocked_by_spike"])
            self.assertIsNone(
                select(root, "--decisions", RECORD, "--independent", "C-14")[
                    "blocked_by_spike"
                ]
            )

    def test_no_line_is_longer_than_400_characters(self) -> None:
        for number, line in enumerate(SKILL.read_text("utf-8").splitlines(), 1):
            with self.subTest(line=number):
                self.assertLessEqual(len(line), 400)


if __name__ == "__main__":
    unittest.main()
