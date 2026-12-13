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
ID_SHAPE = re.compile(r"(?:N?FR-[0-9]+|ADR-[0-9]+|E[0-9]+|S[0-9]+\.[0-9]+)")


def run_validate(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = component_catalog.main(["validate", *arguments])
    return code, out.getvalue(), err.getvalue()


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
